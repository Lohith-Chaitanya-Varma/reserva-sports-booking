"""
Transactional Booking Engine & Concurrency Control Service.
Adheres strictly to RESERVA v2.11 Sections 7.7, 7.7b, 8, and 11.
"""
import hashlib
import uuid
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from typing import List, Optional, Tuple
from zoneinfo import ZoneInfo
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    BookingConflictException,
    EntityNotFoundException,
    ForbiddenException,
    IdempotencyConflictException,
    InvalidStateTransitionException,
    ValidationException,
)
from app.models.blackout_date import BlackoutDate
from app.models.booking import Booking
from app.models.enums import BookingStatus, IdempotencyStatus, UserRole
from app.models.facility import Facility
from app.models.idempotency import IdempotencyRegistry
from app.models.operating_hours import OperatingHours
from app.models.pricing_rule import PricingRule
from app.models.resource import Resource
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
    if start_time.tzinfo is None or end_time.tzinfo is None:
        raise ValueError("Booking timestamps must be timezone-aware.")

    start_utc = start_time.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    end_utc = end_time.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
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
    Validates requested slot duration, blackout dates, and operating hours,
    and calculates slot price using dynamic pricing engine.
    """
    duration_minutes = int((end_utc - start_utc).total_seconds() / 60)
    if duration_minutes <= 0 or duration_minutes % resource.slot_duration_minutes != 0:
        raise ValidationException(
            f"Requested duration ({duration_minutes}m) must be a positive multiple of resource slot duration ({resource.slot_duration_minutes}m)."
        )

    tz = ZoneInfo(facility.timezone)
    slot_local_start = start_utc.astimezone(tz)
    local_date = slot_local_start.date()

    # 1. Blackout date check
    stmt_blackout = select(BlackoutDate).where(
        BlackoutDate.facility_id == facility.id,
        BlackoutDate.date == local_date,
    )
    blackout = (await db.execute(stmt_blackout)).scalar_one_or_none()
    if blackout:
        raise ValidationException(f"Requested date {local_date} is closed due to blackout: {blackout.reason or 'No reason provided'}.")

    # 2. Operating hours check
    weekday = local_date.weekday()
    stmt_hours = select(OperatingHours).where(
        OperatingHours.facility_id == facility.id,
        OperatingHours.day_of_week == weekday,
    )
    op_hours = (await db.execute(stmt_hours)).scalar_one_or_none()
    if not op_hours or op_hours.is_closed:
        raise ValidationException(f"Facility is closed on weekday {weekday}.")

    window = timezone_service.resolve_facility_operating_window_utc(local_date, op_hours, facility.timezone)
    if not window:
        raise ValidationException("Facility has no operating window on requested date.")

    window_start_utc, window_end_utc = window
    if start_utc < window_start_utc or end_utc > window_end_utc:
        raise ValidationException("Requested booking slot falls outside facility operating hours.")

    # 3. Dynamic pricing resolution
    stmt_rules = select(PricingRule).where(
        or_(
            PricingRule.resource_id == resource.id,
            PricingRule.resource_id.is_(None),
        )
    )
    rules = (await db.execute(stmt_rules)).scalars().all()
    slot_price, _ = pricing_service.calculate_slot_price(rules, start_utc, tz, duration_minutes)
    return slot_price


async def create_booking_hold(
    db: AsyncSession,
    customer_id: uuid.UUID,
    data: BookingCreateRequest,
) -> Booking:
    """
    Transactional booking hold creation enforcing:
    1. Pre-flight validation (active facility & active resource).
    2. Mechanism A: Synchronous per-resource expiration sweep.
    3. Timezone-safe operating hours, blackout, and dynamic pricing evaluation.
    4. Deterministic IETF request fingerprinting.
    5. Registry-first SAVEPOINT insertion with GiST exclusion constraint concurrency protection.
    """
    # 1. Pre-flight entity validation
    resource = await db.get(Resource, data.resource_id)
    if not resource or not resource.is_active:
        raise EntityNotFoundException("Resource", data.resource_id)

    facility = await db.get(Facility, resource.facility_id)
    if not facility or not facility.is_active:
        raise EntityNotFoundException("Facility", resource.facility_id)

    # 2. Mechanism A: Synchronous per-resource hold expiration sweep
    await db.execute(
        update(Booking)
        .where(
            Booking.resource_id == data.resource_id,
            Booking.status == BookingStatus.PENDING_HOLD,
            Booking.expires_at < func.now(),
        )
        .values(status=BookingStatus.EXPIRED, updated_at=func.now())
        .execution_options(synchronize_session=False)
    )

    # 3. Temporal & pricing validation
    slot_price = await validate_and_price_booking_slot(facility, resource, data.start_time, data.end_time, db)

    # 4. Canonical request hash
    request_hash = compute_canonical_request_hash(
        customer_id, data.resource_id, data.start_time, data.end_time, data.notes
    )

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

            # Parameter mismatch validation
            if existing_reg.request_hash != request_hash:
                await db.rollback()
                raise IdempotencyConflictException("Idempotency key already used with different request parameters.")

            # Archived replay
            if existing_reg.status == IdempotencyStatus.ARCHIVED:
                await db.commit()
                return existing_reg.response_payload

            # Active replay
            existing_booking = (await db.execute(
                select(Booking).where(Booking.id == existing_reg.booking_id)
            )).scalar_one_or_none()

            await db.commit()
            return existing_booking

        # Collision 2: Exclusion constraint violation (slot overlap 23P01)
        if sqlstate == "23P01" or "no_overlapping_active_bookings" in constraint_name:
            await db.rollback()
            raise BookingConflictException("This time slot is no longer available.")

        await db.rollback()
        raise


async def cancel_booking(
    db: AsyncSession,
    booking_id: uuid.UUID,
    current_user_id: uuid.UUID,
    user_role: UserRole,
    cancellation_reason: Optional[str] = None,
) -> Booking:
    """
    Cancels an active booking, releases its slot reservation, and sets cancelled_at.
    Authorized for the owning customer, facility owner, or administrator.
    """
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

    transition_booking(booking, BookingStatus.CANCELLED)
    if cancellation_reason:
        booking.cancellation_reason = cancellation_reason

    await db.commit()
    return booking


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
