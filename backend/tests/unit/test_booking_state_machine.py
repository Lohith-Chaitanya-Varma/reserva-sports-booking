"""
Unit Tests for Booking State Machine Guard adhering to RESERVA v2.11 Section 8.
"""
import uuid
from datetime import datetime, timezone
import pytest

from app.core.exceptions import InvalidStateTransitionException
from app.models.booking import Booking
from app.models.enums import BookingStatus
from app.services.booking_service import ALLOWED_TRANSITIONS, transition_booking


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

