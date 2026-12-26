"""
Unit Tests for Booking State Machine Guard adhering to RESERVA v2.11 Section 8.
"""
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from typing import Optional
from zoneinfo import ZoneInfo
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError

from app.api.deps import get_current_user, get_db
from app.api.v1.bookings import router as bookings_router
from app.core.exceptions import (
    ConflictException,
    EntityNotFoundException,
    ForbiddenException,
    IdempotencyConflictException,
    InvalidStateTransitionException,
    ReservaException,
    ValidationException,
    reserva_exception_handler,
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
from app.services import availability_service
from app.services.booking_service import (
    ALLOWED_TRANSITIONS,
    ArchivedBookingReplay,
    cancel_booking,
    compute_canonical_request_hash,
    create_booking_hold,
    transition_booking,
    validate_and_price_booking_slot,
)


def create_test_booking(status: BookingStatus) -> Booking:
    return Booking(
        id=uuid.uuid4(),
        customer_id=uuid.uuid4(),
        resource_id=uuid.uuid4(),
        status=status,
        expires_at=datetime.now(timezone.utc),
    )


class TestBookingStateMachine:
    """Verifies all allowed, rejected, and terminal state transitions."""

    def test_pending_hold_valid_transitions(self):
        # 1. PENDING_HOLD -> PENDING_PAYMENT
        b1 = create_test_booking(BookingStatus.PENDING_HOLD)
        transition_booking(b1, BookingStatus.PENDING_PAYMENT)
        assert b1.status == BookingStatus.PENDING_PAYMENT

        # 2. PENDING_HOLD -> EXPIRED
        b2 = create_test_booking(BookingStatus.PENDING_HOLD)
        transition_booking(b2, BookingStatus.EXPIRED)
        assert b2.status == BookingStatus.EXPIRED

        # 3. PENDING_HOLD -> CANCELLED
        b3 = create_test_booking(BookingStatus.PENDING_HOLD)
        transition_booking(b3, BookingStatus.CANCELLED)
        assert b3.status == BookingStatus.CANCELLED
        assert b3.cancelled_at is not None

    def test_pending_hold_invalid_transition_to_confirmed_rejected(self):
        """Direct jump from PENDING_HOLD to CONFIRMED must be rejected."""
        b = create_test_booking(BookingStatus.PENDING_HOLD)
        with pytest.raises(InvalidStateTransitionException) as exc_info:
            transition_booking(b, BookingStatus.CONFIRMED)
        assert exc_info.value.status_code == 409

    def test_pending_payment_valid_transitions(self):
        # 1. PENDING_PAYMENT -> CONFIRMED
        b1 = create_test_booking(BookingStatus.PENDING_PAYMENT)
        transition_booking(b1, BookingStatus.CONFIRMED)
        assert b1.status == BookingStatus.CONFIRMED
        assert b1.confirmed_at is not None
        assert b1.expires_at is None

        # 2. PENDING_PAYMENT -> PAYMENT_FAILED
        b2 = create_test_booking(BookingStatus.PENDING_PAYMENT)
        transition_booking(b2, BookingStatus.PAYMENT_FAILED)
        assert b2.status == BookingStatus.PAYMENT_FAILED

        # 3. PENDING_PAYMENT -> CANCELLED
        b3 = create_test_booking(BookingStatus.PENDING_PAYMENT)
        transition_booking(b3, BookingStatus.CANCELLED)
        assert b3.status == BookingStatus.CANCELLED

        # 4. PENDING_PAYMENT -> EXPIRED
        b4 = create_test_booking(BookingStatus.PENDING_PAYMENT)
        transition_booking(b4, BookingStatus.EXPIRED)
        assert b4.status == BookingStatus.EXPIRED

    def test_confirmed_cancellation_allowed(self):
        b = create_test_booking(BookingStatus.CONFIRMED)
        transition_booking(b, BookingStatus.CANCELLED)
        assert b.status == BookingStatus.CANCELLED
        assert b.cancelled_at is not None

    def test_confirmed_invalid_transition_to_payment_failed_rejected(self):
        b = create_test_booking(BookingStatus.CONFIRMED)
        with pytest.raises(InvalidStateTransitionException):
            transition_booking(b, BookingStatus.PAYMENT_FAILED)

    @pytest.mark.parametrize("terminal_status", [
        BookingStatus.EXPIRED,
        BookingStatus.PAYMENT_FAILED,
        BookingStatus.CANCELLED,
    ])
    def test_terminal_states_prohibit_all_outgoing_transitions(self, terminal_status):
        for target_status in BookingStatus:
            b = create_test_booking(terminal_status)
            with pytest.raises(InvalidStateTransitionException):
                transition_booking(b, target_status)


class _ScalarResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value

    def scalar_one(self):
        return self._value


class _FakeCancelSession:
    """Non-DB AsyncSession double returning deterministic PostgreSQL clock_timestamp() and tracking lock order."""

    def __init__(
        self,
        booking: Booking,
        resource: Resource,
        facility: Facility,
        db_clock: datetime,
        payment: Optional[Payment] = None,
    ):
        self._booking = booking
        self._payment = payment
        self._entities = {
            (Resource, resource.id): resource,
            (Facility, facility.id): facility,
        }
        self._db_clock = db_clock
        self.executed_statements = []
        self.executed_sql = []
        self.committed = False
        self.rolled_back = False
        self._in_tx = True

    def in_transaction(self) -> bool:
        return self._in_tx

    async def execute(self, stmt):
        self.executed_statements.append(stmt)
        compiled_sql = str(stmt.compile(dialect=postgresql.dialect())).lower()
        self.executed_sql.append(compiled_sql)
        if "clock_timestamp()" in compiled_sql:
            return _ScalarResult(self._db_clock)
        if "from payments" in compiled_sql:
            assert "for update" in compiled_sql
            assert any("from bookings" in s and "for update" in s for s in self.executed_sql[:-1])
            return _ScalarResult(self._payment)
        if "from bookings" in compiled_sql:
            assert "for update" in compiled_sql
            return _ScalarResult(self._booking)
        raise AssertionError(f"Unexpected SQL statement in cancel_booking: {compiled_sql}")

    async def get(self, model, entity_id):
        return self._entities.get((model, entity_id))

    async def commit(self):
        self.committed = True
        self._in_tx = False

    async def rollback(self):
        self.rolled_back = True
        self._in_tx = False


def _build_cancel_context(
    status: BookingStatus,
    start_time: datetime,
    end_time: datetime,
    db_clock: datetime,
    expires_at: Optional[datetime] = None,
    payment: Optional[Payment] = None,
):
    owner_id = uuid.uuid4()
    customer_id = uuid.uuid4()
    facility = Facility(
        id=uuid.uuid4(),
        owner_id=owner_id,
        name="Cancel Guard Arena",
        slug="cancel-guard-arena",
        sport_categories=["tennis"],
        timezone="UTC",
        is_active=True,
    )
    resource = Resource(
        id=uuid.uuid4(),
        facility_id=facility.id,
        name="Court 1",
        sport_type="tennis",
        slot_duration_minutes=60,
        is_active=True,
    )
    booking = Booking(
        id=uuid.uuid4(),
        customer_id=customer_id,
        resource_id=resource.id,
        time_range=Range(start_time, end_time, bounds="[)"),
        status=status,
        total_price=Decimal("40.00"),
        idempotency_key=f"cancel-key-{uuid.uuid4().hex[:8]}",
        request_hash="a" * 64,
        expires_at=expires_at,
    )
    if payment is not None:
        payment.booking_id = booking.id
    session = _FakeCancelSession(booking, resource, facility, db_clock, payment=payment)
    return session, booking, customer_id


class TestConfirmedPastCancellationGuard:
    """Unit tests verifying Defect 3.1 guard against database clock_timestamp()."""

    @pytest.mark.anyio
    async def test_future_confirmed_booking_can_be_cancelled(self):
        db_clock = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        session, booking, customer_id = _build_cancel_context(
            BookingStatus.CONFIRMED,
            start_time=db_clock + timedelta(hours=1),
            end_time=db_clock + timedelta(hours=2),
            db_clock=db_clock,
        )

        cancelled = await cancel_booking(
            session, booking.id, customer_id, UserRole.CUSTOMER, cancellation_reason="Schedule conflict"
        )
        assert cancelled.status == BookingStatus.CANCELLED
        assert cancelled.cancelled_at is not None
        assert cancelled.cancellation_reason == "Schedule conflict"
        assert session.committed is True
        assert len(session.executed_statements) == 3

    @pytest.mark.anyio
    async def test_past_confirmed_booking_cannot_be_cancelled(self):
        db_clock = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        session, booking, customer_id = _build_cancel_context(
            BookingStatus.CONFIRMED,
            start_time=db_clock - timedelta(hours=2),
            end_time=db_clock - timedelta(hours=1),
            db_clock=db_clock,
        )

        with pytest.raises(ConflictException) as exc_info:
            await cancel_booking(session, booking.id, customer_id, UserRole.CUSTOMER)
        assert exc_info.value.status_code == 409
        assert booking.status == BookingStatus.CONFIRMED
        assert booking.cancelled_at is None
        assert session.committed is False
        assert len(session.executed_statements) == 2

    @pytest.mark.anyio
    async def test_confirmed_booking_at_exact_db_clock_cannot_be_cancelled(self):
        db_clock = datetime(2026, 12, 15, 10, 0, 0, 123456, tzinfo=timezone.utc)
        session, booking, customer_id = _build_cancel_context(
            BookingStatus.CONFIRMED,
            start_time=db_clock,
            end_time=db_clock + timedelta(hours=1),
            db_clock=db_clock,
        )

        with pytest.raises(ConflictException) as exc_info:
            await cancel_booking(session, booking.id, customer_id, UserRole.CUSTOMER)
        assert exc_info.value.status_code == 409
        assert booking.status == BookingStatus.CONFIRMED
        assert booking.cancelled_at is None
        assert session.committed is False
        assert len(session.executed_statements) == 2

    @pytest.mark.anyio
    @pytest.mark.parametrize("other_status", [BookingStatus.PENDING_HOLD, BookingStatus.PENDING_PAYMENT])
    async def test_other_booking_statuses_with_past_start_unchanged(self, other_status):
        db_clock = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        session, booking, customer_id = _build_cancel_context(
            other_status,
            start_time=db_clock - timedelta(hours=2),
            end_time=db_clock - timedelta(hours=1),
            db_clock=db_clock,
        )

        cancelled = await cancel_booking(session, booking.id, customer_id, UserRole.CUSTOMER)
        assert cancelled.status == BookingStatus.CANCELLED
        assert session.committed is True
        assert len(session.executed_statements) == 1


class TestExpiredHoldCancellationGuard:
    """Unit tests verifying Defect 3.2 marks expired holds EXPIRED rather than CANCELLED."""

    @pytest.mark.anyio
    @pytest.mark.parametrize("hold_status", [BookingStatus.PENDING_HOLD, BookingStatus.PENDING_PAYMENT])
    async def test_expired_hold_transitions_to_expired_never_cancelled(self, hold_status):
        db_clock = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        session, booking, customer_id = _build_cancel_context(
            hold_status,
            start_time=db_clock + timedelta(hours=2),
            end_time=db_clock + timedelta(hours=3),
            db_clock=db_clock,
            expires_at=db_clock - timedelta(minutes=5),
        )

        with pytest.raises(ConflictException) as exc_info:
            await cancel_booking(
                session, booking.id, customer_id, UserRole.CUSTOMER, cancellation_reason="Too slow"
            )
        assert exc_info.value.status_code == 409
        assert booking.status == BookingStatus.EXPIRED
        assert booking.cancelled_at is None
        assert booking.cancellation_reason is None
        assert booking.updated_at == db_clock
        assert session.committed is True
        assert len(session.executed_statements) == 2

    @pytest.mark.anyio
    @pytest.mark.parametrize("hold_status", [BookingStatus.PENDING_HOLD, BookingStatus.PENDING_PAYMENT])
    async def test_hold_at_exact_expiry_db_clock_becomes_expired(self, hold_status):
        db_clock = datetime(2026, 12, 15, 10, 0, 0, 654321, tzinfo=timezone.utc)
        session, booking, customer_id = _build_cancel_context(
            hold_status,
            start_time=db_clock + timedelta(hours=2),
            end_time=db_clock + timedelta(hours=3),
            db_clock=db_clock,
            expires_at=db_clock,
        )

        with pytest.raises(ConflictException) as exc_info:
            await cancel_booking(session, booking.id, customer_id, UserRole.CUSTOMER)
        assert exc_info.value.status_code == 409
        assert booking.status == BookingStatus.EXPIRED
        assert booking.cancelled_at is None
        assert session.committed is True
        assert len(session.executed_statements) == 2

    @pytest.mark.anyio
    @pytest.mark.parametrize("hold_status", [BookingStatus.PENDING_HOLD, BookingStatus.PENDING_PAYMENT])
    async def test_active_unexpired_hold_retains_cancelled_behavior(self, hold_status):
        db_clock = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        session, booking, customer_id = _build_cancel_context(
            hold_status,
            start_time=db_clock + timedelta(hours=2),
            end_time=db_clock + timedelta(hours=3),
            db_clock=db_clock,
            expires_at=db_clock + timedelta(minutes=10),
        )

        cancelled = await cancel_booking(
            session, booking.id, customer_id, UserRole.CUSTOMER, cancellation_reason="Changed mind"
        )
        assert cancelled.status == BookingStatus.CANCELLED
        assert cancelled.cancelled_at is not None
        assert cancelled.cancellation_reason == "Changed mind"
        assert session.committed is True
        assert len(session.executed_statements) == 2


class TestConfirmedBookingPaymentRefundRequired:
    """Unit tests verifying Defect 3.3 atomicity, lock order, and payment transition rules."""

    @pytest.mark.anyio
    async def test_future_confirmed_with_succeeded_payment_transitions_to_refund_required(self):
        db_clock = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        payment = Payment(
            id=uuid.uuid4(),
            booking_id=uuid.uuid4(),
            amount=Decimal("40.00"),
            currency="USD",
            status=PaymentStatus.SUCCEEDED,
            idempotency_key=f"pay-{uuid.uuid4().hex[:8]}",
        )
        session, booking, customer_id = _build_cancel_context(
            BookingStatus.CONFIRMED,
            start_time=db_clock + timedelta(hours=2),
            end_time=db_clock + timedelta(hours=3),
            db_clock=db_clock,
            payment=payment,
        )

        cancelled = await cancel_booking(
            session, booking.id, customer_id, UserRole.CUSTOMER, cancellation_reason="Rainout"
        )
        assert cancelled.status == BookingStatus.CANCELLED
        assert payment.status == PaymentStatus.REFUND_REQUIRED
        assert payment.updated_at == db_clock
        assert session.committed is True
        assert session.rolled_back is False
        assert len(session.executed_statements) == 3
        assert "from bookings" in session.executed_sql[0]
        assert "clock_timestamp()" in session.executed_sql[1]
        assert "from payments" in session.executed_sql[2]

    @pytest.mark.anyio
    async def test_failure_during_payment_transition_rolls_back_transaction(self, monkeypatch):
        from app.services import payment_service

        def boom(pay, to_status):
            raise RuntimeError("Simulated payment transition failure")

        monkeypatch.setattr(payment_service, "transition_payment", boom)

        db_clock = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        payment = Payment(
            id=uuid.uuid4(),
            booking_id=uuid.uuid4(),
            amount=Decimal("40.00"),
            currency="USD",
            status=PaymentStatus.SUCCEEDED,
            idempotency_key=f"pay-{uuid.uuid4().hex[:8]}",
        )
        session, booking, customer_id = _build_cancel_context(
            BookingStatus.CONFIRMED,
            start_time=db_clock + timedelta(hours=2),
            end_time=db_clock + timedelta(hours=3),
            db_clock=db_clock,
            payment=payment,
        )

        with pytest.raises(RuntimeError, match="Simulated payment transition failure"):
            await cancel_booking(session, booking.id, customer_id, UserRole.CUSTOMER)

        assert session.committed is False
        assert session.rolled_back is True
        assert payment.status == PaymentStatus.SUCCEEDED

    @pytest.mark.anyio
    async def test_confirmed_without_payment_cancels_cleanly(self):
        db_clock = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        session, booking, customer_id = _build_cancel_context(
            BookingStatus.CONFIRMED,
            start_time=db_clock + timedelta(hours=2),
            end_time=db_clock + timedelta(hours=3),
            db_clock=db_clock,
            payment=None,
        )

        cancelled = await cancel_booking(session, booking.id, customer_id, UserRole.CUSTOMER)
        assert cancelled.status == BookingStatus.CANCELLED
        assert session.committed is True
        assert session.rolled_back is False

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        "non_succeeded_status",
        [
            PaymentStatus.PENDING,
            PaymentStatus.FAILED,
            PaymentStatus.DISPUTED,
            PaymentStatus.REFUND_REQUIRED,
            PaymentStatus.REFUNDED,
        ],
    )
    async def test_confirmed_with_non_succeeded_payment_skips_payment_transition(self, non_succeeded_status):
        db_clock = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        payment = Payment(
            id=uuid.uuid4(),
            booking_id=uuid.uuid4(),
            amount=Decimal("40.00"),
            currency="USD",
            status=non_succeeded_status,
            idempotency_key=f"pay-{uuid.uuid4().hex[:8]}",
        )
        session, booking, customer_id = _build_cancel_context(
            BookingStatus.CONFIRMED,
            start_time=db_clock + timedelta(hours=2),
            end_time=db_clock + timedelta(hours=3),
            db_clock=db_clock,
            payment=payment,
        )

        cancelled = await cancel_booking(session, booking.id, customer_id, UserRole.CUSTOMER)
        assert cancelled.status == BookingStatus.CANCELLED
        assert payment.status == non_succeeded_status
        assert session.committed is True
        assert session.rolled_back is False


class _NestedTxContext:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class _ListScalarResult:
    def __init__(self, items):
        self._items = items

    def scalars(self):
        return self

    def all(self):
        return self._items

    def first(self):
        return self._items[0] if self._items else None


class _FakeCreateBookingSession:
    """Non-DB AsyncSession double for create_booking_hold verifying temporal, blackout, and overnight checks."""

    def __init__(
        self,
        customer: User,
        facility: Facility,
        resource: Resource,
        operating_hours: list[OperatingHours],
        pricing_rule: PricingRule,
        db_clock: datetime,
        blackout_dates: Optional[list[BlackoutDate]] = None,
        pricing_rules: Optional[list[PricingRule]] = None,
    ):
        self._entities = {
            (Resource, resource.id): resource,
            (Facility, facility.id): facility,
        }
        self._customer = customer
        self._operating_hours = operating_hours
        self._pricing_rule = pricing_rule
        self._pricing_rules = pricing_rules if pricing_rules is not None else [pricing_rule]
        self._db_clock = db_clock
        self._blackout_dates = blackout_dates or []
        self.executed_sql = []
        self.get_calls = []
        self.blackout_queried_dates = []
        self.added = []
        self.nested_entered = False
        self.committed = False

    async def get(self, model, entity_id):
        self.get_calls.append((model, entity_id))
        return self._entities.get((model, entity_id))

    async def execute(self, stmt):
        compiled = stmt.compile(dialect=postgresql.dialect())
        sql = str(compiled).lower()
        self.executed_sql.append(sql)
        if "from users" in sql:
            return _ScalarResult(self._customer)
        if "from idempotency_registry" in sql:
            return _ScalarResult(None)
        if sql.startswith("update bookings"):
            return _ScalarResult(None)
        if "clock_timestamp()" in sql:
            return _ScalarResult(self._db_clock)
        if "from blackout_dates" in sql:
            queried_dates = set()
            for v in compiled.params.values():
                items = v if isinstance(v, (list, tuple, set)) else [v]
                for item in items:
                    if isinstance(item, date) and not isinstance(item, datetime):
                        queried_dates.add(item)
            self.blackout_queried_dates.append(queried_dates)
            matches = sorted(
                (b for b in self._blackout_dates if b.date in queried_dates),
                key=lambda b: b.date,
            )
            return _ListScalarResult(matches)
        if "from operating_hours" in sql:
            return _ListScalarResult(self._operating_hours)
        if "from pricing_rules" in sql:
            return _ListScalarResult(self._pricing_rules)
        raise AssertionError(f"Unexpected SQL in create_booking_hold: {sql}")

    def begin_nested(self):
        self.nested_entered = True
        return _NestedTxContext()

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        return None

    async def commit(self):
        self.committed = True


def _build_create_booking_context(
    db_clock: datetime,
    tz_name: str = "UTC",
    operating_hours: Optional[list[OperatingHours]] = None,
    blackout_dates: Optional[list[BlackoutDate]] = None,
    pricing_rules: Optional[list[PricingRule]] = None,
):
    owner_id = uuid.uuid4()
    customer_id = uuid.uuid4()
    customer = User(
        id=customer_id,
        email="book-cust@example.com",
        hashed_password="hashed",
        full_name="Booking Customer",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    facility = Facility(
        id=uuid.uuid4(),
        owner_id=owner_id,
        name="Future Court Arena",
        slug="future-court-arena",
        sport_categories=["tennis"],
        timezone=tz_name,
        hold_duration_minutes=15,
        is_active=True,
    )
    resource = Resource(
        id=uuid.uuid4(),
        facility_id=facility.id,
        name="Court 1",
        sport_type="tennis",
        slot_duration_minutes=60,
        is_active=True,
    )
    if operating_hours is None:
        operating_hours = [
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=facility.id,
                day_of_week=db_clock.astimezone(ZoneInfo(tz_name)).weekday(),
                is_closed=False,
                is_24_hours=True,
                open_time=None,
                close_time=None,
            )
        ]
    else:
        for row in operating_hours:
            row.facility_id = facility.id

    if blackout_dates:
        for row in blackout_dates:
            row.facility_id = facility.id

    pricing_rule = PricingRule(
        id=uuid.uuid4(),
        resource_id=resource.id,
        name="Base $40",
        price_per_hour=Decimal("40.00"),
        priority=0,
        updated_at=db_clock - timedelta(days=10),
    )
    if pricing_rules is not None:
        for row in pricing_rules:
            row.resource_id = resource.id
    session = _FakeCreateBookingSession(
        customer,
        facility,
        resource,
        operating_hours,
        pricing_rule,
        db_clock,
        blackout_dates=blackout_dates,
        pricing_rules=pricing_rules,
    )
    return session, customer, facility, resource, pricing_rule


class TestBookingPastTimestampValidation:
    """Unit tests verifying Defect 2.1 past-start rejection against clock_timestamp()."""

    @pytest.mark.anyio
    async def test_past_start_timestamp_rejected_without_persisting_hold(self):
        db_clock = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        session, customer, _, resource, _ = _build_create_booking_context(db_clock)
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=db_clock - timedelta(hours=1),
            end_time=db_clock,
            idempotency_key=f"past-{uuid.uuid4().hex[:8]}",
        )

        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session, customer.id, req)

        assert exc_info.value.status_code == 422
        assert any("clock_timestamp()" in sql for sql in session.executed_sql)
        assert session.nested_entered is False
        assert session.added == []
        assert session.committed is False

    @pytest.mark.anyio
    async def test_exact_db_clock_start_timestamp_rejected_without_persisting_hold(self):
        db_clock = datetime(2026, 12, 15, 10, 0, 0, 123456, tzinfo=timezone.utc)
        session, customer, _, resource, _ = _build_create_booking_context(db_clock)
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=db_clock,
            end_time=db_clock + timedelta(hours=1),
            idempotency_key=f"exact-{uuid.uuid4().hex[:8]}",
        )

        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session, customer.id, req)

        assert exc_info.value.status_code == 422
        assert any("clock_timestamp()" in sql for sql in session.executed_sql)
        assert session.nested_entered is False
        assert session.added == []
        assert session.committed is False

    @pytest.mark.anyio
    async def test_future_start_timestamp_with_non_utc_offset_accepted(self):
        db_clock = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        session, customer, _, resource, _ = _build_create_booking_context(db_clock)
        # Same physical future window expressed in Asia/Kolkata (+05:30)
        ist = ZoneInfo("Asia/Kolkata")
        future_start_ist = (db_clock + timedelta(hours=2)).astimezone(ist)
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=future_start_ist,
            end_time=future_start_ist + timedelta(hours=1),
            idempotency_key=f"future-{uuid.uuid4().hex[:8]}",
        )

        booking = await create_booking_hold(session, customer.id, req)
        assert booking.status == BookingStatus.PENDING_HOLD
        assert any("clock_timestamp()" in sql for sql in session.executed_sql)
        assert session.nested_entered is True
        assert any(isinstance(obj, Booking) for obj in session.added)
        assert session.committed is True


class TestOvernightOperatingHoursValidation:
    """Unit tests verifying Defect 2.2 post-midnight validation against previous day's overnight schedule."""

    @staticmethod
    def _monday_overnight_tuesday_daytime_hours():
        monday = OperatingHours(
            id=uuid.uuid4(),
            facility_id=uuid.uuid4(),
            day_of_week=0,
            is_closed=False,
            is_24_hours=False,
            open_time=time(18, 0, 0),
            close_time=time(2, 0, 0),
        )
        tuesday = OperatingHours(
            id=uuid.uuid4(),
            facility_id=uuid.uuid4(),
            day_of_week=1,
            is_closed=False,
            is_24_hours=False,
            open_time=time(18, 0, 0),
            close_time=time(23, 0, 0),
        )
        return [monday, tuesday]

    @pytest.mark.anyio
    async def test_tuesday_0100_booking_accepted_under_monday_overnight_schedule(self):
        # 2026-12-14 is Monday; 2026-12-15 is Tuesday
        db_clock = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)
        hours = self._monday_overnight_tuesday_daytime_hours()
        session, customer, facility, resource, pricing_rule = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )

        # Confirm parity with availability_service for Monday
        avail_slots = availability_service.generate_available_slots(
            facility=facility,
            resource=resource,
            target_date=datetime(2026, 12, 14, tzinfo=timezone.utc).date(),
            op_hours=hours[0],
            blackout_dates=[],
            pricing_rules=[pricing_rule],
        )
        tue_0100_slot = next(s for s in avail_slots if s.start == "2026-12-15T01:00:00Z")

        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=datetime.fromisoformat(tue_0100_slot.start.replace("Z", "+00:00")),
            end_time=datetime.fromisoformat(tue_0100_slot.end.replace("Z", "+00:00")),
            idempotency_key=f"overnight-ok-{uuid.uuid4().hex[:8]}",
        )
        booking = await create_booking_hold(session, customer.id, req)
        assert booking.status == BookingStatus.PENDING_HOLD
        assert session.committed is True

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        "start_hour,start_minute",
        [(3, 0), (1, 30), (14, 0)],
    )
    async def test_slots_outside_monday_overnight_and_tuesday_day_rejected(self, start_hour, start_minute):
        db_clock = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)
        hours = self._monday_overnight_tuesday_daytime_hours()
        session, customer, _, resource, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )
        start_dt = datetime(2026, 12, 15, start_hour, start_minute, 0, tzinfo=timezone.utc)
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=start_dt,
            end_time=start_dt + timedelta(hours=1),
            idempotency_key=f"overnight-bad-{uuid.uuid4().hex[:8]}",
        )

        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session, customer.id, req)
        assert exc_info.value.status_code == 422
        assert session.nested_entered is False
        assert session.committed is False

    @pytest.mark.anyio
    async def test_tuesday_daytime_booking_validates_against_tuesday_schedule(self):
        db_clock = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)
        hours = self._monday_overnight_tuesday_daytime_hours()
        session, customer, _, resource, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=datetime(2026, 12, 15, 19, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2026, 12, 15, 20, 0, 0, tzinfo=timezone.utc),
            idempotency_key=f"tue-day-{uuid.uuid4().hex[:8]}",
        )
        booking = await create_booking_hold(session, customer.id, req)
        assert booking.status == BookingStatus.PENDING_HOLD
        assert session.committed is True

    @pytest.mark.anyio
    async def test_post_midnight_rejected_when_monday_was_daytime_and_tuesday_closed(self):
        db_clock = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)
        monday_daytime = OperatingHours(
            id=uuid.uuid4(),
            facility_id=uuid.uuid4(),
            day_of_week=0,
            is_closed=False,
            is_24_hours=False,
            open_time=time(9, 0, 0),
            close_time=time(17, 0, 0),
        )
        tuesday_closed = OperatingHours(
            id=uuid.uuid4(),
            facility_id=uuid.uuid4(),
            day_of_week=1,
            is_closed=True,
            is_24_hours=False,
            open_time=None,
            close_time=None,
        )
        session, customer, _, resource, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=[monday_daytime, tuesday_closed]
        )
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=datetime(2026, 12, 15, 1, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2026, 12, 15, 2, 0, 0, tzinfo=timezone.utc),
            idempotency_key=f"not-overnight-{uuid.uuid4().hex[:8]}",
        )
        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session, customer.id, req)
        assert exc_info.value.status_code == 422
        assert session.committed is False

    @pytest.mark.anyio
    async def test_overnight_validation_respects_facility_iana_timezone(self):
        ny = ZoneInfo("America/New_York")
        db_clock = datetime(2026, 12, 14, 12, 0, 0, tzinfo=ny).astimezone(timezone.utc)
        hours = self._monday_overnight_tuesday_daytime_hours()

        # Tuesday 01:00 EST (-05:00) -> accepted under Monday 18:00-02:00 EST
        session_ok, customer_ok, _, resource_ok, _ = _build_create_booking_context(
            db_clock, tz_name="America/New_York", operating_hours=hours
        )
        tue_0100_ny = datetime(2026, 12, 15, 1, 0, 0, tzinfo=ny)
        req_ok = BookingCreateRequest(
            resource_id=resource_ok.id,
            start_time=tue_0100_ny,
            end_time=tue_0100_ny + timedelta(hours=1),
            idempotency_key=f"ny-ok-{uuid.uuid4().hex[:8]}",
        )
        booking = await create_booking_hold(session_ok, customer_ok.id, req_ok)
        assert booking.status == BookingStatus.PENDING_HOLD
        assert session_ok.committed is True

        # Tuesday 03:00 EST (-05:00) -> rejected outside Monday 18:00-02:00 EST
        session_bad, customer_bad, _, resource_bad, _ = _build_create_booking_context(
            db_clock, tz_name="America/New_York", operating_hours=hours
        )
        tue_0300_ny = datetime(2026, 12, 15, 3, 0, 0, tzinfo=ny)
        req_bad = BookingCreateRequest(
            resource_id=resource_bad.id,
            start_time=tue_0300_ny,
            end_time=tue_0300_ny + timedelta(hours=1),
            idempotency_key=f"ny-bad-{uuid.uuid4().hex[:8]}",
        )
        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session_bad, customer_bad.id, req_bad)
        assert exc_info.value.status_code == 422
        assert session_bad.committed is False


class TestBlackoutCrossMidnightValidation:
    """M7.5 Defect 2.3: bookings overlapping blackout dates across midnight or multi-day spans must be rejected."""

    @pytest.mark.anyio
    async def test_booking_on_normal_non_blackout_date_accepted(self):
        # 2099-12-15 (Tuesday) is normal; 2099-12-16 (Wednesday) is blacked out.
        db_clock = datetime(2099, 12, 15, 12, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=False, is_24_hours=True),
        ]
        blackouts = [BlackoutDate(id=uuid.uuid4(), facility_id=uuid.uuid4(), date=date(2099, 12, 16), reason="Holiday")]
        session, customer, _, resource, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours, blackout_dates=blackouts
        )
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=datetime(2099, 12, 15, 19, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2099, 12, 15, 20, 0, 0, tzinfo=timezone.utc),
            idempotency_key="key-blackout-normal",
        )
        booking = await create_booking_hold(session, customer.id, req)
        assert booking.status == BookingStatus.PENDING_HOLD
        assert session.committed is True
        assert session.blackout_queried_dates == [{date(2099, 12, 15)}]

    @pytest.mark.anyio
    async def test_booking_ending_exact_midnight_before_blackout_accepted(self):
        db_clock = datetime(2099, 12, 15, 12, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=uuid.uuid4(),
                day_of_week=1,  # Tuesday
                is_closed=False,
                is_24_hours=False,
                open_time=time(18, 0),
                close_time=time(2, 0),
            ),
        ]
        blackouts = [BlackoutDate(id=uuid.uuid4(), facility_id=uuid.uuid4(), date=date(2099, 12, 16), reason="Holiday")]
        session, customer, _, resource, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours, blackout_dates=blackouts
        )
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=datetime(2099, 12, 15, 23, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2099, 12, 16, 0, 0, 0, tzinfo=timezone.utc),
            idempotency_key="key-blackout-exact-midnight",
        )
        booking = await create_booking_hold(session, customer.id, req)
        assert booking.status == BookingStatus.PENDING_HOLD
        assert session.committed is True
        assert session.blackout_queried_dates == [{date(2099, 12, 15)}]

    @pytest.mark.anyio
    async def test_booking_starting_before_midnight_extending_into_blackout_rejected(self):
        db_clock = datetime(2099, 12, 15, 12, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=uuid.uuid4(),
                day_of_week=1,
                is_closed=False,
                is_24_hours=False,
                open_time=time(18, 0),
                close_time=time(2, 0),
            ),
        ]
        blackouts = [BlackoutDate(id=uuid.uuid4(), facility_id=uuid.uuid4(), date=date(2099, 12, 16), reason="Maintenance")]
        session, customer, _, resource, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours, blackout_dates=blackouts
        )
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=datetime(2099, 12, 15, 23, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2099, 12, 16, 1, 0, 0, tzinfo=timezone.utc),
            idempotency_key="key-blackout-cross-midnight",
        )
        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session, customer.id, req)
        assert exc_info.value.status_code == 422
        assert "2099-12-16" in exc_info.value.message
        assert session.added == []
        assert session.committed is False
        assert session.blackout_queried_dates == [{date(2099, 12, 15), date(2099, 12, 16)}]

    @pytest.mark.anyio
    async def test_booking_extending_one_second_into_blackout_rejected(self):
        db_clock = datetime(2099, 12, 15, 12, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=False, is_24_hours=True),
        ]
        blackouts = [BlackoutDate(id=uuid.uuid4(), facility_id=uuid.uuid4(), date=date(2099, 12, 16), reason="Holiday")]
        session, customer, _, resource, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours, blackout_dates=blackouts
        )
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=datetime(2099, 12, 15, 23, 0, 1, tzinfo=timezone.utc),
            end_time=datetime(2099, 12, 16, 0, 0, 1, tzinfo=timezone.utc),
            idempotency_key="key-blackout-plus-1s",
        )
        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session, customer.id, req)
        assert exc_info.value.status_code == 422
        assert "2099-12-16" in exc_info.value.message
        assert session.added == []
        assert session.committed is False
        assert session.blackout_queried_dates == [{date(2099, 12, 15), date(2099, 12, 16)}]

    @pytest.mark.anyio
    async def test_multiday_booking_spanning_middle_blackout_date_rejected(self):
        db_clock = datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=False, is_24_hours=True),
        ]
        blackouts = [BlackoutDate(id=uuid.uuid4(), facility_id=uuid.uuid4(), date=date(2099, 12, 16), reason="Mid-Span Closure")]
        session, customer, _, resource, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours, blackout_dates=blackouts
        )
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=datetime(2099, 12, 15, 12, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2099, 12, 17, 12, 0, 0, tzinfo=timezone.utc),
            idempotency_key="key-blackout-multiday",
        )
        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session, customer.id, req)
        assert exc_info.value.status_code == 422
        assert "2099-12-16" in exc_info.value.message
        assert session.added == []
        assert session.committed is False
        assert session.blackout_queried_dates == [{date(2099, 12, 15), date(2099, 12, 16), date(2099, 12, 17)}]

    @pytest.mark.anyio
    async def test_blackout_cross_midnight_iana_timezone_america_new_york(self):
        """In America/New_York (UTC-5 in Dec), 04:00Z-05:00Z on Dec 16 is Dec 15 23:00-Dec 16 00:00 local."""
        db_clock = datetime(2099, 12, 15, 17, 0, 0, tzinfo=timezone.utc)  # Dec 15 12:00 NY
        hours = [
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=uuid.uuid4(),
                day_of_week=1,  # Tuesday Dec 15 in NY
                is_closed=False,
                is_24_hours=False,
                open_time=time(18, 0),
                close_time=time(2, 0),
            ),
        ]
        blackouts = [BlackoutDate(id=uuid.uuid4(), facility_id=uuid.uuid4(), date=date(2099, 12, 16), reason="NY Blackout")]

        # 1. Exact NY midnight (2099-12-16 04:00Z -> 05:00Z): both UTC timestamps are Dec 16 UTC,
        #    but local interval is [Dec 15 23:00, Dec 16 00:00), so Dec 16 blackout must NOT reject it.
        session_ok, customer_ok, _, resource_ok, _ = _build_create_booking_context(
            db_clock, tz_name="America/New_York", operating_hours=hours, blackout_dates=blackouts
        )
        req_ok = BookingCreateRequest(
            resource_id=resource_ok.id,
            start_time=datetime(2099, 12, 16, 4, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2099, 12, 16, 5, 0, 0, tzinfo=timezone.utc),
            idempotency_key="key-ny-exact-midnight",
        )
        booking_ok = await create_booking_hold(session_ok, customer_ok.id, req_ok)
        assert booking_ok.status == BookingStatus.PENDING_HOLD
        assert session_ok.committed is True
        assert session_ok.blackout_queried_dates == [{date(2099, 12, 15)}]

        # 2. 1 second past NY midnight (2099-12-16 04:00:01Z -> 05:00:01Z):
        #    local interval is [Dec 15 23:00:01, Dec 16 00:00:01), so Dec 16 blackout rejects it.
        session_bad, customer_bad, _, resource_bad, _ = _build_create_booking_context(
            db_clock, tz_name="America/New_York", operating_hours=hours, blackout_dates=blackouts
        )
        req_bad = BookingCreateRequest(
            resource_id=resource_bad.id,
            start_time=datetime(2099, 12, 16, 4, 0, 1, tzinfo=timezone.utc),
            end_time=datetime(2099, 12, 16, 5, 0, 1, tzinfo=timezone.utc),
            idempotency_key="key-ny-plus-1s",
        )
        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session_bad, customer_bad.id, req_bad)
        assert exc_info.value.status_code == 422
        assert "2099-12-16" in exc_info.value.message
        assert session_bad.added == []
        assert session_bad.committed is False
        assert session_bad.blackout_queried_dates == [{date(2099, 12, 15), date(2099, 12, 16)}]


class TestDurationPrecisionValidation:
    """M7.5 Defect 2.4: duration checks must preserve seconds and microseconds without silent truncation."""

    @pytest.mark.anyio
    async def test_whole_minute_single_and_multi_slot_bookings_accepted(self):
        db_clock = datetime(2099, 12, 15, 8, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=False, is_24_hours=True),
        ]
        # Minimum single slot (60m -> $40.00)
        session_min, customer_min, _, resource_min, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )
        req_min = BookingCreateRequest(
            resource_id=resource_min.id,
            start_time=datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2099, 12, 15, 11, 0, 0, tzinfo=timezone.utc),
            idempotency_key="key-dur-60m",
        )
        b_min = await create_booking_hold(session_min, customer_min.id, req_min)
        assert b_min.total_price == Decimal("40.00")
        assert session_min.committed is True

        # Multi-slot whole minutes (120m -> $80.00)
        session_multi, customer_multi, _, resource_multi, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )
        req_multi = BookingCreateRequest(
            resource_id=resource_multi.id,
            start_time=datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2099, 12, 15, 12, 0, 0, tzinfo=timezone.utc),
            idempotency_key="key-dur-120m",
        )
        b_multi = await create_booking_hold(session_multi, customer_multi.id, req_multi)
        assert b_multi.total_price == Decimal("80.00")
        assert session_multi.committed is True

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        "extra_delta",
        [
            timedelta(seconds=1),
            timedelta(seconds=45),
            timedelta(microseconds=1),
            timedelta(microseconds=500000),
        ],
    )
    async def test_seconds_and_microseconds_overflow_rejected(self, extra_delta: timedelta):
        db_clock = datetime(2099, 12, 15, 8, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=False, is_24_hours=True),
        ]
        session, customer, _, resource, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )
        start = datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        end = start + timedelta(minutes=60) + extra_delta
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=start,
            end_time=end,
            idempotency_key=f"key-dur-overflow-{extra_delta}",
        )
        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session, customer.id, req)
        assert exc_info.value.status_code == 422
        assert session.added == []
        assert session.committed is False

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        "delta",
        [
            timedelta(seconds=30),
            timedelta(microseconds=500000),
            timedelta(minutes=59, seconds=59),
            timedelta(minutes=59, seconds=59, microseconds=999999),
        ],
    )
    async def test_below_minimum_slot_duration_boundaries_rejected(self, delta: timedelta):
        db_clock = datetime(2099, 12, 15, 8, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=False, is_24_hours=True),
        ]
        session, customer, _, resource, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )
        start = datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=start,
            end_time=start + delta,
            idempotency_key=f"key-dur-under-min-{delta}",
        )
        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session, customer.id, req)
        assert exc_info.value.status_code == 422
        assert session.added == []
        assert session.committed is False

    @pytest.mark.anyio
    async def test_maximum_operating_window_duration_and_subsecond_overrun(self):
        db_clock = datetime(2099, 12, 14, 12, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=False, is_24_hours=True),
        ]
        day_start = datetime(2099, 12, 15, 0, 0, 0, tzinfo=timezone.utc)

        # Full 24h operating window (24 * 60m = 1440m -> $960.00) accepted
        session_ok, customer_ok, _, resource_ok, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )
        req_ok = BookingCreateRequest(
            resource_id=resource_ok.id,
            start_time=day_start,
            end_time=day_start + timedelta(hours=24),
            idempotency_key="key-dur-max-24h",
        )
        booking = await create_booking_hold(session_ok, customer_ok.id, req_ok)
        assert booking.total_price == Decimal("960.00")
        assert session_ok.committed is True

        # Exceeding 24h by 1 second or 1 microsecond must be rejected
        for extra in (timedelta(seconds=1), timedelta(microseconds=1)):
            session_bad, customer_bad, _, resource_bad, _ = _build_create_booking_context(
                db_clock, tz_name="UTC", operating_hours=hours
            )
            req_bad = BookingCreateRequest(
                resource_id=resource_bad.id,
                start_time=day_start,
                end_time=day_start + timedelta(hours=24) + extra,
                idempotency_key=f"key-dur-over-24h-{extra}",
            )
            with pytest.raises(ValidationException) as exc_info:
                await create_booking_hold(session_bad, customer_bad.id, req_bad)
            assert exc_info.value.status_code == 422
            assert session_bad.added == []
            assert session_bad.committed is False

    @pytest.mark.anyio
    @pytest.mark.parametrize("bad_delta", [timedelta(0), timedelta(seconds=-1), timedelta(microseconds=-1)])
    async def test_validate_slot_rejects_zero_or_negative_duration_directly(self, bad_delta: timedelta):
        db_clock = datetime(2099, 12, 15, 8, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=False, is_24_hours=True),
        ]
        session, _, facility, resource, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )
        start = datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
        with pytest.raises(ValidationException) as exc_info:
            await validate_and_price_booking_slot(facility, resource, start, start + bad_delta, session)
        assert exc_info.value.status_code == 422


class TestSlotGridAlignmentValidation:
    """M7.5 Defect 2.5: bookings must align with the resource's actual availability slot grid."""

    @pytest.mark.anyio
    async def test_aligned_hourly_and_multi_slot_bookings_accepted(self):
        db_clock = datetime(2099, 12, 15, 7, 0, 0, tzinfo=timezone.utc)  # Tuesday
        hours = [
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=uuid.uuid4(),
                day_of_week=1,
                is_closed=False,
                is_24_hours=False,
                open_time=time(9, 0),
                close_time=time(17, 0),
            ),
        ]
        session1, customer1, facility1, resource1, rule1 = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )
        slots = availability_service.generate_available_slots(
            facility1, resource1, date(2099, 12, 15), hours[0], [], [rule1]
        )
        assert any(s.start == "2099-12-15T10:00:00Z" for s in slots)

        req_single = BookingCreateRequest(
            resource_id=resource1.id,
            start_time=datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2099, 12, 15, 11, 0, 0, tzinfo=timezone.utc),
            idempotency_key="key-grid-single",
        )
        b1 = await create_booking_hold(session1, customer1.id, req_single)
        assert b1.total_price == Decimal("40.00")
        assert session1.committed is True

        session2, customer2, _, resource2, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )
        req_multi = BookingCreateRequest(
            resource_id=resource2.id,
            start_time=datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2099, 12, 15, 13, 0, 0, tzinfo=timezone.utc),
            idempotency_key="key-grid-multi",
        )
        b2 = await create_booking_hold(session2, customer2.id, req_multi)
        assert b2.total_price == Decimal("120.00")
        assert session2.committed is True

    @pytest.mark.anyio
    @pytest.mark.parametrize("offset_minutes", [15, 30, 45])
    async def test_off_grid_hourly_start_times_rejected(self, offset_minutes: int):
        db_clock = datetime(2099, 12, 15, 7, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=uuid.uuid4(),
                day_of_week=1,
                is_closed=False,
                is_24_hours=False,
                open_time=time(9, 0),
                close_time=time(17, 0),
            ),
        ]
        session, customer, _, resource, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )
        start = datetime(2099, 12, 15, 10, offset_minutes, 0, tzinfo=timezone.utc)
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=start,
            end_time=start + timedelta(hours=1),
            idempotency_key=f"key-grid-off-{offset_minutes}",
        )
        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session, customer.id, req)
        assert exc_info.value.status_code == 422
        assert "availability slot grid" in exc_info.value.message
        assert session.added == []
        assert session.committed is False

    @pytest.mark.anyio
    async def test_non_midnight_open_time_anchors_slot_grid(self):
        db_clock = datetime(2099, 12, 15, 7, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=uuid.uuid4(),
                day_of_week=1,
                is_closed=False,
                is_24_hours=False,
                open_time=time(9, 30),
                close_time=time(17, 30),
            ),
        ]
        # Verify availability_service anchors slots at 09:30, 10:30, ...
        session_ok, customer_ok, facility_ok, resource_ok, rule_ok = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )
        slots = availability_service.generate_available_slots(
            facility_ok, resource_ok, date(2099, 12, 15), hours[0], [], [rule_ok]
        )
        assert slots[0].start == "2099-12-15T09:30:00Z"
        assert slots[1].start == "2099-12-15T10:30:00Z"

        # Aligned to 09:30 anchor (10:30 -> 11:30) accepted
        req_ok = BookingCreateRequest(
            resource_id=resource_ok.id,
            start_time=datetime(2099, 12, 15, 10, 30, 0, tzinfo=timezone.utc),
            end_time=datetime(2099, 12, 15, 11, 30, 0, tzinfo=timezone.utc),
            idempotency_key="key-anchor-0930-ok",
        )
        b_ok = await create_booking_hold(session_ok, customer_ok.id, req_ok)
        assert b_ok.status == BookingStatus.PENDING_HOLD
        assert session_ok.committed is True

        # Top-of-hour 10:00 -> 11:00 (not aligned to 09:30 grid anchor) rejected
        session_bad, customer_bad, _, resource_bad, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )
        req_bad = BookingCreateRequest(
            resource_id=resource_bad.id,
            start_time=datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2099, 12, 15, 11, 0, 0, tzinfo=timezone.utc),
            idempotency_key="key-anchor-0930-off",
        )
        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session_bad, customer_bad.id, req_bad)
        assert exc_info.value.status_code == 422
        assert "availability slot grid" in exc_info.value.message
        assert session_bad.added == []
        assert session_bad.committed is False

    @pytest.mark.anyio
    async def test_overnight_post_midnight_aligned_accepted_and_off_grid_rejected(self):
        tz_ny = ZoneInfo("America/New_York")
        db_clock = datetime(2099, 12, 14, 15, 0, 0, tzinfo=timezone.utc)  # Monday Dec 14 NY
        hours = [
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=uuid.uuid4(),
                day_of_week=0,  # Monday 18:30 - 02:30 overnight
                is_closed=False,
                is_24_hours=False,
                open_time=time(18, 30),
                close_time=time(2, 30),
            ),
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=uuid.uuid4(),
                day_of_week=1,  # Tuesday closed
                is_closed=True,
            ),
        ]

        # 1. Valid post-midnight aligned slot (Tuesday 00:30 -> 01:30 NY) accepted
        session_ok, customer_ok, facility_ok, resource_ok, rule_ok = _build_create_booking_context(
            db_clock, tz_name="America/New_York", operating_hours=hours
        )
        slots = availability_service.generate_available_slots(
            facility_ok, resource_ok, date(2099, 12, 14), hours[0], [], [rule_ok]
        )
        tue_0030 = datetime(2099, 12, 15, 0, 30, 0, tzinfo=tz_ny)
        assert any(s.start_local == tue_0030.isoformat() for s in slots)

        req_ok = BookingCreateRequest(
            resource_id=resource_ok.id,
            start_time=tue_0030,
            end_time=tue_0030 + timedelta(hours=1),
            idempotency_key="key-ov-grid-ok",
        )
        b_ok = await create_booking_hold(session_ok, customer_ok.id, req_ok)
        assert b_ok.status == BookingStatus.PENDING_HOLD
        assert session_ok.committed is True

        # 2. Off-grid post-midnight slots inside 18:30-02:30 window rejected (01:00 and 00:45)
        for hh, mm in ((1, 0), (0, 45)):
            session_bad, customer_bad, _, resource_bad, _ = _build_create_booking_context(
                db_clock, tz_name="America/New_York", operating_hours=hours
            )
            bad_start = datetime(2099, 12, 15, hh, mm, 0, tzinfo=tz_ny)
            req_bad = BookingCreateRequest(
                resource_id=resource_bad.id,
                start_time=bad_start,
                end_time=bad_start + timedelta(hours=1),
                idempotency_key=f"key-ov-grid-off-{hh:02d}{mm:02d}",
            )
            with pytest.raises(ValidationException) as exc_info:
                await create_booking_hold(session_bad, customer_bad.id, req_bad)
            assert exc_info.value.status_code == 422
            assert "availability slot grid" in exc_info.value.message
            assert session_bad.added == []
            assert session_bad.committed is False

    @pytest.mark.anyio
    async def test_thirty_minute_slot_duration_grid_alignment(self):
        db_clock = datetime(2099, 12, 15, 7, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=uuid.uuid4(),
                day_of_week=1,
                is_closed=False,
                is_24_hours=False,
                open_time=time(9, 0),
                close_time=time(17, 0),
            ),
        ]

        # Aligned 30m slot (09:30 -> 10:00 -> $20.00) and multi-slot (10:30 -> 11:30 -> $40.00)
        for idx, (sh, sm, dur_m, expected_price) in enumerate(
            ((9, 30, 30, Decimal("20.00")), (10, 30, 60, Decimal("40.00")))
        ):
            session_ok, customer_ok, _, resource_ok, _ = _build_create_booking_context(
                db_clock, tz_name="UTC", operating_hours=hours
            )
            resource_ok.slot_duration_minutes = 30
            start_ok = datetime(2099, 12, 15, sh, sm, 0, tzinfo=timezone.utc)
            req_ok = BookingCreateRequest(
                resource_id=resource_ok.id,
                start_time=start_ok,
                end_time=start_ok + timedelta(minutes=dur_m),
                idempotency_key=f"key-30m-ok-{idx}",
            )
            b_ok = await create_booking_hold(session_ok, customer_ok.id, req_ok)
            assert b_ok.total_price == expected_price
            assert session_ok.committed is True

        # Off-grid 15m/10m offsets (09:15, 09:40) on 30m resource rejected
        for mm in (15, 40):
            session_bad, customer_bad, _, resource_bad, _ = _build_create_booking_context(
                db_clock, tz_name="UTC", operating_hours=hours
            )
            resource_bad.slot_duration_minutes = 30
            start_bad = datetime(2099, 12, 15, 9, mm, 0, tzinfo=timezone.utc)
            req_bad = BookingCreateRequest(
                resource_id=resource_bad.id,
                start_time=start_bad,
                end_time=start_bad + timedelta(minutes=30),
                idempotency_key=f"key-30m-off-{mm}",
            )
            with pytest.raises(ValidationException) as exc_info:
                await create_booking_hold(session_bad, customer_bad.id, req_bad)
            assert exc_info.value.status_code == 422
            assert "availability slot grid" in exc_info.value.message
            assert session_bad.added == []
            assert session_bad.committed is False

    @pytest.mark.anyio
    async def test_dst_spring_forward_and_fall_back_slot_grid_alignment(self):
        tz_ny = ZoneInfo("America/New_York")

        # 1. Spring Forward Sunday 2099-03-08 in America/New_York (02:00 jumps to 03:00 EDT)
        spring_clock = datetime(2099, 3, 7, 12, 0, 0, tzinfo=timezone.utc)
        spring_hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=6, is_closed=False, is_24_hours=True),
        ]
        session_sf, customer_sf, facility_sf, resource_sf, rule_sf = _build_create_booking_context(
            spring_clock, tz_name="America/New_York", operating_hours=spring_hours
        )
        sf_slots = availability_service.generate_available_slots(
            facility_sf, resource_sf, date(2099, 3, 8), spring_hours[0], [], [rule_sf]
        )
        assert len(sf_slots) == 23
        assert any(s.start == "2099-03-08T07:00:00Z" for s in sf_slots)  # 03:00-04:00 EDT

        req_sf_ok = BookingCreateRequest(
            resource_id=resource_sf.id,
            start_time=datetime(2099, 3, 8, 7, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2099, 3, 8, 8, 0, 0, tzinfo=timezone.utc),
            idempotency_key="key-dst-sf-ok",
        )
        b_sf = await create_booking_hold(session_sf, customer_sf.id, req_sf_ok)
        assert b_sf.status == BookingStatus.PENDING_HOLD
        assert session_sf.committed is True

        session_sf_bad, customer_sf_bad, _, resource_sf_bad, _ = _build_create_booking_context(
            spring_clock, tz_name="America/New_York", operating_hours=spring_hours
        )
        req_sf_bad = BookingCreateRequest(
            resource_id=resource_sf_bad.id,
            start_time=datetime(2099, 3, 8, 7, 15, 0, tzinfo=timezone.utc),
            end_time=datetime(2099, 3, 8, 8, 15, 0, tzinfo=timezone.utc),
            idempotency_key="key-dst-sf-off",
        )
        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session_sf_bad, customer_sf_bad.id, req_sf_bad)
        assert exc_info.value.status_code == 422
        assert "availability slot grid" in exc_info.value.message
        assert session_sf_bad.added == []
        assert session_sf_bad.committed is False

        # 2. Spring Forward gap anchor (open_time=02:30 resolves to 03:00 EDT = 07:00Z)
        gap_hours = [
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=uuid.uuid4(),
                day_of_week=6,
                is_closed=False,
                is_24_hours=False,
                open_time=time(2, 30),
                close_time=time(10, 0),
            ),
        ]
        session_gap_ok, customer_gap_ok, _, resource_gap_ok, _ = _build_create_booking_context(
            spring_clock, tz_name="America/New_York", operating_hours=gap_hours
        )
        req_gap_ok = BookingCreateRequest(
            resource_id=resource_gap_ok.id,
            start_time=datetime(2099, 3, 8, 7, 0, 0, tzinfo=timezone.utc),  # 03:00 EDT
            end_time=datetime(2099, 3, 8, 8, 0, 0, tzinfo=timezone.utc),
            idempotency_key="key-dst-gap-ok",
        )
        assert (await create_booking_hold(session_gap_ok, customer_gap_ok.id, req_gap_ok)).status == BookingStatus.PENDING_HOLD

        session_gap_bad, customer_gap_bad, _, resource_gap_bad, _ = _build_create_booking_context(
            spring_clock, tz_name="America/New_York", operating_hours=gap_hours
        )
        req_gap_bad = BookingCreateRequest(
            resource_id=resource_gap_bad.id,
            start_time=datetime(2099, 3, 8, 7, 30, 0, tzinfo=timezone.utc),  # 03:30 EDT off gap-adjusted 03:00 grid
            end_time=datetime(2099, 3, 8, 8, 30, 0, tzinfo=timezone.utc),
            idempotency_key="key-dst-gap-off",
        )
        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session_gap_bad, customer_gap_bad.id, req_gap_bad)
        assert exc_info.value.status_code == 422
        assert "availability slot grid" in exc_info.value.message
        assert session_gap_bad.added == []
        assert session_gap_bad.committed is False

        # 3. Fall Back Sunday 2099-11-01 in America/New_York (01:00 repeats; fold=1 is 06:00Z-07:00Z)
        fall_clock = datetime(2099, 10, 31, 12, 0, 0, tzinfo=timezone.utc)
        fall_hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=6, is_closed=False, is_24_hours=True),
        ]
        session_fb, customer_fb, facility_fb, resource_fb, rule_fb = _build_create_booking_context(
            fall_clock, tz_name="America/New_York", operating_hours=fall_hours
        )
        fb_slots = availability_service.generate_available_slots(
            facility_fb, resource_fb, date(2099, 11, 1), fall_hours[0], [], [rule_fb]
        )
        assert len(fb_slots) == 25
        second_0100 = datetime(2099, 11, 1, 1, 0, 0, tzinfo=tz_ny, fold=1)
        assert second_0100.astimezone(timezone.utc) == datetime(2099, 11, 1, 6, 0, 0, tzinfo=timezone.utc)

        req_fb_ok = BookingCreateRequest(
            resource_id=resource_fb.id,
            start_time=second_0100,
            end_time=datetime(2099, 11, 1, 7, 0, 0, tzinfo=timezone.utc),
            idempotency_key="key-dst-fb-ok",
        )
        b_fb = await create_booking_hold(session_fb, customer_fb.id, req_fb_ok)
        assert b_fb.status == BookingStatus.PENDING_HOLD
        assert session_fb.committed is True

        session_fb_bad, customer_fb_bad, _, resource_fb_bad, _ = _build_create_booking_context(
            fall_clock, tz_name="America/New_York", operating_hours=fall_hours
        )
        req_fb_bad = BookingCreateRequest(
            resource_id=resource_fb_bad.id,
            start_time=datetime(2099, 11, 1, 1, 30, 0, tzinfo=tz_ny, fold=1),
            end_time=datetime(2099, 11, 1, 2, 30, 0, tzinfo=timezone.utc) + timedelta(hours=5),  # 07:30Z
            idempotency_key="key-dst-fb-off",
        )
        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(session_fb_bad, customer_fb_bad.id, req_fb_bad)
        assert exc_info.value.status_code == 422
        assert "availability slot grid" in exc_info.value.message
        assert session_fb_bad.added == []
        assert session_fb_bad.committed is False


class TestMultiSlotPerSlotPricingValidation:
    """M7.5 Defect 2.6: booking total_price must sum constituent slot prices independently."""

    @pytest.mark.anyio
    async def test_single_slot_and_identical_rate_multi_slot_pricing(self):
        db_clock = datetime(2099, 12, 15, 7, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=False, is_24_hours=True),
        ]
        # Single slot -> $40.00
        s1, c1, _, r1, _ = _build_create_booking_context(db_clock, tz_name="UTC", operating_hours=hours)
        b1 = await create_booking_hold(
            s1,
            c1.id,
            BookingCreateRequest(
                resource_id=r1.id,
                start_time=datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc),
                end_time=datetime(2099, 12, 15, 11, 0, 0, tzinfo=timezone.utc),
                idempotency_key="key-price-single",
            ),
        )
        assert b1.total_price == Decimal("40.00")

        # Two identical-rate slots -> $80.00
        s2, c2, _, r2, _ = _build_create_booking_context(db_clock, tz_name="UTC", operating_hours=hours)
        b2 = await create_booking_hold(
            s2,
            c2.id,
            BookingCreateRequest(
                resource_id=r2.id,
                start_time=datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc),
                end_time=datetime(2099, 12, 15, 12, 0, 0, tzinfo=timezone.utc),
                idempotency_key="key-price-identical-multi",
            ),
        )
        assert b2.total_price == Decimal("80.00")
        assert s2.committed is True

    @pytest.mark.anyio
    async def test_consecutive_slot_rate_change_and_exact_boundary_exclusion(self):
        db_clock = datetime(2099, 12, 15, 7, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=False, is_24_hours=True),
        ]
        rules = [
            PricingRule(
                id=uuid.uuid4(),
                resource_id=uuid.uuid4(),
                name="Daytime $40",
                price_per_hour=Decimal("40.00"),
                priority=0,
                updated_at=db_clock - timedelta(days=5),
            ),
            PricingRule(
                id=uuid.uuid4(),
                resource_id=uuid.uuid4(),
                name="Peak Evening $65",
                price_per_hour=Decimal("65.00"),
                start_time=time(18, 0),
                end_time=time(22, 0),
                priority=10,
                updated_at=db_clock - timedelta(days=4),
            ),
            PricingRule(
                id=uuid.uuid4(),
                resource_id=uuid.uuid4(),
                name="Late Night $25",
                price_per_hour=Decimal("25.00"),
                start_time=time(22, 0),
                end_time=time(23, 59, 59),
                priority=10,
                updated_at=db_clock - timedelta(days=3),
            ),
        ]

        # 1. [17:00, 18:00) ending right at 18:00 slot boundary must NOT include Peak $65 -> $40.00
        s_end, c_end, _, r_end, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours, pricing_rules=rules
        )
        b_end = await create_booking_hold(
            s_end,
            c_end.id,
            BookingCreateRequest(
                resource_id=r_end.id,
                start_time=datetime(2099, 12, 15, 17, 0, 0, tzinfo=timezone.utc),
                end_time=datetime(2099, 12, 15, 18, 0, 0, tzinfo=timezone.utc),
                idempotency_key="key-price-boundary-1800",
            ),
        )
        assert b_end.total_price == Decimal("40.00")

        # 2. [17:00, 19:00) spans Daytime ($40) + Peak ($65) -> $105.00 and matches availability slot sum
        s_mix, c_mix, f_mix, r_mix, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours, pricing_rules=rules
        )
        gen_slots = availability_service.generate_available_slots(
            f_mix, r_mix, date(2099, 12, 15), hours[0], [], rules
        )
        expected_sum = sum(
            Decimal(sl.price)
            for sl in gen_slots
            if sl.start in ("2099-12-15T17:00:00Z", "2099-12-15T18:00:00Z")
        )
        assert expected_sum == Decimal("105.00")

        b_mix = await create_booking_hold(
            s_mix,
            c_mix.id,
            BookingCreateRequest(
                resource_id=r_mix.id,
                start_time=datetime(2099, 12, 15, 17, 0, 0, tzinfo=timezone.utc),
                end_time=datetime(2099, 12, 15, 19, 0, 0, tzinfo=timezone.utc),
                idempotency_key="key-price-multi-diff",
            ),
        )
        assert b_mix.total_price == expected_sum

    @pytest.mark.anyio
    async def test_cross_midnight_and_overnight_weekday_specific_pricing(self):
        tz_ny = ZoneInfo("America/New_York")
        db_clock = datetime(2099, 12, 14, 15, 0, 0, tzinfo=timezone.utc)  # Monday Dec 14 NY
        hours = [
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=uuid.uuid4(),
                day_of_week=0,  # Monday 18:30 - 02:30 overnight
                is_closed=False,
                is_24_hours=False,
                open_time=time(18, 30),
                close_time=time(2, 30),
            ),
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=uuid.uuid4(),
                day_of_week=1,  # Tuesday 24h
                is_closed=False,
                is_24_hours=True,
            ),
        ]
        rules = [
            PricingRule(
                id=uuid.uuid4(),
                resource_id=uuid.uuid4(),
                name="Monday Rate $40",
                price_per_hour=Decimal("40.00"),
                applies_to_days=[0],
                priority=5,
                updated_at=db_clock - timedelta(days=5),
            ),
            PricingRule(
                id=uuid.uuid4(),
                resource_id=uuid.uuid4(),
                name="Tuesday Rate $75",
                price_per_hour=Decimal("75.00"),
                applies_to_days=[1],
                priority=5,
                updated_at=db_clock - timedelta(days=5),
            ),
        ]

        # 1. Overnight booking crossing midnight: Mon 23:30-00:30 ($40) + Tue 00:30-01:30 ($75) = $115.00
        s_ov, c_ov, f_ov, r_ov, _ = _build_create_booking_context(
            db_clock, tz_name="America/New_York", operating_hours=hours, pricing_rules=rules
        )
        start_mon_2330 = datetime(2099, 12, 14, 23, 30, 0, tzinfo=tz_ny)
        end_tue_0130 = datetime(2099, 12, 15, 1, 30, 0, tzinfo=tz_ny)
        ov_slots = availability_service.generate_available_slots(
            f_ov, r_ov, date(2099, 12, 14), hours[0], [], rules
        )
        ov_expected = sum(
            Decimal(sl.price)
            for sl in ov_slots
            if sl.start_local in (start_mon_2330.isoformat(), (start_mon_2330 + timedelta(hours=1)).isoformat())
        )
        assert ov_expected == Decimal("115.00")

        b_ov = await create_booking_hold(
            s_ov,
            c_ov.id,
            BookingCreateRequest(
                resource_id=r_ov.id,
                start_time=start_mon_2330,
                end_time=end_tue_0130,
                idempotency_key="key-price-ov-cross-wd",
            ),
        )
        assert b_ov.total_price == ov_expected
        persisted_booking = next(obj for obj in s_ov.added if isinstance(obj, Booking))
        assert persisted_booking.total_price == Decimal("115.00")

    @pytest.mark.anyio
    async def test_missing_rule_on_later_constituent_slot_rejects_without_persisting(self):
        db_clock = datetime(2099, 12, 15, 7, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=False, is_24_hours=True),
        ]
        # Rule only covers 10:00..11:00 local; 11:00..12:00 has NO pricing rule
        partial_rules = [
            PricingRule(
                id=uuid.uuid4(),
                resource_id=uuid.uuid4(),
                name="Morning Only",
                price_per_hour=Decimal("50.00"),
                start_time=time(10, 0),
                end_time=time(11, 0),
                priority=0,
                updated_at=db_clock - timedelta(days=2),
            ),
        ]

        # Single slot [10:00, 11:00) succeeds ($50.00) and stops before unpriced 11:00 slot
        s_ok, c_ok, _, r_ok, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours, pricing_rules=partial_rules
        )
        b_ok = await create_booking_hold(
            s_ok,
            c_ok.id,
            BookingCreateRequest(
                resource_id=r_ok.id,
                start_time=datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc),
                end_time=datetime(2099, 12, 15, 11, 0, 0, tzinfo=timezone.utc),
                idempotency_key="key-price-stop-at-end",
            ),
        )
        assert b_ok.total_price == Decimal("50.00")

        # Multi-slot [10:00, 12:00) must reject (422) because 2nd slot [11:00, 12:00) has no active rule
        s_bad, c_bad, _, r_bad, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours, pricing_rules=partial_rules
        )
        with pytest.raises(ValidationException) as exc_info:
            await create_booking_hold(
                s_bad,
                c_bad.id,
                BookingCreateRequest(
                    resource_id=r_bad.id,
                    start_time=datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc),
                    end_time=datetime(2099, 12, 15, 12, 0, 0, tzinfo=timezone.utc),
                    idempotency_key="key-price-unpriced-slot2",
                ),
            )
        assert exc_info.value.status_code == 422
        assert s_bad.added == []
        assert s_bad.committed is False

    @pytest.mark.anyio
    async def test_thirty_minute_resource_rate_split_and_per_slot_rounding(self):
        db_clock = datetime(2099, 12, 15, 7, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=False, is_24_hours=True),
        ]
        rules = [
            PricingRule(
                id=uuid.uuid4(),
                resource_id=uuid.uuid4(),
                name="Base $10.01/hr",  # 30m slot = $5.005 -> $5.01 ROUND_HALF_UP per slot
                price_per_hour=Decimal("10.01"),
                priority=0,
                updated_at=db_clock - timedelta(days=5),
            ),
            PricingRule(
                id=uuid.uuid4(),
                resource_id=uuid.uuid4(),
                name="Peak 18:00 $70/hr",  # 30m slot = $35.00
                price_per_hour=Decimal("70.00"),
                start_time=time(18, 0),
                end_time=time(22, 0),
                priority=10,
                updated_at=db_clock - timedelta(days=4),
            ),
        ]

        # Two base 30m slots [10:00, 11:00) -> $5.01 + $5.01 = $10.02 matching availability slot sum
        s_round, c_round, f_round, r_round, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours, pricing_rules=rules
        )
        r_round.slot_duration_minutes = 30
        b_round = await create_booking_hold(
            s_round,
            c_round.id,
            BookingCreateRequest(
                resource_id=r_round.id,
                start_time=datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc),
                end_time=datetime(2099, 12, 15, 11, 0, 0, tzinfo=timezone.utc),
                idempotency_key="key-price-30m-round",
            ),
        )
        assert b_round.total_price == Decimal("10.02")

        # 30m transition across 18:00 boundary [17:30, 18:30) -> $5.01 + $35.00 = $40.01
        s_split, c_split, f_split, r_split, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours, pricing_rules=rules
        )
        r_split.slot_duration_minutes = 30
        avail = availability_service.generate_available_slots(
            f_split, r_split, date(2099, 12, 15), hours[0], [], rules
        )
        expected_split = sum(
            Decimal(sl.price)
            for sl in avail
            if sl.start in ("2099-12-15T17:30:00Z", "2099-12-15T18:00:00Z")
        )
        assert expected_split == Decimal("40.01")

        b_split = await create_booking_hold(
            s_split,
            c_split.id,
            BookingCreateRequest(
                resource_id=r_split.id,
                start_time=datetime(2099, 12, 15, 17, 30, 0, tzinfo=timezone.utc),
                end_time=datetime(2099, 12, 15, 18, 30, 0, tzinfo=timezone.utc),
                idempotency_key="key-price-30m-split",
            ),
        )
        assert b_split.total_price == expected_split


class _FakeIdempotencyReplaySession(_FakeCreateBookingSession):
    """Non-DB AsyncSession double simulating early lookup hits and 23505 concurrent replay races."""

    def __init__(
        self,
        customer: User,
        facility: Facility,
        resource: Resource,
        operating_hours: list[OperatingHours],
        pricing_rule: PricingRule,
        db_clock: datetime,
        existing_reg: IdempotencyRegistry,
        existing_booking: Optional[Booking] = None,
        blackout_dates: Optional[list[BlackoutDate]] = None,
        pricing_rules: Optional[list[PricingRule]] = None,
        simulate_concurrent_race: bool = False,
    ):
        super().__init__(
            customer,
            facility,
            resource,
            operating_hours,
            pricing_rule,
            db_clock,
            blackout_dates=blackout_dates,
            pricing_rules=pricing_rules,
        )
        self._existing_reg = existing_reg
        self._existing_booking = existing_booking
        self._simulate_concurrent_race = simulate_concurrent_race
        self._idempotency_lookup_count = 0
        self.rolled_back = False

    async def flush(self):
        if any(isinstance(obj, IdempotencyRegistry) for obj in self.added):
            orig = SimpleNamespace(
                sqlstate="23505",
                diag=SimpleNamespace(constraint_name="uq_idempotency_registry_customer_key"),
            )
            raise IntegrityError("duplicate idempotency key", params={}, orig=orig)
        return None

    async def execute(self, stmt):
        compiled = stmt.compile(dialect=postgresql.dialect())
        sql = str(compiled).lower()
        if "from idempotency_registry" in sql:
            self.executed_sql.append(sql)
            self._idempotency_lookup_count += 1
            if self._simulate_concurrent_race and self._idempotency_lookup_count == 1:
                return _ScalarResult(None)
            return _ScalarResult(self._existing_reg)
        if "from bookings" in sql:
            self.executed_sql.append(sql)
            return _ScalarResult(self._existing_booking)
        return await super().execute(stmt)

    async def rollback(self):
        self.rolled_back = True


def _build_replay_fixture(
    *,
    reg_status: IdempotencyStatus,
    response_payload: Optional[dict] = None,
    with_booking: bool = False,
    hash_override: Optional[str] = None,
    db_clock: Optional[datetime] = None,
    customer_active: bool = True,
    facility_active: bool = True,
    resource_active: bool = True,
    operating_hours: Optional[list[OperatingHours]] = None,
    blackout_dates: Optional[list[BlackoutDate]] = None,
    pricing_rules: Optional[list[PricingRule]] = None,
    simulate_concurrent_race: bool = False,
):
    effective_clock = db_clock or datetime(2099, 12, 15, 7, 0, 0, tzinfo=timezone.utc)
    start_dt = datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
    end_dt = datetime(2099, 12, 15, 11, 0, 0, tzinfo=timezone.utc)
    hours = operating_hours if operating_hours is not None else [
        OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=False, is_24_hours=True),
    ]
    base_session, customer, facility, resource, pricing_rule = _build_create_booking_context(
        effective_clock,
        tz_name="UTC",
        operating_hours=hours,
        blackout_dates=blackout_dates,
        pricing_rules=pricing_rules,
    )
    customer.is_active = customer_active
    facility.is_active = facility_active
    resource.is_active = resource_active
    hours = base_session._operating_hours

    req = BookingCreateRequest(
        resource_id=resource.id,
        start_time=start_dt,
        end_time=end_dt,
        idempotency_key="key-replay-defect-27",
        notes="Replay Check",
    )
    req_hash = hash_override or compute_canonical_request_hash(
        customer.id, req.resource_id, req.start_time, req.end_time, req.notes
    )

    existing_booking: Optional[Booking] = None
    booking_id: Optional[uuid.UUID] = None
    if with_booking:
        booking_id = uuid.uuid4()
        existing_booking = Booking(
            id=booking_id,
            customer_id=customer.id,
            resource_id=resource.id,
            time_range=Range(start_dt, end_dt, bounds="[)"),
            status=BookingStatus.PENDING_HOLD,
            total_price=Decimal("40.00"),
            idempotency_key=req.idempotency_key,
            request_hash=req_hash,
            notes=req.notes,
            expires_at=effective_clock + timedelta(minutes=15),
            created_at=start_dt - timedelta(hours=3),
        )

    existing_reg = IdempotencyRegistry(
        id=uuid.uuid4(),
        customer_id=customer.id,
        idempotency_key=req.idempotency_key,
        request_hash=req_hash,
        booking_id=booking_id,
        status=reg_status,
        response_payload=response_payload,
        created_at=start_dt - timedelta(hours=3),
        archived_at=start_dt - timedelta(hours=2) if reg_status == IdempotencyStatus.ARCHIVED else None,
    )
    session = _FakeIdempotencyReplaySession(
        customer,
        facility,
        resource,
        hours,
        pricing_rule,
        effective_clock,
        existing_reg=existing_reg,
        existing_booking=existing_booking,
        blackout_dates=blackout_dates,
        pricing_rules=pricing_rules,
        simulate_concurrent_race=simulate_concurrent_race,
    )
    return session, customer, req, existing_reg, existing_booking


class TestArchivedIdempotencyReplay:
    """M7.5 Defect 2.7: ARCHIVED idempotency replay must preserve return-type safety and endpoint serialization."""

    @pytest.mark.anyio
    async def test_archived_replay_with_valid_payload_returns_typed_replay(self):
        archived_booking_id = uuid.uuid4()
        session, customer, req, _, _ = _build_replay_fixture(
            reg_status=IdempotencyStatus.ARCHIVED,
            response_payload={
                "id": str(archived_booking_id),
                "customer_id": str(uuid.uuid4()),
                "resource_id": str(uuid.uuid4()),
                "start_time": "2099-12-15T10:00:00Z",
                "end_time": "2099-12-15T11:00:00Z",
                "status": "confirmed",
                "total_price": "40.00",
                "idempotency_key": "key-replay-defect-27",
                "notes": "Replay Check",
                "expires_at": None,
                "created_at": "2099-12-15T06:58:00Z",
                "confirmed_at": "2099-12-15T06:59:00Z",
                "cancelled_at": None,
                "cancellation_reason": None,
            },
            with_booking=False,
        )
        session._existing_reg.response_payload["customer_id"] = str(customer.id)
        session._existing_reg.response_payload["resource_id"] = str(req.resource_id)

        result = await create_booking_hold(session, customer.id, req)
        assert isinstance(result, ArchivedBookingReplay)
        assert not isinstance(result, Booking)
        assert result.payload["id"] == str(archived_booking_id)
        assert session.committed is True
        assert session.rolled_back is False

    @pytest.mark.anyio
    async def test_archived_replay_without_payload_falls_back_to_booking_id(self):
        session, customer, req, _, existing_booking = _build_replay_fixture(
            reg_status=IdempotencyStatus.ARCHIVED,
            response_payload=None,
            with_booking=True,
        )

        result = await create_booking_hold(session, customer.id, req)
        assert isinstance(result, Booking)
        assert result is existing_booking
        assert session.committed is True
        assert session.rolled_back is False

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        ("payload_val", "dangling_booking_id"),
        [
            (None, False),
            (None, True),
            ({}, False),
        ],
    )
    async def test_archived_replay_without_usable_payload_or_booking_raises_not_found(
        self, payload_val: Optional[dict], dangling_booking_id: bool
    ):
        session, customer, req, existing_reg, _ = _build_replay_fixture(
            reg_status=IdempotencyStatus.ARCHIVED,
            response_payload=payload_val,
            with_booking=False,
        )
        if dangling_booking_id:
            existing_reg.booking_id = uuid.uuid4()

        with pytest.raises(EntityNotFoundException) as exc_info:
            await create_booking_hold(session, customer.id, req)
        assert exc_info.value.status_code == 404
        assert session.rolled_back is True
        assert session.committed is False

    @pytest.mark.anyio
    async def test_archived_replay_with_mismatched_request_hash_raises_422(self):
        session, customer, req, _, _ = _build_replay_fixture(
            reg_status=IdempotencyStatus.ARCHIVED,
            response_payload={"id": str(uuid.uuid4())},
            hash_override="f" * 64,
        )

        with pytest.raises(IdempotencyConflictException) as exc_info:
            await create_booking_hold(session, customer.id, req)
        assert exc_info.value.status_code == 422
        assert session.rolled_back is True
        assert session.committed is False

    @pytest.mark.anyio
    async def test_active_idempotency_replay_behavior_unchanged(self):
        session, customer, req, _, existing_booking = _build_replay_fixture(
            reg_status=IdempotencyStatus.ACTIVE,
            response_payload=None,
            with_booking=True,
        )

        result = await create_booking_hold(session, customer.id, req)
        assert isinstance(result, Booking)
        assert result is existing_booking
        assert session.committed is True

    @pytest.mark.anyio
    async def test_api_endpoint_serializes_archived_and_active_replays_cleanly(self):
        def _build_api_client(fake_session, fake_customer):
            test_app = FastAPI()
            test_app.add_exception_handler(ReservaException, reserva_exception_handler)
            test_app.include_router(bookings_router, prefix="/api/v1")

            async def _override_db():
                yield fake_session

            async def _override_user():
                return fake_customer

            test_app.dependency_overrides[get_db] = _override_db
            test_app.dependency_overrides[get_current_user] = _override_user
            return AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test")

        # 1. ARCHIVED with valid response_payload JSON -> 201 validated BookingResponse
        archived_bid = uuid.uuid4()
        session1, customer1, req1, _, _ = _build_replay_fixture(
            reg_status=IdempotencyStatus.ARCHIVED,
            response_payload={
                "id": str(archived_bid),
                "customer_id": str(uuid.uuid4()),
                "resource_id": str(uuid.uuid4()),
                "start_time": "2099-12-15T10:00:00Z",
                "end_time": "2099-12-15T11:00:00Z",
                "status": "confirmed",
                "total_price": "40.00",
                "idempotency_key": "key-replay-defect-27",
                "notes": "Replay Check",
                "expires_at": None,
                "created_at": "2099-12-15T06:58:00Z",
                "confirmed_at": "2099-12-15T06:59:00Z",
                "cancelled_at": None,
                "cancellation_reason": None,
            },
        )
        # Ensure payload customer/resource match customer1/req1 while testing real HTTP serialization
        session1._existing_reg.response_payload["customer_id"] = str(customer1.id)
        session1._existing_reg.response_payload["resource_id"] = str(req1.resource_id)

        async with _build_api_client(session1, customer1) as ac:
            res1 = await ac.post(
                "/api/v1/bookings",
                json={
                    "resource_id": str(req1.resource_id),
                    "start_time": req1.start_time.isoformat(),
                    "end_time": req1.end_time.isoformat(),
                    "idempotency_key": req1.idempotency_key,
                    "notes": req1.notes,
                },
            )
        assert res1.status_code == 201
        body1 = res1.json()
        assert body1["id"] == str(archived_bid)
        assert body1["status"] == "confirmed"
        assert body1["total_price"] == "40.00"

        # 2. ARCHIVED with invalid/corrupt response_payload -> 409 Conflict (never unhandled AttributeError/500)
        session2, customer2, req2, _, _ = _build_replay_fixture(
            reg_status=IdempotencyStatus.ARCHIVED,
            response_payload={"corrupt": "payload"},
        )
        async with _build_api_client(session2, customer2) as ac:
            res2 = await ac.post(
                "/api/v1/bookings",
                json={
                    "resource_id": str(req2.resource_id),
                    "start_time": req2.start_time.isoformat(),
                    "end_time": req2.end_time.isoformat(),
                    "idempotency_key": req2.idempotency_key,
                    "notes": req2.notes,
                },
            )
        assert res2.status_code == 409

        # 3. ARCHIVED with no response_payload + valid booking_id -> 201 via BookingResponse.from_orm_booking
        session3, customer3, req3, _, booking3 = _build_replay_fixture(
            reg_status=IdempotencyStatus.ARCHIVED,
            response_payload=None,
            with_booking=True,
        )
        async with _build_api_client(session3, customer3) as ac:
            res3 = await ac.post(
                "/api/v1/bookings",
                json={
                    "resource_id": str(req3.resource_id),
                    "start_time": req3.start_time.isoformat(),
                    "end_time": req3.end_time.isoformat(),
                    "idempotency_key": req3.idempotency_key,
                    "notes": req3.notes,
                },
            )
        assert res3.status_code == 201
        assert res3.json()["id"] == str(booking3.id)

        # 4. ACTIVE replay through endpoint -> 201 via BookingResponse.from_orm_booking
        session4, customer4, req4, _, booking4 = _build_replay_fixture(
            reg_status=IdempotencyStatus.ACTIVE,
            response_payload=None,
            with_booking=True,
        )
        async with _build_api_client(session4, customer4) as ac:
            res4 = await ac.post(
                "/api/v1/bookings",
                json={
                    "resource_id": str(req4.resource_id),
                    "start_time": req4.start_time.isoformat(),
                    "end_time": req4.end_time.isoformat(),
                    "idempotency_key": req4.idempotency_key,
                    "notes": req4.notes,
                },
            )
        assert res4.status_code == 201
        assert res4.json()["id"] == str(booking4.id)


class TestEarlyIdempotencyReplayBeforePreflight:
    """M7.5 Defect 2.8: idempotency replay must short-circuit before mutable pre-flight checks."""

    @staticmethod
    def _assert_no_preflight_executed(session: _FakeIdempotencyReplaySession) -> None:
        assert session.get_calls == []
        assert not any(sql.startswith("update bookings") for sql in session.executed_sql)
        assert not any("clock_timestamp()" in sql for sql in session.executed_sql)
        assert not any("from blackout_dates" in sql for sql in session.executed_sql)
        assert not any("from operating_hours" in sql for sql in session.executed_sql)
        assert not any("from pricing_rules" in sql for sql in session.executed_sql)

    @pytest.mark.anyio
    async def test_active_replay_succeeds_even_when_preflight_conditions_changed(self):
        # All pre-flight conditions would fail today: start time in past, facility & resource inactive,
        # blackout added, operating hours closed, pricing rules removed.
        past_clock = datetime(2099, 12, 16, 12, 0, 0, tzinfo=timezone.utc)
        closed_hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=True),
        ]
        blackouts = [BlackoutDate(id=uuid.uuid4(), facility_id=uuid.uuid4(), date=date(2099, 12, 15), reason="Closed")]

        session, customer, req, _, existing_booking = _build_replay_fixture(
            reg_status=IdempotencyStatus.ACTIVE,
            with_booking=True,
            db_clock=past_clock,
            facility_active=False,
            resource_active=False,
            operating_hours=closed_hours,
            blackout_dates=blackouts,
            pricing_rules=[],
        )

        result = await create_booking_hold(session, customer.id, req)
        assert isinstance(result, Booking)
        assert result is existing_booking
        assert session.committed is True
        assert session.rolled_back is False
        assert session.nested_entered is False
        self._assert_no_preflight_executed(session)

    @pytest.mark.anyio
    async def test_archived_replay_succeeds_even_when_preflight_conditions_changed(self):
        past_clock = datetime(2099, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
        closed_hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=True),
        ]
        blackouts = [BlackoutDate(id=uuid.uuid4(), facility_id=uuid.uuid4(), date=date(2099, 12, 15), reason="Holiday")]
        archived_bid = uuid.uuid4()

        session, customer, req, _, _ = _build_replay_fixture(
            reg_status=IdempotencyStatus.ARCHIVED,
            response_payload={
                "id": str(archived_bid),
                "customer_id": str(uuid.uuid4()),
                "resource_id": str(uuid.uuid4()),
                "start_time": "2099-12-15T10:00:00Z",
                "end_time": "2099-12-15T11:00:00Z",
                "status": "confirmed",
                "total_price": "40.00",
                "idempotency_key": "key-replay-defect-27",
                "notes": "Replay Check",
                "expires_at": None,
                "created_at": "2099-12-15T06:58:00Z",
                "confirmed_at": "2099-12-15T06:59:00Z",
                "cancelled_at": None,
                "cancellation_reason": None,
            },
            db_clock=past_clock,
            facility_active=False,
            resource_active=False,
            operating_hours=closed_hours,
            blackout_dates=blackouts,
            pricing_rules=[],
        )
        session._existing_reg.response_payload["customer_id"] = str(customer.id)
        session._existing_reg.response_payload["resource_id"] = str(req.resource_id)

        result = await create_booking_hold(session, customer.id, req)
        assert isinstance(result, ArchivedBookingReplay)
        assert result.payload["id"] == str(archived_bid)
        assert session.committed is True
        assert session.nested_entered is False
        self._assert_no_preflight_executed(session)

    @pytest.mark.anyio
    async def test_mismatched_params_still_returns_422_even_when_resource_inactive_or_past(self):
        past_clock = datetime(2099, 12, 16, 12, 0, 0, tzinfo=timezone.utc)
        session, customer, req, _, _ = _build_replay_fixture(
            reg_status=IdempotencyStatus.ACTIVE,
            with_booking=True,
            hash_override="0" * 64,
            db_clock=past_clock,
            facility_active=False,
            resource_active=False,
            pricing_rules=[],
        )

        with pytest.raises(IdempotencyConflictException) as exc_info:
            await create_booking_hold(session, customer.id, req)
        assert exc_info.value.status_code == 422
        assert session.rolled_back is True
        assert session.committed is False
        self._assert_no_preflight_executed(session)

    @pytest.mark.anyio
    async def test_inactive_or_erased_customer_cannot_replay_existing_record(self):
        session, customer, req, _, _ = _build_replay_fixture(
            reg_status=IdempotencyStatus.ACTIVE,
            with_booking=True,
            customer_active=False,
        )

        with pytest.raises(ForbiddenException) as exc_info:
            await create_booking_hold(session, customer.id, req)
        assert exc_info.value.status_code == 403
        assert session.committed is False
        assert not any("from idempotency_registry" in sql for sql in session.executed_sql)
        assert not any("from bookings" in sql for sql in session.executed_sql)
        self._assert_no_preflight_executed(session)

    @pytest.mark.anyio
    async def test_active_replay_with_missing_referenced_booking_raises_404_not_none(self):
        session, customer, req, existing_reg, _ = _build_replay_fixture(
            reg_status=IdempotencyStatus.ACTIVE,
            with_booking=False,
        )
        existing_reg.booking_id = uuid.uuid4()

        with pytest.raises(EntityNotFoundException) as exc_info:
            await create_booking_hold(session, customer.id, req)
        assert exc_info.value.status_code == 404
        assert session.rolled_back is True
        assert session.committed is False

    @pytest.mark.anyio
    async def test_fresh_idempotency_key_still_runs_preflight_validation(self):
        # Fresh key (not present in IdempotencyRegistry) against an inactive resource fails with 404.
        db_clock = datetime(2099, 12, 15, 7, 0, 0, tzinfo=timezone.utc)
        hours = [
            OperatingHours(id=uuid.uuid4(), facility_id=uuid.uuid4(), day_of_week=1, is_closed=False, is_24_hours=True),
        ]
        session, customer, _, resource, _ = _build_create_booking_context(
            db_clock, tz_name="UTC", operating_hours=hours
        )
        resource.is_active = False
        req = BookingCreateRequest(
            resource_id=resource.id,
            start_time=datetime(2099, 12, 15, 10, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2099, 12, 15, 11, 0, 0, tzinfo=timezone.utc),
            idempotency_key="key-fresh-preflight-inactive",
        )
        with pytest.raises(EntityNotFoundException) as exc_info:
            await create_booking_hold(session, customer.id, req)
        assert exc_info.value.status_code == 404
        assert len(session.get_calls) == 1
        assert any("from idempotency_registry" in sql for sql in session.executed_sql)

    @pytest.mark.anyio
    async def test_concurrent_race_savepoint_23505_fallback_resolves_via_shared_helper(self):
        # First idempotency lookup sees None (concurrent loser), SAVEPOINT flush raises 23505,
        # fallback lookup finds committed row and replays identically via _resolve_idempotency_replay.
        session_ok, customer_ok, req_ok, _, booking_ok = _build_replay_fixture(
            reg_status=IdempotencyStatus.ACTIVE,
            with_booking=True,
            simulate_concurrent_race=True,
        )
        res = await create_booking_hold(session_ok, customer_ok.id, req_ok)
        assert isinstance(res, Booking)
        assert res is booking_ok
        assert session_ok.nested_entered is True
        assert session_ok.committed is True
        assert sum("from idempotency_registry" in sql for sql in session_ok.executed_sql) == 2

        # Concurrent race with parameter mismatch on the winning key -> 422
        session_bad, customer_bad, req_bad, _, _ = _build_replay_fixture(
            reg_status=IdempotencyStatus.ACTIVE,
            with_booking=True,
            hash_override="e" * 64,
            simulate_concurrent_race=True,
        )
        with pytest.raises(IdempotencyConflictException) as exc_info:
            await create_booking_hold(session_bad, customer_bad.id, req_bad)
        assert exc_info.value.status_code == 422
        assert session_bad.rolled_back is True
        assert session_bad.committed is False






