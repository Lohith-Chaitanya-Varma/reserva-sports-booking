"""
Transactional Booking Engine & Concurrency Control Service.
Adheres strictly to RESERVA v2.11 Sections 7.7, 7.7b, 8, and 11.
"""
import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, List, Optional, Tuple, Union
from zoneinfo import ZoneInfo
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    BookingConflictException,
    ConflictException,
    EntityNotFoundException,
    ForbiddenException,
    IdempotencyConflictException,
    InvalidStateTransitionException,
    ValidationException,
)
from app.models.blackout_date import BlackoutDate
from app.models.booking import Booking
from app.models.enums import BookingStatus, IdempotencyStatus, PaymentStatus, UserRole
from app.models.facility import Facility
from app.models.idempotency import IdempotencyRegistry
from app.models.operating_hours import OperatingHours
from app.models.payment import Payment
from app.models.pricing_rule import PricingRule
from app.models.resource import Resource
from app.models.user import User
from app.schemas.booking import BookingCreateRequest
from app.services import pricing_service, timezone_service


ALLOWED_TRANSITIONS: dict[BookingStatus, set[BookingStatus]] = {
    BookingStatus.PENDING_HOLD: {
        BookingStatus.PENDING_PAYMENT,
        BookingStatus.EXPIRED,
        BookingStatus.CANCELLED,
    },
    BookingStatus.PENDING_PAYMENT: {
        BookingStatus.CONFIRMED,
        BookingStatus.PAYMENT_FAILED,
        BookingStatus.CANCELLED,
        BookingStatus.EXPIRED,
    },
    BookingStatus.CONFIRMED: {
        BookingStatus.CANCELLED,
    },
    # Terminal states
    BookingStatus.EXPIRED: set(),
    BookingStatus.PAYMENT_FAILED: set(),
    BookingStatus.CANCELLED: set(),
}


def transition_booking(booking: Booking, new_status: BookingStatus) -> None:
    """
    Enforces canonical booking state machine transitions.
    Terminal states permit no outgoing transitions.
    """
    if new_status not in ALLOWED_TRANSITIONS[booking.status]:
        raise InvalidStateTransitionException(
            current_status=booking.status.value,
            requested_status=new_status.value,
        )

    booking.status = new_status

    if new_status == BookingStatus.CONFIRMED:
        booking.confirmed_at = datetime.now(timezone.utc)
        booking.expires_at = None

    elif new_status == BookingStatus.CANCELLED:
        booking.cancelled_at = datetime.now(timezone.utc)


def compute_canonical_request_hash(
    customer_id: uuid.UUID,
    resource_id: uuid.UUID,
    start_time: datetime,
    end_time: datetime,
    notes: Optional[str],
) -> str:
    """
    Computes deterministic SHA-256 canonical request fingerprint per IETF Idempotency-Key spec.
    Requires timezone-aware UTC timestamps and whitespace-sanitized notes.
    """
    if (
        start_time.tzinfo is None
        or start_time.tzinfo.utcoffset(start_time) is None
        or end_time.tzinfo is None
        or end_time.tzinfo.utcoffset(end_time) is None
    ):
        raise ValueError("Booking timestamps must be timezone-aware.")

    start_utc = start_time.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    end_utc = end_time.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    canonical_notes = (notes or "").strip()

    canonical_payload = f"{customer_id}:{resource_id}:{start_utc}:{end_utc}:{canonical_notes}"
    return hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()


async def validate_and_price_booking_slot(
    facility: Facility,
    resource: Resource,
    start_utc: datetime,
    end_utc: datetime,
    db: AsyncSession,
) -> Decimal:
    """
    Validates requested start timestamp, duration, blackout dates, and operating hours,
    and calculates slot price using dynamic pricing engine.
    """
    db_clock = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    if _to_utc(start_utc) <= _to_utc(db_clock):
        raise ValidationException("Bookings cannot be created for past timestamps.")

    if resource.slot_duration_minutes <= 0:
        raise ValidationException("Resource slot duration must be positive.")

    duration = _to_utc(end_utc) - _to_utc(start_utc)
    slot_delta = timedelta(minutes=resource.slot_duration_minutes)
    slot_count, remainder = divmod(duration, slot_delta)
    if duration <= timedelta(0) or slot_count <= 0 or remainder != timedelta(0):
        raise ValidationException(
            f"Requested duration ({duration}) must be a positive multiple of resource slot duration ({resource.slot_duration_minutes}m)."
        )
    duration_minutes = slot_count * resource.slot_duration_minutes

    tz = ZoneInfo(facility.timezone)
    slot_local_start = _to_utc(start_utc).astimezone(tz)
    local_date = slot_local_start.date()
    last_local_date = (_to_utc(end_utc) - timedelta(microseconds=1)).astimezone(tz).date()

    touched_dates = []
    cursor_date = local_date
    while cursor_date <= last_local_date:
        touched_dates.append(cursor_date)
        cursor_date += timedelta(days=1)

    # 1. Blackout date check across every local calendar date overlapped by [start_utc, end_utc)
    stmt_blackout = (
        select(BlackoutDate)
        .where(
            BlackoutDate.facility_id == facility.id,
            BlackoutDate.date.in_(touched_dates),
        )
        .order_by(BlackoutDate.date.asc())
    )
    blackout = (await db.execute(stmt_blackout)).scalars().first()
    if blackout:
        raise ValidationException(f"Requested date {blackout.date} is closed due to blackout: {blackout.reason or 'No reason provided'}.")

    # 2. Operating hours check (same-day schedule and previous-day overnight schedule)
    weekday = local_date.weekday()
    prev_date = local_date - timedelta(days=1)
    prev_weekday = prev_date.weekday()

    stmt_hours = select(OperatingHours).where(
        OperatingHours.facility_id == facility.id,
        OperatingHours.day_of_week.in_([weekday, prev_weekday]),
    )
    hours_by_day = {
        row.day_of_week: row
        for row in (await db.execute(stmt_hours)).scalars().all()
    }

    today_hours = hours_by_day.get(weekday)
    prev_hours = hours_by_day.get(prev_weekday)

    candidate_windows = []
    for sched_date, sched_hours in ((local_date, today_hours), (prev_date, prev_hours)):
        if sched_hours and not sched_hours.is_closed:
            win = timezone_service.resolve_facility_operating_window_utc(
                sched_date, sched_hours, facility.timezone
            )
            if win:
                candidate_windows.append(win)

    if not candidate_windows:
        if not today_hours or today_hours.is_closed:
            raise ValidationException(f"Facility is closed on weekday {weekday}.")
        raise ValidationException("Facility has no operating window on requested date.")

    start_utc_norm = _to_utc(start_utc)
    end_utc_norm = _to_utc(end_utc)
    matching_windows = [
        (win_start, win_end)
        for win_start, win_end in candidate_windows
        if win_start <= start_utc_norm and end_utc_norm <= win_end
    ]
    if not matching_windows:
        raise ValidationException("Requested booking slot falls outside facility operating hours.")

    if not any((start_utc_norm - win_start) % slot_delta == timedelta(0) for win_start, _ in matching_windows):
        raise ValidationException(
            f"Requested booking start time does not align with the resource's {resource.slot_duration_minutes}-minute availability slot grid."
        )

    # 3. Dynamic pricing resolution across every constituent availability slot [start, end)
    stmt_rules = select(PricingRule).where(
        or_(
            PricingRule.resource_id == resource.id,
            PricingRule.resource_id.is_(None),
        )
    )
    rules = (await db.execute(stmt_rules)).scalars().all()

    total_price = Decimal("0.00")
    slot_cursor_utc = start_utc_norm
    while slot_cursor_utc < end_utc_norm:
        slot_price, _ = pricing_service.calculate_slot_price(
            rules,
            slot_cursor_utc,
            tz,
            resource.slot_duration_minutes,
        )
        total_price += slot_price
        slot_cursor_utc += slot_delta

    return total_price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class ArchivedBookingReplay:
    """Explicit service-layer wrapper for an archived idempotency JSON snapshot."""

    payload: dict[str, Any]


async def _resolve_idempotency_replay(
    db: AsyncSession,
    existing_reg: IdempotencyRegistry,
    request_hash: str,
) -> Union[Booking, ArchivedBookingReplay]:
    """
    Validates canonical request fingerprint against an existing IdempotencyRegistry entry
    and returns the archived replay snapshot or active booking entity.
    """
    if existing_reg.request_hash != request_hash:
        await db.rollback()
        raise IdempotencyConflictException(
            "Idempotency key already used with different request parameters."
        )

    if existing_reg.status == IdempotencyStatus.ARCHIVED:
        if isinstance(existing_reg.response_payload, dict) and existing_reg.response_payload:
            await db.commit()
            return ArchivedBookingReplay(payload=existing_reg.response_payload)

    if existing_reg.booking_id is not None:
        existing_booking = (
            await db.execute(
                select(Booking).where(Booking.id == existing_reg.booking_id)
            )
        ).scalar_one_or_none()
        if existing_booking is not None:
            await db.commit()
            return existing_booking

    await db.rollback()
    raise EntityNotFoundException(
        "Booking",
        existing_reg.booking_id or existing_reg.idempotency_key,
    )


async def create_booking_hold(
    db: AsyncSession,
    customer_id: uuid.UUID,
    data: BookingCreateRequest,
) -> Union[Booking, ArchivedBookingReplay]:
    """
    Transactional booking hold creation enforcing:
    1. Customer shared lock & active-account gate (user erasure safety).
    2. Early canonical idempotency lookup & replay prior to mutable pre-flight checks.
    3. Active facility & resource pre-flight validation.
    4. Mechanism A: Synchronous per-resource expiration sweep.
    5. Timezone-safe temporal, blackout, grid, and dynamic pricing evaluation.
    6. Registry-first SAVEPOINT insertion with GiST exclusion constraint & concurrent 23505 recovery.
    """
    # 0. Acquire shared lock on customer account to serialize against concurrent deactivation/erasure
    customer = (
        await db.execute(
            select(User)
            .where(User.id == customer_id)
            .with_for_update(read=True)
        )
    ).scalar_one_or_none()
    if not customer or not customer.is_active:
        raise ForbiddenException("User account is inactive or unavailable for booking.")

    # 1. Canonical request hash & early idempotency lookup before pre-flight validations
    request_hash = compute_canonical_request_hash(
        customer_id, data.resource_id, data.start_time, data.end_time, data.notes
    )

    existing_reg = (
        await db.execute(
            select(IdempotencyRegistry).where(
                IdempotencyRegistry.customer_id == customer_id,
                IdempotencyRegistry.idempotency_key == data.idempotency_key,
            )
        )
    ).scalar_one_or_none()
    if existing_reg is not None:
        return await _resolve_idempotency_replay(db, existing_reg, request_hash)

    # 2. Pre-flight entity validation
    resource = await db.get(Resource, data.resource_id)
    if not resource or not resource.is_active:
        raise EntityNotFoundException("Resource", data.resource_id)

    facility = await db.get(Facility, resource.facility_id)
    if not facility or not facility.is_active:
        raise EntityNotFoundException("Facility", resource.facility_id)

    # 3. Mechanism A: Synchronous per-resource hold expiration sweep
    await db.execute(
        update(Booking)
        .where(
            Booking.resource_id == data.resource_id,
            Booking.status.in_([BookingStatus.PENDING_HOLD, BookingStatus.PENDING_PAYMENT]),
            Booking.expires_at <= func.clock_timestamp(),
        )
        .values(status=BookingStatus.EXPIRED, updated_at=func.clock_timestamp())
        .execution_options(synchronize_session=False)
    )

    # 4. Temporal & pricing validation
    slot_price = await validate_and_price_booking_slot(facility, resource, data.start_time, data.end_time, db)

    # 5. Registry-first SAVEPOINT transaction
    try:
        async with db.begin_nested():
            # 5a. Insert into IdempotencyRegistry
            reg_entry = IdempotencyRegistry(
                id=uuid.uuid4(),
                customer_id=customer_id,
                idempotency_key=data.idempotency_key,
                request_hash=request_hash,
                status=IdempotencyStatus.ACTIVE,
            )
            db.add(reg_entry)
            await db.flush()  # Catches duplicate key uq_idempotency_registry_customer_key

            # 5b. Insert Booking Hold
            expires_at = datetime.now(timezone.utc) + timedelta(minutes=facility.hold_duration_minutes)
            time_range = Range(data.start_time, data.end_time, bounds="[)")

            new_booking = Booking(
                id=uuid.uuid4(),
                customer_id=customer_id,
                resource_id=data.resource_id,
                time_range=time_range,
                status=BookingStatus.PENDING_HOLD,
                total_price=slot_price,
                idempotency_key=data.idempotency_key,
                request_hash=request_hash,
                notes=data.notes,
                expires_at=expires_at,
            )
            db.add(new_booking)
            await db.flush()  # Catches exclusion constraint no_overlapping_active_bookings

            # 5c. Link Registry to Booking
            reg_entry.booking_id = new_booking.id

        await db.commit()
        return new_booking

    except IntegrityError as exc:
        orig = getattr(exc, "orig", None)
        sqlstate = getattr(orig, "sqlstate", None) or getattr(getattr(orig, "pgcode", None), "value", None)
        diag = getattr(orig, "diag", None)
        constraint_name = getattr(diag, "constraint_name", None) or str(exc)

        # Collision 1: Idempotency Key collision (unique constraint 23505)
        if sqlstate == "23505" or "uq_idempotency_registry_customer_key" in constraint_name:
            existing_reg = (await db.execute(
                select(IdempotencyRegistry).where(
                    IdempotencyRegistry.customer_id == customer_id,
                    IdempotencyRegistry.idempotency_key == data.idempotency_key,
                )
            )).scalar_one_or_none()

            if not existing_reg:
                await db.rollback()
                raise

            return await _resolve_idempotency_replay(db, existing_reg, request_hash)

        # Collision 2: Exclusion constraint violation (slot overlap 23P01)
        if sqlstate == "23P01" or "no_overlapping_active_bookings" in constraint_name:
            await db.rollback()
            raise BookingConflictException("This time slot is no longer available.")

        await db.rollback()
        raise


def _to_utc(dt: datetime) -> datetime:
    """Normalize aware or naive datetimes consistently to UTC for comparisons."""
    return dt.astimezone(timezone.utc) if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


async def cancel_booking(
    db: AsyncSession,
    booking_id: uuid.UUID,
    current_user_id: uuid.UUID,
    user_role: UserRole,
    cancellation_reason: Optional[str] = None,
) -> Booking:
    """
    Cancels an active booking, releases its slot reservation, and sets cancelled_at.
    If a confirmed booking has a SUCCEEDED payment, locks and transitions it to REFUND_REQUIRED atomically.
    Authorized for the owning customer, facility owner, or administrator.
    """
    try:
        # Global lock order: bookings -> payments
        stmt = (
            select(Booking)
            .where(Booking.id == booking_id)
            .with_for_update()
        )
        booking = (await db.execute(stmt)).scalar_one_or_none()
        if not booking:
            raise EntityNotFoundException("Booking", booking_id)

        # Authorization verification
        resource = await db.get(Resource, booking.resource_id)
        facility = await db.get(Facility, resource.facility_id) if resource else None

        is_customer_owner = booking.customer_id == current_user_id
        is_facility_owner = facility is not None and facility.owner_id == current_user_id
        is_admin = user_role == UserRole.ADMIN

        if not (is_customer_owner or is_facility_owner or is_admin):
            raise ForbiddenException("You do not have permission to cancel this booking.")

        payment: Optional[Payment] = None
        confirmed_clock: Optional[datetime] = None

        if booking.status == BookingStatus.CONFIRMED:
            confirmed_clock = (await db.execute(select(func.clock_timestamp()))).scalar_one()
            booking_start = booking.time_range.lower
            if booking_start is None or _to_utc(booking_start) <= _to_utc(confirmed_clock):
                raise ConflictException(
                    "Confirmed bookings cannot be cancelled at or after their scheduled start time."
                )

            # Lock associated payment FOR UPDATE after booking lock
            stmt_payment = (
                select(Payment)
                .where(Payment.booking_id == booking.id)
                .with_for_update()
            )
            payment = (await db.execute(stmt_payment)).scalar_one_or_none()

        if booking.status in (BookingStatus.PENDING_HOLD, BookingStatus.PENDING_PAYMENT):
            if booking.expires_at is not None:
                db_clock = (await db.execute(select(func.clock_timestamp()))).scalar_one()
                if _to_utc(booking.expires_at) <= _to_utc(db_clock):
                    transition_booking(booking, BookingStatus.EXPIRED)
                    booking.updated_at = db_clock
                    await db.commit()
                    raise ConflictException(
                        "Booking hold has expired and cannot be cancelled."
                    )

        transition_booking(booking, BookingStatus.CANCELLED)
        if cancellation_reason:
            booking.cancellation_reason = cancellation_reason

        if payment is not None and payment.status == PaymentStatus.SUCCEEDED:
            from app.services.payment_service import transition_payment

            transition_payment(payment, PaymentStatus.REFUND_REQUIRED)
            if confirmed_clock is not None:
                payment.updated_at = confirmed_clock

        await db.commit()
        return booking
    except Exception:
        if db.in_transaction():
            await db.rollback()
        raise


async def get_booking_by_id(
    db: AsyncSession,
    booking_id: uuid.UUID,
    current_user_id: uuid.UUID,
    user_role: UserRole,
) -> Booking:
    """Retrieves a single booking details enforcing tenant and customer isolation."""
    booking = await db.get(Booking, booking_id)
    if not booking:
        raise EntityNotFoundException("Booking", booking_id)

    resource = await db.get(Resource, booking.resource_id)
    facility = await db.get(Facility, resource.facility_id) if resource else None

    is_customer_owner = booking.customer_id == current_user_id
    is_facility_owner = facility is not None and facility.owner_id == current_user_id
    is_admin = user_role == UserRole.ADMIN

    if not (is_customer_owner or is_facility_owner or is_admin):
        raise ForbiddenException("You do not have permission to view this booking.")

    return booking


async def list_customer_bookings(
    db: AsyncSession,
    customer_id: uuid.UUID,
    status: Optional[BookingStatus] = None,
    skip: int = 0,
    limit: int = 50,
) -> Tuple[List[Booking], int]:
    """Lists bookings created by an authenticated customer."""
    stmt = select(Booking).where(Booking.customer_id == customer_id)
    if status is not None:
        stmt = stmt.where(Booking.status == status)

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = (await db.execute(count_stmt)).scalar() or 0

    stmt = stmt.order_by(Booking.created_at.desc()).offset(skip).limit(limit)
    bookings = (await db.execute(stmt)).scalars().all()
    return bookings, total


async def list_facility_bookings(
    db: AsyncSession,
    facility_id: uuid.UUID,
    owner_id: uuid.UUID,
    user_role: UserRole,
    status: Optional[BookingStatus] = None,
    skip: int = 0,
    limit: int = 50,
) -> Tuple[List[Booking], int]:
    """Lists all bookings across a facility's resources for an authorized owner."""
    facility = await db.get(Facility, facility_id)
    if not facility:
        raise EntityNotFoundException("Facility", facility_id)

    if user_role != UserRole.ADMIN and facility.owner_id != owner_id:
        raise ForbiddenException("You do not own this facility.")

    stmt = (
        select(Booking)
        .join(Resource, Booking.resource_id == Resource.id)
        .where(Resource.facility_id == facility_id)
    )
    if status is not None:
        stmt = stmt.where(Booking.status == status)

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = (await db.execute(count_stmt)).scalar() or 0

    stmt = stmt.order_by(Booking.created_at.desc()).offset(skip).limit(limit)
    bookings = (await db.execute(stmt)).scalars().all()
    return bookings, total
