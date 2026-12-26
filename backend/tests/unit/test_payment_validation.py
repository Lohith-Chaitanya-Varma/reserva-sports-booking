"""
Unit Tests for Payment Schemas, Strict Decimal Parsing, and Financial Validation.
Covers Scenarios 1 through 8 of Phase 2 Test Plan.
"""
from decimal import Decimal
import uuid
import pytest
from pydantic import ValidationError

from app.models.booking import Booking
from app.models.payment import Payment
from app.schemas.payment import WebhookPaymentData
from app.services.payment_exceptions import FinancialMismatchError
from app.services.payment_service import (
    validate_event_type_and_status,
    validate_financial_match,
)


class TestPaymentValidation:
    """Verifies strict decimal string parsing, float rejection, and financial matching."""

    def test_scenario_1_float_rejection(self):
        """Scenario 1: Passing native float in amount must fail Pydantic validation."""
        payload = {
            "payment_id": uuid.uuid4(),
            "booking_id": uuid.uuid4(),
            "amount": 125.50,  # Native float
            "currency": "USD",
            "status": "succeeded",
            "mock_provider_ref": "ch_mock_test1",
        }
        with pytest.raises(ValidationError) as exc_info:
            WebhookPaymentData(**payload)
        assert "Amount must be represented strictly as a decimal string" in str(exc_info.value)

    @pytest.mark.parametrize("invalid_amount", [
        "125.5",    # Only 1 decimal place
        "125.500",  # 3 decimal places
        "125",      # No decimal places
        "abc",      # Non-numeric
        "",         # Empty string
        "125,50",   # Comma separator
    ])
    def test_scenario_2_string_precision_rejection(self, invalid_amount):
        """Scenario 2: Amounts not formatted with exactly 2 decimal places must be rejected."""
        payload = {
            "payment_id": uuid.uuid4(),
            "booking_id": uuid.uuid4(),
            "amount": invalid_amount,
            "currency": "USD",
            "status": "succeeded",
            "mock_provider_ref": "ch_mock_test2",
        }
        with pytest.raises(ValidationError):
            WebhookPaymentData(**payload)

    def test_scenario_2_valid_decimal_string_accepted(self):
        """Scenario 2 (positive case): Valid 2-decimal string is accepted."""
        payload = {
            "payment_id": uuid.uuid4(),
            "booking_id": uuid.uuid4(),
            "amount": "125.50",
            "currency": "USD",
            "status": "succeeded",
            "mock_provider_ref": "ch_mock_test2_ok",
        }
        data = WebhookPaymentData(**payload)
        assert data.amount == "125.50"
        assert Decimal(data.amount) == Decimal("125.50")

    @pytest.mark.parametrize("non_positive_amount", [
        "0.00",
        "-50.00",
        "-0.01",
    ])
    def test_scenario_3_zero_or_negative_amount_rejected(self, non_positive_amount):
        """Scenario 3: Zero or negative amounts must fail validation."""
        payload = {
            "payment_id": uuid.uuid4(),
            "booking_id": uuid.uuid4(),
            "amount": non_positive_amount,
            "currency": "USD",
            "status": "succeeded",
            "mock_provider_ref": "ch_mock_test3",
        }
        with pytest.raises(ValidationError):
            WebhookPaymentData(**payload)

    @pytest.mark.parametrize("input_curr, expected", [
        ("usd", "USD"),
        ("UsD", "USD"),
        ("EUR", "EUR"),
        ("gbp", "GBP"),
    ])
    def test_scenario_4_currency_normalization(self, input_curr, expected):
        """Scenario 4: Valid 3-letter currency codes must be normalized to uppercase."""
        payload = {
            "payment_id": uuid.uuid4(),
            "booking_id": uuid.uuid4(),
            "amount": "125.50",
            "currency": input_curr,
            "status": "succeeded",
            "mock_provider_ref": "ch_mock_test4",
        }
        data = WebhookPaymentData(**payload)
        assert data.currency == expected

    @pytest.mark.parametrize("invalid_curr", [
        "US",     # 2 letters
        "US1",    # Alphanumeric
        "USDD",   # 4 letters
        "123",    # Digits
        "",       # Empty
    ])
    def test_scenario_5_invalid_currency_format_rejected(self, invalid_curr):
        """Scenario 5: Currency codes not strictly 3 alphabetic characters are rejected."""
        payload = {
            "payment_id": uuid.uuid4(),
            "booking_id": uuid.uuid4(),
            "amount": "125.50",
            "currency": invalid_curr,
            "status": "succeeded",
            "mock_provider_ref": "ch_mock_test5",
        }
        with pytest.raises(ValidationError):
            WebhookPaymentData(**payload)

    def test_scenario_6_financial_mismatch_amount(self):
        """Scenario 6: Amount deviation between payment record and webhook raises FinancialMismatchError."""
        payment_id = uuid.uuid4()
        booking_id = uuid.uuid4()
        payment = Payment(
            id=payment_id,
            booking_id=booking_id,
            amount=Decimal("120.00"),
            currency="USD",
            mock_provider_ref="ch_mock_orig",
        )
        booking = Booking(id=booking_id, customer_id=uuid.uuid4(), resource_id=uuid.uuid4())

        with pytest.raises(FinancialMismatchError) as exc_info:
            validate_financial_match(
                payment=payment,
                booking=booking,
                incoming_payment_id=payment_id,
                incoming_booking_id=booking_id,
                incoming_amount_str="125.00",  # Deviation
                incoming_currency_norm="USD",
                incoming_mock_provider_ref="ch_mock_orig",
            )
        assert "Amount mismatch" in str(exc_info.value)

    def test_scenario_6_financial_mismatch_currency(self):
        """Scenario 6b: Currency deviation raises FinancialMismatchError."""
        payment_id = uuid.uuid4()
        booking_id = uuid.uuid4()
        payment = Payment(
            id=payment_id,
            booking_id=booking_id,
            amount=Decimal("120.00"),
            currency="USD",
            mock_provider_ref="ch_mock_orig",
        )
        booking = Booking(id=booking_id, customer_id=uuid.uuid4(), resource_id=uuid.uuid4())

        with pytest.raises(FinancialMismatchError) as exc_info:
            validate_financial_match(
                payment=payment,
                booking=booking,
                incoming_payment_id=payment_id,
                incoming_booking_id=booking_id,
                incoming_amount_str="120.00",
                incoming_currency_norm="EUR",  # Deviation
                incoming_mock_provider_ref="ch_mock_orig",
            )
        assert "Currency mismatch" in str(exc_info.value)

    def test_scenario_7_identifier_mismatch(self):
        """Scenario 7: Payment ID or Booking ID mismatch raises FinancialMismatchError."""
        payment_id = uuid.uuid4()
        booking_id = uuid.uuid4()
        payment = Payment(
            id=payment_id,
            booking_id=booking_id,
            amount=Decimal("120.00"),
            currency="USD",
        )
        booking = Booking(id=booking_id, customer_id=uuid.uuid4(), resource_id=uuid.uuid4())

        # Payment ID mismatch
        with pytest.raises(FinancialMismatchError) as exc1:
            validate_financial_match(
                payment=payment,
                booking=booking,
                incoming_payment_id=uuid.uuid4(),  # Different ID
                incoming_booking_id=booking_id,
                incoming_amount_str="120.00",
                incoming_currency_norm="USD",
                incoming_mock_provider_ref="ch_mock_new",
            )
        assert "Payment ID mismatch" in str(exc1.value)

        # Booking ID mismatch
        with pytest.raises(FinancialMismatchError) as exc2:
            validate_financial_match(
                payment=payment,
                booking=booking,
                incoming_payment_id=payment_id,
                incoming_booking_id=uuid.uuid4(),  # Different ID
                incoming_amount_str="120.00",
                incoming_currency_norm="USD",
                incoming_mock_provider_ref="ch_mock_new",
            )
        assert "Booking ID mismatch" in str(exc2.value)

    def test_scenario_8_event_type_and_status_contradiction(self):
        """Scenario 8: Contradictory event_type and data.status combinations raise FinancialMismatchError."""
        with pytest.raises(FinancialMismatchError) as exc1:
            validate_event_type_and_status("payment.succeeded", "failed")
        assert "contradicts payload status" in str(exc1.value)

        with pytest.raises(FinancialMismatchError) as exc2:
            validate_event_type_and_status("payment.failed", "succeeded")
        assert "contradicts payload status" in str(exc2.value)

        with pytest.raises(FinancialMismatchError) as exc3:
            validate_event_type_and_status("unsupported.event", "succeeded")
        assert "Unsupported payment event type" in str(exc3.value)

        # Valid pairs must not raise
        validate_event_type_and_status("payment.succeeded", "succeeded")
        validate_event_type_and_status("payment.failed", "failed")
