"""
Availability Calculation Service adhering to RESERVA v2.11 Section 11.
Provides monotonic UTC-first slot generation, universal DST normalization,
blackout date filtering, and Milestone 4 booking collision interface.
"""
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import List, Optional, Tuple
from zoneinfo import ZoneInfo
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFoundException
from app.models.blackout_date import BlackoutDate
from app.models.booking import Booking
from app.models.enums import BookingStatus
from app.models.facility import Facility
from app.models.operating_hours import OperatingHours
from app.models.pricing_rule import PricingRule
from app.models.resource import Resource
from app.schemas.availability import AvailabilityResponse, SlotResponse
from app.services import pricing_service, timezone_service


def validate_occupied_intervals(
    occupied_intervals: Optional[List[Tuple[datetime, datetime]]]
) -> List[Tuple[datetime, datetime]]:
    """
    Validates and normalizes occupied intervals for booking collision detection:
    1. Requires timezone-aware datetimes.
    2. Normalizes endpoints to UTC physical timeline.
    3. Enforces strict chronological invariant: start < end.
    """
    if not occupied_intervals:
        return []

    validated: List[Tuple[datetime, datetime]] = []
    for occ_start, occ_end in occupied_intervals:
        if occ_start.tzinfo is None or occ_start.tzinfo.utcoffset(occ_start) is None:
            raise ValueError("Occupied interval endpoints must be timezone-aware.")
        if occ_end.tzinfo is None or occ_end.tzinfo.utcoffset(occ_end) is None:
            raise ValueError("Occupied interval endpoints must be timezone-aware.")

        occ_start_utc = occ_start.astimezone(timezone.utc)
        occ_end_utc = occ_end.astimezone(timezone.utc)

        if occ_start_utc >= occ_end_utc:
            raise ValueError("Occupied interval start must be strictly before end.")

        validated.append((occ_start_utc, occ_end_utc))

    return validated


def generate_available_slots(
    facility: Facility,
    resource: Resource,
    target_date: date,
    op_hours: Optional[OperatingHours],
    blackout_dates: List[date],
    pricing_rules: List[PricingRule],
    occupied_intervals: Optional[List[Tuple[datetime, datetime]]] = None,
) -> List[SlotResponse]:
    """
    Generates bookable slots by stepping monotonically in UTC physical time.
    Immune to DST anomalies: UTC has no gaps, no repeated hours, and exactly 3600 seconds per hour.
    """
    valid_occupied = validate_occupied_intervals(occupied_intervals)

    # 1. Target Date Blackout Check
    if target_date in blackout_dates:
        return []

    # 2. Operating Hours Check
    if not op_hours or op_hours.is_closed:
        return []

    # 3. Resolve Physical UTC Operating Window
    window = timezone_service.resolve_facility_operating_window_utc(
        target_date, op_hours, facility.timezone
    )
    if not window:
        return []

    start_utc, end_utc = window
    tz = ZoneInfo(facility.timezone)
    slot_delta = timedelta(minutes=resource.slot_duration_minutes)
    slots: List[SlotResponse] = []
    current_utc = start_utc

    # 4. Monotonic UTC Stepping
    while current_utc + slot_delta <= end_utc:
        slot_end_utc = current_utc + slot_delta
        slot_local_start = current_utc.astimezone(tz)
        slot_local_end = slot_end_utc.astimezone(tz)

        # Check overnight schedule blackout boundary
        if slot_local_start.date() != target_date and slot_local_start.date() in blackout_dates:
            current_utc = slot_end_utc
            continue

        # Check collision against occupied intervals (half-open predicate)
        is_occupied = any(
            current_utc < occ_end and occ_start < slot_end_utc
            for occ_start, occ_end in valid_occupied
        )

        if not is_occupied:
            price, _ = pricing_service.calculate_slot_price(
                pricing_rules, current_utc, tz, resource.slot_duration_minutes
            )

            # Format UTC string e.g. "2025-01-15T04:30:00Z"
            utc_start_str = current_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
            utc_end_str = slot_end_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

            slots.append(
                SlotResponse(
                    start=utc_start_str,
                    end=utc_end_str,
                    start_local=slot_local_start.isoformat(),
                    end_local=slot_local_end.isoformat(),
                    price=str(price),
                    currency="USD",
                )
            )

        current_utc = slot_end_utc

    return slots


async def get_resource_availability(
    db: AsyncSession,
    resource_id: uuid.UUID,
    target_date: date,
    occupied_intervals: Optional[List[Tuple[datetime, datetime]]] = None,
) -> AvailabilityResponse:
    """
    Orchestrates resource availability retrieval:
    1. Validates active parent resource and active parent facility.
    2. Fetches operating hours for target date's weekday.
    3. Fetches blackout dates and active pricing rules.
    4. Computes slots via monotonic UTC generation.
    """
    # 1. Fetch Resource
    stmt_res = select(Resource).where(Resource.id == resource_id, Resource.is_active == True)  # noqa: E712
    resource = (await db.execute(stmt_res)).scalar_one_or_none()
    if not resource:
        raise EntityNotFoundException("Resource", resource_id)

    # 2. Fetch Parent Facility
    stmt_fac = select(Facility).where(Facility.id == resource.facility_id, Facility.is_active == True)  # noqa: E712
    facility = (await db.execute(stmt_fac)).scalar_one_or_none()
    if not facility:
        raise EntityNotFoundException("Facility", resource.facility_id)

    # 3. Fetch Operating Hours for target_date.weekday() (0=Monday, 6=Sunday)
    weekday = target_date.weekday()
    stmt_hours = select(OperatingHours).where(
        OperatingHours.facility_id == facility.id,
        OperatingHours.day_of_week == weekday,
    )
    op_hours = (await db.execute(stmt_hours)).scalar_one_or_none()

    # 4. Fetch Blackout Dates for facility
    stmt_blackouts = select(BlackoutDate.date).where(BlackoutDate.facility_id == facility.id)
    blackout_dates = list((await db.execute(stmt_blackouts)).scalars().all())

    # 5. Fetch Pricing Rules for resource
    stmt_pricing = select(PricingRule).where(PricingRule.resource_id == resource.id)
    pricing_rules = list((await db.execute(stmt_pricing)).scalars().all())

    # 6. Query Active Database Bookings & Holds if occupied_intervals not provided
    if occupied_intervals is None:
        tz = ZoneInfo(facility.timezone)
        # 6a. DST-safe local day boundaries
        day_start_local = timezone_service.normalize_local_boundary(
            target_date, time(0, 0, 0), tz, is_opening=True
        )
        day_end_local = timezone_service.normalize_local_boundary(
            target_date + timedelta(days=1), time(0, 0, 0), tz, is_opening=False
        )
        day_start_utc = day_start_local.astimezone(timezone.utc)
        day_end_utc = day_end_local.astimezone(timezone.utc)

        # 6b. Extend boundary if overnight schedule extends past following midnight
        window = timezone_service.resolve_facility_operating_window_utc(
            target_date, op_hours, facility.timezone
        ) if (op_hours and not op_hours.is_closed) else None

        query_end_utc = max(day_end_utc, window[1]) if window else day_end_utc
        query_range = Range(day_start_utc, query_end_utc, bounds="[)")

        # 6c. Query overlapping active bookings using native PostgreSQL && operator
        stmt_occupied = (
            select(Booking.time_range)
            .where(
                Booking.resource_id == resource_id,
                Booking.status.in_([
                    BookingStatus.PENDING_HOLD,
                    BookingStatus.PENDING_PAYMENT,
                    BookingStatus.CONFIRMED,
                ]),
                or_(
                    Booking.status == BookingStatus.CONFIRMED,
                    and_(
                        Booking.status.in_([
                            BookingStatus.PENDING_HOLD,
                            BookingStatus.PENDING_PAYMENT,
                        ]),
                        Booking.expires_at > func.clock_timestamp(),
                    ),
                ),
                Booking.time_range.overlaps(query_range),
            )
        )
        booking_ranges = (await db.execute(stmt_occupied)).scalars().all()
        occupied_intervals = [(r.lower, r.upper) for r in booking_ranges]

    # 7. Generate Available Slots
    slots = generate_available_slots(
        facility=facility,
        resource=resource,
        target_date=target_date,
        op_hours=op_hours,
        blackout_dates=blackout_dates,
        pricing_rules=pricing_rules,
        occupied_intervals=occupied_intervals,
    )

    return AvailabilityResponse(
        facility_timezone=facility.timezone,
        date=target_date,
        slots=slots,
    )

