"""
Unit Tests for Availability Calculation Engine.
Adheres to RESERVA v2.11 Section 11 and Milestone 3 Planning Report.
"""
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import operator
import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql import operators
from sqlalchemy.sql.elements import BinaryExpression, BooleanClauseList, Grouping
from sqlalchemy.sql.functions import Function as SQLFunction

from app.models.booking import Booking
from app.models.enums import BookingStatus
from app.models.facility import Facility
from app.models.operating_hours import OperatingHours
from app.models.pricing_rule import PricingRule
from app.models.resource import Resource
from app.services.availability_service import (
    generate_available_slots,
    get_resource_availability,
    validate_occupied_intervals,
)


@pytest.fixture
def test_facility():
    return Facility(
        id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        name="Smash Arena",
        slug="smash-arena-a1b2c3",
        sport_categories=["badminton"],
        timezone="America/New_York",
        hold_duration_minutes=10,
        is_active=True,
    )


@pytest.fixture
def test_resource(test_facility):
    return Resource(
        id=uuid.uuid4(),
        facility_id=test_facility.id,
        name="Court 1",
        sport_type="badminton",
        slot_duration_minutes=60,
        is_active=True,
    )


@pytest.fixture
def base_pricing_rule(test_resource):
    return PricingRule(
        id=uuid.uuid4(),
        resource_id=test_resource.id,
        name="Base Rate $40",
        price_per_hour=Decimal("40.00"),
        priority=0,
        updated_at=datetime.now(timezone.utc),
    )


class TestAvailabilitySlotGeneration:
    """Tests for monotonic UTC slot generation across operating modes."""

    def test_standard_daytime_slots(self, test_facility, test_resource, base_pricing_rule):
        """08:00 to 12:00 schedule yields exactly 4 hourly slots."""
        op_hours = OperatingHours(
            id=uuid.uuid4(),
            facility_id=test_facility.id,
            day_of_week=0,
            is_closed=False,
            is_24_hours=False,
            open_time=time(8, 0, 0),
            close_time=time(12, 0, 0),
        )
        target_date = date(2025, 6, 16)  # Monday
        slots = generate_available_slots(
            facility=test_facility,
            resource=test_resource,
            target_date=target_date,
            op_hours=op_hours,
            blackout_dates=[],
            pricing_rules=[base_pricing_rule],
        )
        assert len(slots) == 4
        assert slots[0].start_local.startswith("2025-06-16T08:00:00")
        assert slots[0].price == "40.00"
        assert slots[3].start_local.startswith("2025-06-16T11:00:00")
        assert slots[3].end_local.startswith("2025-06-16T12:00:00")

    def test_24h_continuous_spring_forward_yields_23_slots(self, test_facility, test_resource, base_pricing_rule):
        """On 2025-03-09 in America/New_York (23h day), 24h schedule yields exactly 23 hourly slots."""
        op_hours = OperatingHours(
            id=uuid.uuid4(),
            facility_id=test_facility.id,
            day_of_week=6,
            is_closed=False,
            is_24_hours=True,
            open_time=None,
            close_time=None,
        )
        target_date = date(2025, 3, 9)  # Spring-forward Sunday
        slots = generate_available_slots(
            facility=test_facility,
            resource=test_resource,
            target_date=target_date,
            op_hours=op_hours,
            blackout_dates=[],
            pricing_rules=[base_pricing_rule],
        )
        assert len(slots) == 23

    def test_24h_continuous_fall_back_yields_25_slots(self, test_facility, test_resource, base_pricing_rule):
        """On 2025-11-02 in America/New_York (25h day), 24h schedule yields exactly 25 hourly slots."""
        op_hours = OperatingHours(
            id=uuid.uuid4(),
            facility_id=test_facility.id,
            day_of_week=6,
            is_closed=False,
            is_24_hours=True,
            open_time=None,
            close_time=None,
        )
        target_date = date(2025, 11, 2)  # Fall-back Sunday
        slots = generate_available_slots(
            facility=test_facility,
            resource=test_resource,
            target_date=target_date,
            op_hours=op_hours,
            blackout_dates=[],
            pricing_rules=[base_pricing_rule],
        )
        assert len(slots) == 25

    def test_overnight_schedule_crosses_midnight(self, test_facility, test_resource, base_pricing_rule):
        """18:00 to 02:00 overnight schedule yields 8 slots crossing midnight."""
        op_hours = OperatingHours(
            id=uuid.uuid4(),
            facility_id=test_facility.id,
            day_of_week=4,
            is_closed=False,
            is_24_hours=False,
            open_time=time(18, 0, 0),
            close_time=time(2, 0, 0),
        )
        target_date = date(2025, 6, 20)  # Friday
        slots = generate_available_slots(
            facility=test_facility,
            resource=test_resource,
            target_date=target_date,
            op_hours=op_hours,
            blackout_dates=[],
            pricing_rules=[base_pricing_rule],
        )
        assert len(slots) == 8
        assert slots[0].start_local.startswith("2025-06-20T18:00:00")
        assert slots[-1].start_local.startswith("2025-06-21T01:00:00")
        assert slots[-1].end_local.startswith("2025-06-21T02:00:00")


class TestBlackoutAndOccupiedIntervals:
    """Tests for blackout date suppression and Milestone 4 booking collision filtering."""

    def test_target_date_blackout_suppresses_all_slots(self, test_facility, test_resource, base_pricing_rule):
        """If target date is blacked out, 0 slots are returned."""
        op_hours = OperatingHours(
            id=uuid.uuid4(),
            facility_id=test_facility.id,
            day_of_week=0,
            is_closed=False,
            is_24_hours=False,
            open_time=time(8, 0, 0),
            close_time=time(22, 0, 0),
        )
        target_date = date(2025, 12, 25)
        slots = generate_available_slots(
            facility=test_facility,
            resource=test_resource,
            target_date=target_date,
            op_hours=op_hours,
            blackout_dates=[date(2025, 12, 25)],
            pricing_rules=[base_pricing_rule],
        )
        assert len(slots) == 0

    def test_overnight_schedule_blackout_boundary(self, test_facility, test_resource, base_pricing_rule):
        """Overnight Dec 24 (18:00-02:00) with Dec 25 blacked out suppresses post-midnight slots only."""
        op_hours = OperatingHours(
            id=uuid.uuid4(),
            facility_id=test_facility.id,
            day_of_week=2,
            is_closed=False,
            is_24_hours=False,
            open_time=time(18, 0, 0),
            close_time=time(2, 0, 0),
        )
        target_date = date(2025, 12, 24)
        slots = generate_available_slots(
            facility=test_facility,
            resource=test_resource,
            target_date=target_date,
            op_hours=op_hours,
            blackout_dates=[date(2025, 12, 25)],  # Dec 25 is holiday
            pricing_rules=[base_pricing_rule],
        )
        # 18:00 to 00:00 are on Dec 24 (6 slots: 18, 19, 20, 21, 22, 23).
        # 00:00 to 02:00 on Dec 25 are suppressed.
        assert len(slots) == 6
        assert slots[-1].start_local.startswith("2025-12-24T23:00:00")
        assert slots[-1].end_local.startswith("2025-12-25T00:00:00")

    def test_occupied_intervals_half_open_filtering(self, test_facility, test_resource, base_pricing_rule):
        """Occupied interval [14:00Z, 15:00Z) filters middle slot; adjacent slots remain available."""
        # Facility in UTC
        test_facility.timezone = "UTC"
        op_hours = OperatingHours(
            id=uuid.uuid4(),
            facility_id=test_facility.id,
            day_of_week=0,
            is_closed=False,
            is_24_hours=False,
            open_time=time(13, 0, 0),
            close_time=time(16, 0, 0),
        )
        target_date = date(2025, 6, 16)

        # Booking occupies [14:00Z, 15:00Z)
        occupied = [
            (
                datetime(2025, 6, 16, 14, 0, 0, tzinfo=timezone.utc),
                datetime(2025, 6, 16, 15, 0, 0, tzinfo=timezone.utc),
            )
        ]
        slots = generate_available_slots(
            facility=test_facility,
            resource=test_resource,
            target_date=target_date,
            op_hours=op_hours,
            blackout_dates=[],
            pricing_rules=[base_pricing_rule],
            occupied_intervals=occupied,
        )
        # Should have 2 slots: 13:00-14:00 and 15:00-16:00
        assert len(slots) == 2
        assert slots[0].start == "2025-06-16T13:00:00Z"
        assert slots[0].end == "2025-06-16T14:00:00Z"
        assert slots[1].start == "2025-06-16T15:00:00Z"
        assert slots[1].end == "2025-06-16T16:00:00Z"

    def test_validate_occupied_intervals_rejects_naive_and_invalid(self):
        """Validates that naive datetimes and start >= end are rejected."""
        # 1. Naive datetime rejected
        naive_dt = datetime(2025, 6, 16, 10, 0, 0)
        aware_dt = datetime(2025, 6, 16, 11, 0, 0, tzinfo=timezone.utc)
        with pytest.raises(ValueError, match="must be timezone-aware"):
            validate_occupied_intervals([(naive_dt, aware_dt)])

        # 2. start >= end rejected
        t1 = datetime(2025, 6, 16, 12, 0, 0, tzinfo=timezone.utc)
        t0 = datetime(2025, 6, 16, 11, 0, 0, tzinfo=timezone.utc)
        with pytest.raises(ValueError, match="must be strictly before end"):
            validate_occupied_intervals([(t1, t0)])

        with pytest.raises(ValueError, match="must be strictly before end"):
            validate_occupied_intervals([(t0, t0)])


class _FakeExecuteResult:
    """Minimal AsyncSession execute result stub for non-DB unit tests."""

    def __init__(self, scalar_val=None, scalars_list=None):
        self._scalar_val = scalar_val
        self._scalars_list = scalars_list if scalars_list is not None else []

    def scalar_one_or_none(self):
        return self._scalar_val

    def scalars(self):
        return self

    def all(self):
        return self._scalars_list


class _CapturingFakeAsyncSession:
    """AsyncSession test double that records SQLAlchemy statements without DB I/O."""

    def __init__(self, results):
        self._results = list(results)
        self.executed_statements = []

    async def execute(self, stmt):
        self.executed_statements.append(stmt)
        return self._results.pop(0)


def _eval_booking_filter_expr(expr, status: BookingStatus, expires_at, clock_ts: datetime) -> bool:
    """Evaluate SQLAlchemy status/expiration WHERE clauses captured from stmt_occupied."""
    if isinstance(expr, Grouping):
        return _eval_booking_filter_expr(expr.element, status, expires_at, clock_ts)

    if isinstance(expr, BooleanClauseList):
        # Skip the time_range && query_range clause when testing status/expiration filtering
        sub_results = [
            _eval_booking_filter_expr(clause, status, expires_at, clock_ts)
            for clause in expr.clauses
        ]
        return all(sub_results) if expr.operator is operator.and_ else any(sub_results)

    if isinstance(expr, BinaryExpression):
        left_key = getattr(expr.left, "key", None)
        if left_key in ("resource_id", "time_range"):
            return True

        if left_key == "status":
            if expr.operator is operator.eq:
                return status == expr.right.value
            if expr.operator is operator.ne:
                return status != expr.right.value
            if expr.operator is operators.in_op:
                vals = getattr(expr.right, "value", None)
                if vals is None and hasattr(expr.right, "element"):
                    vals = expr.right.element.value
                if vals is not None:
                    return status in set(vals)

        if left_key == "expires_at" and expr.operator is operator.gt:
            if not isinstance(expr.right, SQLFunction) or expr.right.name.lower() != "clock_timestamp":
                raise AssertionError(
                    f"Expected clock_timestamp() in expires_at comparison, got {expr.right!r}"
                )
            if expires_at is None:
                return False
            return expires_at > clock_ts

    raise AssertionError(f"Unexpected SQLAlchemy filter expression in stmt_occupied: {expr!r}")


class TestAvailabilityOccupiedBookingQuery:
    """Unit tests verifying Defect 1.1 query semantics and index metadata without DB access."""

    @pytest.mark.anyio
    async def test_occupied_query_uses_clock_timestamp_and_blocks_expected_statuses(
        self, test_facility, test_resource, base_pricing_rule
    ):
        test_facility.timezone = "UTC"
        target_date = date(2026, 12, 15)  # Tuesday (weekday=1)
        op_hours = OperatingHours(
            id=uuid.uuid4(),
            facility_id=test_facility.id,
            day_of_week=target_date.weekday(),
            is_closed=False,
            is_24_hours=False,
            open_time=time(8, 0, 0),
            close_time=time(13, 0, 0),
        )
        fake_db = _CapturingFakeAsyncSession([
            _FakeExecuteResult(scalar_val=test_resource),
            _FakeExecuteResult(scalar_val=test_facility),
            _FakeExecuteResult(scalar_val=op_hours),
            _FakeExecuteResult(scalars_list=[]),
            _FakeExecuteResult(scalars_list=[base_pricing_rule]),
            _FakeExecuteResult(scalars_list=[]),
        ])

        await get_resource_availability(fake_db, test_resource.id, target_date)

        # Statement #6 (index 5) is stmt_occupied
        stmt_occupied = fake_db.executed_statements[5]
        compiled_sql = str(stmt_occupied.compile(dialect=postgresql.dialect())).lower()
        assert "clock_timestamp()" in compiled_sql
        assert "now()" not in compiled_sql

        now = datetime(2026, 12, 15, 7, 30, 0, tzinfo=timezone.utc)
        future_exp = now + timedelta(minutes=10)
        past_exp = now - timedelta(minutes=5)

        where_expr = stmt_occupied.whereclause
        assert _eval_booking_filter_expr(where_expr, BookingStatus.PENDING_HOLD, future_exp, now) is True
        assert _eval_booking_filter_expr(where_expr, BookingStatus.PENDING_HOLD, past_exp, now) is False
        assert _eval_booking_filter_expr(where_expr, BookingStatus.PENDING_PAYMENT, future_exp, now) is True
        assert _eval_booking_filter_expr(where_expr, BookingStatus.PENDING_PAYMENT, past_exp, now) is False
        assert _eval_booking_filter_expr(where_expr, BookingStatus.CONFIRMED, None, now) is True
        assert _eval_booking_filter_expr(where_expr, BookingStatus.EXPIRED, future_exp, now) is False
        assert _eval_booking_filter_expr(where_expr, BookingStatus.CANCELLED, future_exp, now) is False
        assert _eval_booking_filter_expr(where_expr, BookingStatus.PAYMENT_FAILED, future_exp, now) is False

    def test_booking_expires_at_partial_index_includes_pending_payment(self):
        expires_idx = next(
            idx for idx in Booking.__table__.indexes if idx.name == "idx_bookings_expires_at"
        )
        where_sql = str(expires_idx.dialect_options["postgresql"]["where"]).lower()
        assert "pending_hold" in where_sql
        assert "pending_payment" in where_sql


