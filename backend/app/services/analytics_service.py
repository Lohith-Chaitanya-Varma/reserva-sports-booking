"""
Analytics Aggregation Service adhering to RESERVA v2.11 Section 10 and M5 Phase 4 Plan v2.3.

Design invariants:
- Booking counts and verified payment revenue are aggregated in separate queries
  to avoid SQL join multiplication and attribute booking counts to booking local start
  dates while attributing revenue strictly to Payment.processed_at in facility IANA TZ.
- Only PaymentStatus.SUCCEEDED payments with non-null processed_at are counted as revenue.
- Succeeded payments missing processed_at are excluded and logged as data-integrity errors.
"""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import logging
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationException
from app.models.blackout_date import BlackoutDate
from app.models.booking import Booking
from app.models.enums import BookingStatus, PaymentStatus, UserRole
from app.models.facility import Facility
from app.models.operating_hours import OperatingHours
from app.models.payment import Payment
from app.models.resource import Resource
from app.models.user import User
from app.schemas.analytics import (
    DailyTrendPoint,
    FacilityOverviewResponse,
    FacilityPeakHoursResponse,
    FacilityTrendsResponse,
    PeakHourBucket,
    PlatformOverviewResponse,
)
from app.services import timezone_service

logger = logging.getLogger(__name__)

_FOUR_DP = Decimal("0.0001")
_TWO_DP = Decimal("0.01")


def _to_utc(dt: datetime) -> datetime:
    """Normalizes a naive or aware datetime into timezone.utc."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def resolve_local_date_window_utc(
    tz_name: str,
    period_days: int,
    reference_utc: Optional[datetime] = None,
) -> Tuple[date, date, datetime, datetime]:
    """
    Resolves an inclusive trailing [start_date_local, end_date_local] calendar window
    in the facility's IANA timezone and converts both midnight boundaries to physical UTC
    using universal DST normalization.
    """
    if period_days < 1 or period_days > 365:
        raise ValidationException("period_days must be between 1 and 365.")

    tz = ZoneInfo(tz_name)
    now_utc = (
        reference_utc.astimezone(timezone.utc)
        if reference_utc is not None
        else datetime.now(timezone.utc)
    )
    today_local = now_utc.astimezone(tz).date()
    start_date_local = today_local - timedelta(days=period_days - 1)
    end_date_local = today_local

    window_start_utc = timezone_service.normalize_local_boundary(
        start_date_local, time(0, 0, 0), tz, is_opening=True
    ).astimezone(timezone.utc)
    window_end_utc = timezone_service.normalize_local_boundary(
        end_date_local + timedelta(days=1), time(0, 0, 0), tz, is_opening=False
    ).astimezone(timezone.utc)

    return start_date_local, end_date_local, window_start_utc, window_end_utc


def compute_window_utilisation_rate(
    confirmed_ranges: Sequence[Tuple[datetime, datetime]],
    window_start_utc: datetime,
    window_end_utc: datetime,
    start_date_local: date,
    end_date_local: date,
    tz_name: str,
    hours_by_day: Mapping[int, OperatingHours],
    blackout_dates: Set[date],
    active_resource_count: int,
) -> Decimal:
    """
    Computes confirmed slot utilisation rate across [start_date_local, end_date_local]
    clamped to [window_start_utc, window_end_utc), returning 4 decimal places in [0.0000, 1.0000].
    """
    if active_resource_count <= 0 or window_end_utc <= window_start_utc:
        return Decimal("0.0000")

    open_seconds = 0.0
    total_days = (end_date_local - start_date_local).days + 1
    for offset in range(total_days):
        local_day = start_date_local + timedelta(days=offset)
        if local_day in blackout_dates:
            continue
        op_hours = hours_by_day.get(local_day.weekday())
        if not op_hours or op_hours.is_closed:
            continue
        win = timezone_service.resolve_facility_operating_window_utc(
            local_day, op_hours, tz_name
        )
        if win is not None and win[1] > win[0]:
            open_seconds += (win[1] - win[0]).total_seconds()

    total_capacity_seconds = Decimal(str(open_seconds)) * Decimal(active_resource_count)
    if total_capacity_seconds <= Decimal("0"):
        return Decimal("0.0000")

    confirmed_seconds = 0.0
    for slot_start, slot_end in confirmed_ranges:
        start_utc = _to_utc(slot_start)
        end_utc = _to_utc(slot_end)
        clamped_start = max(start_utc, window_start_utc)
        clamped_end = min(end_utc, window_end_utc)
        if clamped_end > clamped_start:
            confirmed_seconds += (clamped_end - clamped_start).total_seconds()

    raw_rate = Decimal(str(confirmed_seconds)) / total_capacity_seconds
    quantized = raw_rate.quantize(_FOUR_DP, rounding=ROUND_HALF_UP)
    if quantized < Decimal("0.0000"):
        return Decimal("0.0000")
    return min(Decimal("1.0000"), quantized)


def log_missing_processed_at_diagnostic(
    payment_ids: Sequence[Any],
    facility_id: Optional[uuid.UUID] = None,
) -> None:
    """
    Logs a structured data-integrity error when SUCCEEDED payments lack processed_at.
    Such rows are excluded from revenue aggregation until reconciled.
    """
    if not payment_ids:
        return
    sample_ids = [str(pid) for pid in payment_ids[:50]]
    scope = str(facility_id) if facility_id is not None else "platform"
    logger.error(
        "Data-integrity anomaly: %d succeeded payment(s) missing processed_at excluded from revenue (scope=%s).",
        len(payment_ids),
        scope,
        extra={
            "event": "succeeded_payment_missing_processed_at",
            "scope": scope,
            "anomalous_count": len(payment_ids),
            "anomalous_payment_ids": sample_ids,
        },
    )


def _get_field(record: Any, field: str) -> Any:
    if isinstance(record, Mapping):
        return record.get(field)
    return getattr(record, field)


def aggregate_daily_revenue_strict(
    payments: Sequence[Any],
    tz_name: str,
    facility_id: Optional[uuid.UUID] = None,
    window_start_utc: Optional[datetime] = None,
    window_end_utc: Optional[datetime] = None,
) -> Dict[date, Decimal]:
    """
    Pure helper computing daily revenue strictly from SUCCEEDED payments with non-null
    processed_at, converted into the facility's IANA timezone.

    - Excludes non-SUCCEEDED statuses (pending, failed, disputed, refund_required, refunded).
    - Excludes SUCCEEDED payments whose processed_at is None and flags via logger.error.
    """
    tz = ZoneInfo(tz_name)
    totals: Dict[date, Decimal] = {}
    missing_processed_at_ids: List[Any] = []

    for payment in payments:
        status_val = _get_field(payment, "status")
        is_succeeded = (
            status_val == PaymentStatus.SUCCEEDED
            or status_val == PaymentStatus.SUCCEEDED.value
        )
        if not is_succeeded:
            continue

        processed_at = _get_field(payment, "processed_at")
        if processed_at is None:
            missing_processed_at_ids.append(_get_field(payment, "id"))
            continue

        paid_utc = _to_utc(processed_at)
        if window_start_utc is not None and paid_utc < window_start_utc:
            continue
        if window_end_utc is not None and paid_utc >= window_end_utc:
            continue

        local_day = paid_utc.astimezone(tz).date()
        amount = Decimal(str(_get_field(payment, "amount")))
        totals[local_day] = totals.get(local_day, Decimal("0.00")) + amount

    if missing_processed_at_ids:
        log_missing_processed_at_diagnostic(missing_processed_at_ids, facility_id=facility_id)

    return {day: amt.quantize(_TWO_DP, rounding=ROUND_HALF_UP) for day, amt in totals.items()}


def build_zero_filled_trends(
    start_date_local: date,
    end_date_local: date,
    booking_counts_by_date: Mapping[date, Tuple[int, int]],
    revenue_by_date: Mapping[date, Decimal],
) -> List[DailyTrendPoint]:
    """
    Constructs a continuous ascending daily series containing exactly
    (end_date_local - start_date_local).days + 1 points with zero-filled quiet days.
    """
    points: List[DailyTrendPoint] = []
    total_days = (end_date_local - start_date_local).days + 1
    for offset in range(total_days):
        local_day = start_date_local + timedelta(days=offset)
        total_cnt, confirmed_cnt = booking_counts_by_date.get(local_day, (0, 0))
        daily_rev = revenue_by_date.get(local_day, Decimal("0.00")).quantize(
            _TWO_DP, rounding=ROUND_HALF_UP
        )
        points.append(
            DailyTrendPoint(
                date=local_day,
                booking_count=total_cnt,
                confirmed_bookings=confirmed_cnt,
                daily_revenue=daily_rev,
            )
        )
    return points


def aggregate_confirmed_peak_hours(
    bookings: Sequence[Any],
    tz_name: str,
    window_start_utc: Optional[datetime] = None,
    window_end_utc: Optional[datetime] = None,
) -> Dict[int, int]:
    """
    Pure helper aggregating booking counts per facility-local hour (0..23).

    Status & attribution rules (aligned with utilisation_rate / total_booking_hours):
    - Counts strictly BookingStatus.CONFIRMED bookings; pending holds, pending payments,
      cancelled, expired, and payment_failed bookings are excluded.
    - Attributes each confirmed booking once to the facility-local hour of its start instant
      (start_time or time_range.lower converted into tz_name).
    - Filters against half-open UTC bounds [window_start_utc, window_end_utc) when given.
    """
    tz = ZoneInfo(tz_name)
    win_start = _to_utc(window_start_utc) if window_start_utc is not None else None
    win_end = _to_utc(window_end_utc) if window_end_utc is not None else None
    counts: Dict[int, int] = {}

    for booking in bookings:
        status_val = _get_field(booking, "status")
        is_confirmed = (
            status_val == BookingStatus.CONFIRMED
            or status_val == BookingStatus.CONFIRMED.value
        )
        if not is_confirmed:
            continue

        raw_start = _get_field(booking, "start_time")
        if raw_start is None:
            time_range = _get_field(booking, "time_range")
            raw_start = getattr(time_range, "lower", None) if time_range is not None else None
        if raw_start is None:
            raise ValueError("Confirmed booking record missing start_time and time_range.lower.")

        start_utc = _to_utc(raw_start)
        if win_start is not None and start_utc < win_start:
            continue
        if win_end is not None and start_utc >= win_end:
            continue

        local_hour = start_utc.astimezone(tz).hour
        counts[local_hour] = counts.get(local_hour, 0) + 1

    return counts


def build_zero_filled_peak_hours(
    counts_by_hour: Mapping[int, int],
) -> Tuple[List[PeakHourBucket], int, List[int]]:
    """
    Constructs all 24 ascending hourly buckets (0..23) with zero-filled inactive hours,
    returning `(hourly_distribution, total_confirmed_bookings, peak_hours)`.
    """
    distribution: List[PeakHourBucket] = []
    total_confirmed = 0

    for hour in range(24):
        count = int(counts_by_hour.get(hour, 0))
        if count < 0:
            raise ValidationException("Hourly booking count cannot be negative.")
        total_confirmed += count
        distribution.append(PeakHourBucket(hour=hour, confirmed_bookings=count))

    if total_confirmed == 0:
        return distribution, 0, []

    max_count = max(bucket.confirmed_bookings for bucket in distribution)
    peak_hours = [
        bucket.hour for bucket in distribution if bucket.confirmed_bookings == max_count
    ]
    return distribution, total_confirmed, peak_hours


def resolve_platform_comparison_windows_utc(
    period_days: int = 30,
    reference_utc: Optional[datetime] = None,
) -> Tuple[date, date, date, date, datetime, datetime, datetime]:
    """
    Resolves two contiguous, non-overlapping UTC calendar windows of length `period_days`:
    - Current period:   [curr_start_utc, curr_end_utc) spanning [curr_start_date, curr_end_date]
    - Preceding period: [prev_start_utc, curr_start_utc) spanning [prev_start_date, prev_end_date]
    """
    curr_start_date, curr_end_date, curr_start_utc, curr_end_utc = resolve_local_date_window_utc(
        "UTC", period_days, reference_utc=reference_utc
    )
    prev_end_date = curr_start_date - timedelta(days=1)
    prev_start_date = curr_start_date - timedelta(days=period_days)
    prev_start_utc = curr_start_utc - timedelta(days=period_days)
    return (
        curr_start_date,
        curr_end_date,
        prev_start_date,
        prev_end_date,
        prev_start_utc,
        curr_start_utc,
        curr_end_utc,
    )


def compute_tenant_growth_metrics(
    current_count: int,
    previous_count: int,
) -> Tuple[int, Optional[Decimal]]:
    """
    Computes `(tenant_growth_delta, tenant_growth_pct)` comparing trailing current period
    newly created owner accounts against the immediately preceding equivalent period.
    Returns `pct = None` when `previous_count == 0` to avoid fabricating a percentage.
    """
    if current_count < 0 or previous_count < 0:
        raise ValidationException("Tenant period counts cannot be negative.")
    delta = current_count - previous_count
    if previous_count == 0:
        return delta, None
    pct = ((Decimal(delta) / Decimal(previous_count)) * Decimal("100")).quantize(
        _TWO_DP, rounding=ROUND_HALF_UP
    )
    return delta, pct


def aggregate_platform_user_and_tenant_metrics(
    users: Sequence[Any],
    prev_start_utc: datetime,
    curr_start_utc: datetime,
    curr_end_utc: datetime,
) -> Dict[str, Any]:
    """
    Pure helper computing platform user activity and owner/tenant growth counts from stored
    User records without inferring unstored creation timestamps.
    """
    p_start = _to_utc(prev_start_utc)
    c_start = _to_utc(curr_start_utc)
    c_end = _to_utc(curr_end_utc)

    total_users = 0
    active_users = 0
    total_customers = 0
    active_customers = 0
    total_owners = 0
    active_owners = 0
    new_tenants_curr = 0
    new_tenants_prev = 0

    for user in users:
        total_users += 1
        is_active = bool(_get_field(user, "is_active"))
        role_val = _get_field(user, "role")
        is_customer = role_val == UserRole.CUSTOMER or role_val == UserRole.CUSTOMER.value
        is_owner = role_val == UserRole.OWNER or role_val == UserRole.OWNER.value

        if is_active:
            active_users += 1
        if is_customer:
            total_customers += 1
            if is_active:
                active_customers += 1
        if is_owner:
            total_owners += 1
            if is_active:
                active_owners += 1
            created_at = _get_field(user, "created_at")
            if created_at is not None:
                created_utc = _to_utc(created_at)
                if c_start <= created_utc < c_end:
                    new_tenants_curr += 1
                elif p_start <= created_utc < c_start:
                    new_tenants_prev += 1

    delta, pct = compute_tenant_growth_metrics(new_tenants_curr, new_tenants_prev)
    return {
        "total_users": total_users,
        "active_users": active_users,
        "total_customers": total_customers,
        "active_customers": active_customers,
        "total_owners": total_owners,
        "active_owners": active_owners,
        "new_tenants_current_period": new_tenants_curr,
        "new_tenants_previous_period": new_tenants_prev,
        "tenant_growth_delta": delta,
        "tenant_growth_pct": pct,
    }


async def _check_and_log_null_processed_at(
    db: AsyncSession,
    facility_id: Optional[uuid.UUID] = None,
) -> None:
    """Checks DB for SUCCEEDED payments with NULL processed_at and logs diagnostic errors."""
    stmt = select(Payment.id).where(
        Payment.status == PaymentStatus.SUCCEEDED,
        Payment.processed_at.is_(None),
    )
    if facility_id is not None:
        stmt = (
            stmt.join(Booking, Payment.booking_id == Booking.id)
            .join(Resource, Booking.resource_id == Resource.id)
            .where(Resource.facility_id == facility_id)
        )

    anomalous_ids = list((await db.execute(stmt.order_by(Payment.created_at.asc()))).scalars().all())
    if anomalous_ids:
        log_missing_processed_at_diagnostic(anomalous_ids, facility_id=facility_id)


async def get_facility_overview(
    db: AsyncSession,
    facility: Facility,
    period_days: int = 30,
) -> FacilityOverviewResponse:
    """
    Computes facility overview metrics directly from verified PostgreSQL records:
    - All-time booking totals (total, confirmed, cancelled, confirmed hours).
    - All-time verified revenue from PaymentStatus.SUCCEEDED with non-null processed_at.
    - Trailing 30-day facility-local utilisation rate against active resources & operating schedule.
    """
    # 1. All-time booking counts & confirmed duration hours (bookings -> resources only)
    booking_stmt = (
        select(
            func.count(Booking.id).label("total_bookings"),
            func.count(Booking.id)
            .filter(Booking.status == BookingStatus.CONFIRMED)
            .label("confirmed_bookings"),
            func.count(Booking.id)
            .filter(Booking.status == BookingStatus.CANCELLED)
            .label("cancelled_bookings"),
            func.coalesce(
                func.sum(
                    func.extract(
                        "epoch",
                        func.upper(Booking.time_range) - func.lower(Booking.time_range),
                    )
                    / 3600.0
                ).filter(Booking.status == BookingStatus.CONFIRMED),
                0.0,
            ).label("confirmed_hours"),
        )
        .select_from(Booking)
        .join(Resource, Booking.resource_id == Resource.id)
        .where(Resource.facility_id == facility.id)
    )
    b_row = (await db.execute(booking_stmt)).one()

    # 2. All-time verified revenue (payments -> bookings -> resources; strict SUCCEEDED & processed_at IS NOT NULL)
    revenue_stmt = (
        select(
            func.coalesce(func.sum(Payment.amount), Decimal("0.00")).label("total_revenue")
        )
        .select_from(Payment)
        .join(Booking, Payment.booking_id == Booking.id)
        .join(Resource, Booking.resource_id == Resource.id)
        .where(
            Resource.facility_id == facility.id,
            Payment.status == PaymentStatus.SUCCEEDED,
            Payment.processed_at.is_not(None),
        )
    )
    total_revenue = Decimal(
        (await db.execute(revenue_stmt)).scalar_one()
    ).quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    await _check_and_log_null_processed_at(db, facility_id=facility.id)

    # 3. Trailing window utilisation calculation
    start_date_local, end_date_local, window_start_utc, window_end_utc = (
        resolve_local_date_window_utc(facility.timezone, period_days)
    )

    active_res_stmt = select(func.count(Resource.id)).where(
        Resource.facility_id == facility.id,
        Resource.is_active == True,  # noqa: E712
    )
    active_resource_count = int((await db.execute(active_res_stmt)).scalar_one() or 0)

    op_hours_stmt = select(OperatingHours).where(OperatingHours.facility_id == facility.id)
    op_hours_rows = (await db.execute(op_hours_stmt)).scalars().all()
    hours_by_day = {row.day_of_week: row for row in op_hours_rows}

    blackouts_stmt = select(BlackoutDate.date).where(
        BlackoutDate.facility_id == facility.id,
        BlackoutDate.date >= start_date_local,
        BlackoutDate.date <= end_date_local,
    )
    blackout_dates = set((await db.execute(blackouts_stmt)).scalars().all())

    window_range = Range(window_start_utc, window_end_utc, bounds="[)")
    confirmed_ranges_stmt = (
        select(Booking.time_range)
        .join(Resource, Booking.resource_id == Resource.id)
        .where(
            Resource.facility_id == facility.id,
            Booking.status == BookingStatus.CONFIRMED,
            Booking.time_range.overlaps(window_range),
        )
    )
    confirmed_ranges = [
        (r.lower, r.upper) for r in (await db.execute(confirmed_ranges_stmt)).scalars().all()
    ]

    utilisation_rate = compute_window_utilisation_rate(
        confirmed_ranges=confirmed_ranges,
        window_start_utc=window_start_utc,
        window_end_utc=window_end_utc,
        start_date_local=start_date_local,
        end_date_local=end_date_local,
        tz_name=facility.timezone,
        hours_by_day=hours_by_day,
        blackout_dates=blackout_dates,
        active_resource_count=active_resource_count,
    )

    total_booking_hours = Decimal(str(b_row.confirmed_hours)).quantize(
        _TWO_DP, rounding=ROUND_HALF_UP
    )

    return FacilityOverviewResponse(
        facility_id=facility.id,
        facility_name=facility.name,
        facility_timezone=facility.timezone,
        total_bookings=int(b_row.total_bookings or 0),
        confirmed_bookings=int(b_row.confirmed_bookings or 0),
        cancelled_bookings=int(b_row.cancelled_bookings or 0),
        total_revenue=total_revenue,
        total_booking_hours=total_booking_hours,
        utilisation_rate=utilisation_rate,
        period_days=period_days,
        totals_scope="all_time",
        utilisation_scope="trailing_period_days",
        utilisation_window_start_date=start_date_local,
        utilisation_window_end_date=end_date_local,
    )


async def get_facility_trends(
    db: AsyncSession,
    facility: Facility,
    period_days: int = 30,
) -> FacilityTrendsResponse:
    """
    Computes continuous zero-filled daily booking and revenue trends in facility IANA timezone.

    - Booking counts group strictly by lower(Booking.time_range) in facility.timezone.
    - Daily revenue groups strictly by Payment.processed_at in facility.timezone for
      PaymentStatus.SUCCEEDED rows with non-null processed_at.
    """
    start_date_local, end_date_local, window_start_utc, window_end_utc = (
        resolve_local_date_window_utc(facility.timezone, period_days)
    )

    # Query 1: Booking counts grouped by booking local start date
    booking_day_expr = func.date(
        func.timezone(facility.timezone, func.lower(Booking.time_range))
    )
    booking_trends_stmt = (
        select(
            booking_day_expr.label("day"),
            func.count(Booking.id).label("booking_count"),
            func.count(Booking.id)
            .filter(Booking.status == BookingStatus.CONFIRMED)
            .label("confirmed_bookings"),
        )
        .select_from(Booking)
        .join(Resource, Booking.resource_id == Resource.id)
        .where(
            Resource.facility_id == facility.id,
            func.lower(Booking.time_range) >= window_start_utc,
            func.lower(Booking.time_range) < window_end_utc,
        )
        .group_by(booking_day_expr)
    )
    booking_rows = (await db.execute(booking_trends_stmt)).all()
    booking_counts_by_date: Dict[date, Tuple[int, int]] = {
        row.day: (int(row.booking_count or 0), int(row.confirmed_bookings or 0))
        for row in booking_rows
    }

    # Query 2: Daily revenue grouped strictly by Payment.processed_at in facility IANA TZ
    revenue_day_expr = func.date(func.timezone(facility.timezone, Payment.processed_at))
    revenue_trends_stmt = (
        select(
            revenue_day_expr.label("day"),
            func.coalesce(func.sum(Payment.amount), Decimal("0.00")).label("daily_revenue"),
        )
        .select_from(Payment)
        .join(Booking, Payment.booking_id == Booking.id)
        .join(Resource, Booking.resource_id == Resource.id)
        .where(
            Resource.facility_id == facility.id,
            Payment.status == PaymentStatus.SUCCEEDED,
            Payment.processed_at.is_not(None),
            Payment.processed_at >= window_start_utc,
            Payment.processed_at < window_end_utc,
        )
        .group_by(revenue_day_expr)
    )
    revenue_rows = (await db.execute(revenue_trends_stmt)).all()
    revenue_by_date: Dict[date, Decimal] = {
        row.day: Decimal(row.daily_revenue).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        for row in revenue_rows
    }

    await _check_and_log_null_processed_at(db, facility_id=facility.id)

    trends = build_zero_filled_trends(
        start_date_local=start_date_local,
        end_date_local=end_date_local,
        booking_counts_by_date=booking_counts_by_date,
        revenue_by_date=revenue_by_date,
    )

    return FacilityTrendsResponse(
        facility_id=facility.id,
        facility_timezone=facility.timezone,
        period_days=period_days,
        trends=trends,
    )


async def get_facility_peak_hours(
    db: AsyncSession,
    facility: Facility,
    period_days: int = 30,
) -> FacilityPeakHoursResponse:
    """
    Computes 24-hour booking distribution (hours 0..23) in the facility's IANA timezone
    across the trailing `period_days` local calendar window.

    - Counts strictly BookingStatus.CONFIRMED bookings (aligned with utilisation_rate and
      total_booking_hours); pending, cancelled, expired, and payment_failed bookings are excluded.
    - Converts lower(Booking.time_range) to facility.timezone in PostgreSQL before extracting hour.
    - Joins strictly Booking -> Resource (many-to-one) to prevent join multiplication.
    - Includes historical confirmed bookings on currently inactive resources.
    """
    start_date_local, end_date_local, window_start_utc, window_end_utc = (
        resolve_local_date_window_utc(facility.timezone, period_days)
    )

    local_hour_expr = func.extract(
        "hour",
        func.timezone(facility.timezone, func.lower(Booking.time_range)),
    )
    peak_hours_stmt = (
        select(
            local_hour_expr.label("local_hour"),
            func.count(Booking.id).label("confirmed_bookings"),
        )
        .select_from(Booking)
        .join(Resource, Booking.resource_id == Resource.id)
        .where(
            Resource.facility_id == facility.id,
            Booking.status == BookingStatus.CONFIRMED,
            func.lower(Booking.time_range) >= window_start_utc,
            func.lower(Booking.time_range) < window_end_utc,
        )
        .group_by(local_hour_expr)
    )
    rows = (await db.execute(peak_hours_stmt)).all()
    counts_by_hour: Dict[int, int] = {
        int(row.local_hour): int(row.confirmed_bookings or 0)
        for row in rows
        if row.local_hour is not None
    }

    distribution, total_confirmed, peak_hours = build_zero_filled_peak_hours(counts_by_hour)

    return FacilityPeakHoursResponse(
        facility_id=facility.id,
        facility_timezone=facility.timezone,
        period_days=period_days,
        period_start_date=start_date_local,
        period_end_date=end_date_local,
        counted_status="confirmed",
        total_confirmed_bookings=total_confirmed,
        peak_hours=peak_hours,
        hourly_distribution=distribution,
    )


async def get_platform_overview(
    db: AsyncSession,
    period_days: int = 30,
) -> PlatformOverviewResponse:
    """
    Computes platform-wide cross-tenant metrics strictly from verified PostgreSQL records:
    - All-time/current platform counts & verified GMV (`totals_scope="all_time"`):
      `total_users`, `active_users`, `total_customers`, `active_customers`, `total_owners`,
      `active_owners`, `total_facilities`, `active_facilities`, `total_bookings`,
      `confirmed_bookings`, and `platform_gmv` (SUCCEEDED with non-null `processed_at`).
    - Trailing `period_days` UTC calendar growth (`growth_scope="trailing_period_days"`):
      compares newly created `User` rows with `role=OWNER` (tenants) and `Facility` rows
      in `[period_start_date, period_end_date]` against the immediately preceding
      `period_days` UTC window `[previous_period_start_date, previous_period_end_date]`.
    - Executes 4 separate single-table aggregate queries with zero join multiplication.
    """
    (
        curr_start_date,
        curr_end_date,
        prev_start_date,
        prev_end_date,
        prev_start_utc,
        curr_start_utc,
        curr_end_utc,
    ) = resolve_platform_comparison_windows_utc(period_days)

    users_stmt = select(
        func.count(User.id).label("total_users"),
        func.count(User.id).filter(User.is_active == True).label("active_users"),  # noqa: E712
        func.count(User.id).filter(User.role == UserRole.CUSTOMER).label("total_customers"),
        func.count(User.id)
        .filter(User.role == UserRole.CUSTOMER, User.is_active == True)  # noqa: E712
        .label("active_customers"),
        func.count(User.id).filter(User.role == UserRole.OWNER).label("total_owners"),
        func.count(User.id)
        .filter(User.role == UserRole.OWNER, User.is_active == True)  # noqa: E712
        .label("active_owners"),
        func.count(User.id)
        .filter(
            User.role == UserRole.OWNER,
            User.created_at >= curr_start_utc,
            User.created_at < curr_end_utc,
        )
        .label("new_tenants_current_period"),
        func.count(User.id)
        .filter(
            User.role == UserRole.OWNER,
            User.created_at >= prev_start_utc,
            User.created_at < curr_start_utc,
        )
        .label("new_tenants_previous_period"),
    )
    u_row = (await db.execute(users_stmt)).one()

    fac_stmt = select(
        func.count(Facility.id).label("total_facilities"),
        func.count(Facility.id).filter(Facility.is_active == True).label("active_facilities"),  # noqa: E712
        func.count(Facility.id)
        .filter(
            Facility.created_at >= curr_start_utc,
            Facility.created_at < curr_end_utc,
        )
        .label("new_facilities_current_period"),
        func.count(Facility.id)
        .filter(
            Facility.created_at >= prev_start_utc,
            Facility.created_at < curr_start_utc,
        )
        .label("new_facilities_previous_period"),
    )
    f_row = (await db.execute(fac_stmt)).one()

    booking_stmt = select(
        func.count(Booking.id).label("total_bookings"),
        func.count(Booking.id)
        .filter(Booking.status == BookingStatus.CONFIRMED)
        .label("confirmed_bookings"),
    )
    b_row = (await db.execute(booking_stmt)).one()

    gmv_stmt = select(
        func.coalesce(func.sum(Payment.amount), Decimal("0.00")).label("platform_gmv")
    ).where(
        Payment.status == PaymentStatus.SUCCEEDED,
        Payment.processed_at.is_not(None),
    )
    platform_gmv = Decimal((await db.execute(gmv_stmt)).scalar_one()).quantize(
        _TWO_DP, rounding=ROUND_HALF_UP
    )

    await _check_and_log_null_processed_at(db, facility_id=None)

    new_tenants_curr = int(u_row.new_tenants_current_period or 0)
    new_tenants_prev = int(u_row.new_tenants_previous_period or 0)
    tenant_growth_delta, tenant_growth_pct = compute_tenant_growth_metrics(
        new_tenants_curr, new_tenants_prev
    )

    return PlatformOverviewResponse(
        total_users=int(u_row.total_users or 0),
        active_users=int(u_row.active_users or 0),
        total_customers=int(u_row.total_customers or 0),
        active_customers=int(u_row.active_customers or 0),
        total_owners=int(u_row.total_owners or 0),
        active_owners=int(u_row.active_owners or 0),
        total_facilities=int(f_row.total_facilities or 0),
        active_facilities=int(f_row.active_facilities or 0),
        total_bookings=int(b_row.total_bookings or 0),
        confirmed_bookings=int(b_row.confirmed_bookings or 0),
        platform_gmv=platform_gmv,
        period_days=period_days,
        period_timezone="UTC",
        totals_scope="all_time",
        growth_scope="trailing_period_days",
        period_start_date=curr_start_date,
        period_end_date=curr_end_date,
        previous_period_start_date=prev_start_date,
        previous_period_end_date=prev_end_date,
        new_tenants_current_period=new_tenants_curr,
        new_tenants_previous_period=new_tenants_prev,
        tenant_growth_delta=tenant_growth_delta,
        tenant_growth_pct=tenant_growth_pct,
        new_facilities_current_period=int(f_row.new_facilities_current_period or 0),
        new_facilities_previous_period=int(f_row.new_facilities_previous_period or 0),
    )
