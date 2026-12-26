"""
Unit Tests for Payment State Machine Guard adhering to Milestone 5 Blueprint.
Covers Scenario 9 of Phase 2 Test Plan.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid
import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import Range

from app.models.booking import Booking
from app.models.enums import BookingStatus, PaymentStatus, WebhookEventStatus
from app.models.payment import Payment, PaymentEvent
from app.services.payment_exceptions import InvalidPaymentStateTransitionException
from app.services.payment_service import (
    ALLOWED_PAYMENT_TRANSITIONS,
    execute_payment_transaction_b,
    transition_payment,
)


def create_test_payment(status: PaymentStatus) -> Payment:
    return Payment(
        id=uuid.uuid4(),
        booking_id=uuid.uuid4(),
        amount=Decimal("100.00"),
        currency="USD",
        status=status,
        idempotency_key=f"idemp_{uuid.uuid4().hex[:12]}",
    )


class TestPaymentStateMachine:
    """Verifies all allowed, rejected, and terminal payment state transitions."""

    def test_scenario_9_pending_valid_transitions(self):
        """PENDING may transition to SUCCEEDED, FAILED, or DISPUTED."""
        for target in (PaymentStatus.SUCCEEDED, PaymentStatus.FAILED, PaymentStatus.DISPUTED):
            p = create_test_payment(PaymentStatus.PENDING)
            transition_payment(p, target)
            assert p.status == target

    def test_scenario_9_succeeded_valid_transition(self):
        """SUCCEEDED may transition to DISPUTED or REFUND_REQUIRED."""
        for target in (PaymentStatus.DISPUTED, PaymentStatus.REFUND_REQUIRED):
            p = create_test_payment(PaymentStatus.SUCCEEDED)
            transition_payment(p, target)
            assert p.status == target

    def test_scenario_9_disputed_valid_transitions(self):
        """DISPUTED may transition to REFUND_REQUIRED or REFUNDED."""
        for target in (PaymentStatus.REFUND_REQUIRED, PaymentStatus.REFUNDED):
            p = create_test_payment(PaymentStatus.DISPUTED)
            transition_payment(p, target)
            assert p.status == target

    def test_scenario_9_refund_required_valid_transition(self):
        """REFUND_REQUIRED may transition to REFUNDED."""
        p = create_test_payment(PaymentStatus.REFUND_REQUIRED)
        transition_payment(p, PaymentStatus.REFUNDED)
        assert p.status == PaymentStatus.REFUNDED

    @pytest.mark.parametrize("terminal_status", [
        PaymentStatus.FAILED,
        PaymentStatus.REFUNDED,
    ])
    def test_scenario_9_terminal_states_prohibit_all_outgoing(self, terminal_status):
        """Terminal states FAILED and REFUNDED permit zero outgoing transitions."""
        for target in PaymentStatus:
            p = create_test_payment(terminal_status)
            with pytest.raises(InvalidPaymentStateTransitionException) as exc_info:
                transition_payment(p, target)
            assert exc_info.value.status_code == 409

    @pytest.mark.parametrize("disallowed_pair", [
        (PaymentStatus.PENDING, PaymentStatus.REFUND_REQUIRED),
        (PaymentStatus.PENDING, PaymentStatus.REFUNDED),
        (PaymentStatus.SUCCEEDED, PaymentStatus.FAILED),
        (PaymentStatus.SUCCEEDED, PaymentStatus.REFUNDED),
        (PaymentStatus.REFUND_REQUIRED, PaymentStatus.SUCCEEDED),
        (PaymentStatus.REFUND_REQUIRED, PaymentStatus.FAILED),
    ])
    def test_scenario_9_disallowed_transitions_rejected(self, disallowed_pair):
        """Disallowed transitions raise InvalidPaymentStateTransitionException."""
        src, target = disallowed_pair
        p = create_test_payment(src)
        with pytest.raises(InvalidPaymentStateTransitionException):
            transition_payment(p, target)


class _TxBScalarResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value

    def scalar_one(self):
        return self._value


class _FakeTxBSession:
    """Non-DB AsyncSession double for execute_payment_transaction_b validating lock order and atomicity."""

    def __init__(self, event: PaymentEvent, booking: Booking, payment: Payment, db_clock: datetime, fail_commit: bool = False):
        self._event = event
        self._booking = booking
        self._payment = payment
        self._db_clock = db_clock
        self._fail_commit = fail_commit
        self.executed_sql = []
        self.committed = False
        self.rolled_back = False
        self._in_tx = True

    def in_transaction(self) -> bool:
        return self._in_tx

    async def execute(self, stmt):
        sql = str(stmt.compile(dialect=postgresql.dialect())).lower()
        self.executed_sql.append(sql)
        if "clock_timestamp()" in sql:
            return _TxBScalarResult(self._db_clock)
        if "from payment_events" in sql:
            assert "for update" in sql
            return _TxBScalarResult(self._event)
        if "from bookings" in sql:
            assert "for update" in sql
            return _TxBScalarResult(self._booking)
        if "from payments" in sql:
            assert "for update" in sql
            assert any("from bookings" in prev and "for update" in prev for prev in self.executed_sql[:-1])
            return _TxBScalarResult(self._payment)
        raise AssertionError(f"Unexpected SQL in execute_payment_transaction_b: {sql}")

    async def commit(self):
        if self._fail_commit:
            raise RuntimeError("Simulated commit failure")
        self.committed = True
        self._in_tx = False

    async def rollback(self):
        self.rolled_back = True
        self._in_tx = False


class _DummySessionFactory:
    def __call__(self):
        raise AssertionError("Quarantine/recovery Transaction C should not run in valid Transaction B test.")


def _build_txb_context(
    *,
    booking_status: BookingStatus,
    payment_status: PaymentStatus,
    event_type: str,
    expires_offset: timedelta,
    event_status: WebhookEventStatus = WebhookEventStatus.CLAIMED,
    fail_commit: bool = False,
):
    db_clock = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
    worker_token = uuid.uuid4()
    booking_id = uuid.uuid4()
    payment_id = uuid.uuid4()
    event_id = uuid.uuid4()

    booking = Booking(
        id=booking_id,
        customer_id=uuid.uuid4(),
        resource_id=uuid.uuid4(),
        time_range=Range(db_clock + timedelta(hours=3), db_clock + timedelta(hours=4), bounds="[)"),
        status=booking_status,
        total_price=Decimal("100.00"),
        idempotency_key=f"bk-idem-{uuid.uuid4().hex[:8]}",
        request_hash="a" * 64,
        expires_at=db_clock + expires_offset,
    )
    payment = Payment(
        id=payment_id,
        booking_id=booking_id,
        amount=Decimal("100.00"),
        currency="USD",
        status=payment_status,
        idempotency_key=f"pay-idem-{uuid.uuid4().hex[:8]}",
    )
    data_status = "succeeded" if event_type == "payment.succeeded" else "failed"
    payload = {
        "event_id": f"evt_{uuid.uuid4().hex[:12]}",
        "type": event_type,
        "data": {
            "payment_id": str(payment_id),
            "booking_id": str(booking_id),
            "amount": "100.00",
            "currency": "USD",
            "status": data_status,
            "mock_provider_ref": f"ch_mock_{uuid.uuid4().hex[:10]}",
        },
    }
    event = PaymentEvent(
        id=event_id,
        payment_id=payment_id,
        provider_event_id=payload["event_id"],
        event_type=event_type,
        status=event_status,
        lease_token=worker_token if event_status == WebhookEventStatus.CLAIMED else None,
        processing_lease_until=db_clock + timedelta(seconds=120) if event_status == WebhookEventStatus.CLAIMED else None,
        payload=payload,
        payload_hash="b" * 64,
    )
    session = _FakeTxBSession(event, booking, payment, db_clock, fail_commit=fail_commit)
    return session, event, booking, payment, worker_token, payload


class TestCancelledBookingWebhookTransactionB:
    """Unit tests verifying Defect 3.4 cancelled-booking webhook handling and regression invariants."""

    @pytest.mark.anyio
    async def test_payment_succeeded_on_cancelled_booking_before_expiry_marks_disputed_and_processed(self):
        session, event, booking, payment, worker_token, payload = _build_txb_context(
            booking_status=BookingStatus.CANCELLED,
            payment_status=PaymentStatus.PENDING,
            event_type="payment.succeeded",
            expires_offset=timedelta(minutes=10),
        )

        res = await execute_payment_transaction_b(
            session, _DummySessionFactory(), event.id, worker_token, payload
        )
        assert res == {
            "status": "processed",
            "payment_status": "disputed",
            "booking_status": "cancelled",
        }
        assert booking.status == BookingStatus.CANCELLED
        assert booking.confirmed_at is None
        assert payment.status == PaymentStatus.DISPUTED
        assert event.status == WebhookEventStatus.PROCESSED
        assert event.lease_token is None
        assert event.processing_lease_until is None
        assert session.committed is True
        assert session.rolled_back is False
        # Strict lock order: bookings -> payments
        idx_book = next(i for i, s in enumerate(session.executed_sql) if "from bookings" in s)
        idx_pay = next(i for i, s in enumerate(session.executed_sql) if "from payments" in s)
        assert idx_book < idx_pay

    @pytest.mark.anyio
    @pytest.mark.parametrize("expires_offset", [timedelta(minutes=10), timedelta(minutes=-5)])
    async def test_payment_failed_on_cancelled_booking_marks_failed_and_processed(self, expires_offset):
        session, event, booking, payment, worker_token, payload = _build_txb_context(
            booking_status=BookingStatus.CANCELLED,
            payment_status=PaymentStatus.PENDING,
            event_type="payment.failed",
            expires_offset=expires_offset,
        )

        res = await execute_payment_transaction_b(
            session, _DummySessionFactory(), event.id, worker_token, payload
        )
        assert res == {
            "status": "processed",
            "payment_status": "failed",
            "booking_status": "cancelled",
        }
        assert booking.status == BookingStatus.CANCELLED
        assert payment.status == PaymentStatus.FAILED
        assert event.status == WebhookEventStatus.PROCESSED
        assert event.lease_token is None
        assert session.committed is True
        assert session.rolled_back is False

    @pytest.mark.anyio
    async def test_replay_processed_event_returns_already_processed_without_mutating(self):
        session, event, booking, payment, worker_token, payload = _build_txb_context(
            booking_status=BookingStatus.CANCELLED,
            payment_status=PaymentStatus.DISPUTED,
            event_type="payment.succeeded",
            expires_offset=timedelta(minutes=10),
            event_status=WebhookEventStatus.PROCESSED,
        )

        res = await execute_payment_transaction_b(
            session, _DummySessionFactory(), event.id, worker_token, payload
        )
        assert res == {"status": "already_processed"}
        assert booking.status == BookingStatus.CANCELLED
        assert payment.status == PaymentStatus.DISPUTED
        assert session.committed is True
        assert len(session.executed_sql) == 1

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        "initial_payment_status",
        [PaymentStatus.DISPUTED, PaymentStatus.REFUND_REQUIRED, PaymentStatus.REFUNDED, PaymentStatus.FAILED],
    )
    async def test_payment_succeeded_on_cancelled_booking_disallowed_transition_safe_no_op(
        self, initial_payment_status
    ):
        session, event, booking, payment, worker_token, payload = _build_txb_context(
            booking_status=BookingStatus.CANCELLED,
            payment_status=initial_payment_status,
            event_type="payment.succeeded",
            expires_offset=timedelta(minutes=10),
        )

        res = await execute_payment_transaction_b(
            session, _DummySessionFactory(), event.id, worker_token, payload
        )
        assert res == {
            "status": "processed",
            "payment_status": initial_payment_status.value,
            "booking_status": "cancelled",
        }
        assert booking.status == BookingStatus.CANCELLED
        assert payment.status == initial_payment_status
        assert event.status == WebhookEventStatus.PROCESSED
        assert event.lease_token is None
        assert session.committed is True

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        "initial_payment_status",
        [PaymentStatus.SUCCEEDED, PaymentStatus.DISPUTED, PaymentStatus.REFUND_REQUIRED, PaymentStatus.REFUNDED, PaymentStatus.FAILED],
    )
    async def test_payment_failed_on_cancelled_booking_disallowed_transition_safe_no_op(
        self, initial_payment_status
    ):
        session, event, booking, payment, worker_token, payload = _build_txb_context(
            booking_status=BookingStatus.CANCELLED,
            payment_status=initial_payment_status,
            event_type="payment.failed",
            expires_offset=timedelta(minutes=10),
        )

        res = await execute_payment_transaction_b(
            session, _DummySessionFactory(), event.id, worker_token, payload
        )
        assert res == {
            "status": "processed",
            "payment_status": initial_payment_status.value,
            "booking_status": "cancelled",
        }
        assert booking.status == BookingStatus.CANCELLED
        assert payment.status == initial_payment_status
        assert event.status == WebhookEventStatus.PROCESSED
        assert event.lease_token is None
        assert session.committed is True

    @pytest.mark.anyio
    async def test_cancelled_booking_webhook_failure_rolls_back_transaction(self):
        session, event, booking, payment, worker_token, payload = _build_txb_context(
            booking_status=BookingStatus.CANCELLED,
            payment_status=PaymentStatus.PENDING,
            event_type="payment.succeeded",
            expires_offset=timedelta(minutes=10),
            fail_commit=True,
        )

        with pytest.raises(RuntimeError, match="Simulated commit failure"):
            await execute_payment_transaction_b(
                session, _DummySessionFactory(), event.id, worker_token, payload
            )

        assert session.committed is False
        assert session.rolled_back is True

    @pytest.mark.anyio
    async def test_expired_booking_webhook_behavior_preserved(self):
        session, event, booking, payment, worker_token, payload = _build_txb_context(
            booking_status=BookingStatus.PENDING_PAYMENT,
            payment_status=PaymentStatus.PENDING,
            event_type="payment.succeeded",
            expires_offset=timedelta(minutes=-2),
        )

        res = await execute_payment_transaction_b(
            session, _DummySessionFactory(), event.id, worker_token, payload
        )
        assert res == {
            "status": "processed",
            "payment_status": "disputed",
            "booking_status": "expired",
        }
        assert booking.status == BookingStatus.EXPIRED
        assert payment.status == PaymentStatus.DISPUTED
        assert event.status == WebhookEventStatus.PROCESSED
        assert session.committed is True

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        "event_type,expected_pay,expected_book",
        [
            ("payment.succeeded", "succeeded", "confirmed"),
            ("payment.failed", "failed", "payment_failed"),
        ],
    )
    async def test_active_booking_normal_payment_webhook_flows_preserved(
        self, event_type, expected_pay, expected_book
    ):
        session, event, booking, payment, worker_token, payload = _build_txb_context(
            booking_status=BookingStatus.PENDING_PAYMENT,
            payment_status=PaymentStatus.PENDING,
            event_type=event_type,
            expires_offset=timedelta(minutes=10),
        )

        res = await execute_payment_transaction_b(
            session, _DummySessionFactory(), event.id, worker_token, payload
        )
        assert res == {
            "status": "processed",
            "payment_status": expected_pay,
            "booking_status": expected_book,
        }
        assert event.status == WebhookEventStatus.PROCESSED
        assert payment.processed_at is not None
        assert session.committed is True

