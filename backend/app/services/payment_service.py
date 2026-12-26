"""
Core Payment Service adhering to RESERVA Milestone 5 Blueprint.
Manages:
- Payment initiation workflow and idempotency
- Canonical payment state machine transitions
- Strict financial parameter validation
- Transaction B execution with isolated quarantine
- Transaction C recovery execution with lease fencing
"""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import logging
from typing import Any, Optional
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.exceptions import (
    ConflictException,
    EntityNotFoundException,
    ForbiddenException,
    InvalidStateTransitionException,
)
from app.models.booking import Booking
from app.models.enums import BookingStatus, PaymentStatus, WebhookEventStatus
from app.models.payment import Payment, PaymentEvent
from app.models.user import User
from app.services.booking_service import transition_booking
from app.services.payment_exceptions import (
    FencedWorkerException,
    FinancialMismatchError,
    InvalidPaymentStateTransitionException,
)

logger = logging.getLogger(__name__)


ALLOWED_PAYMENT_TRANSITIONS: dict[PaymentStatus, set[PaymentStatus]] = {
    PaymentStatus.PENDING: {
        PaymentStatus.SUCCEEDED,
        PaymentStatus.FAILED,
        PaymentStatus.DISPUTED,
    },
    PaymentStatus.SUCCEEDED: {
        PaymentStatus.DISPUTED,
        PaymentStatus.REFUND_REQUIRED,
    },
    PaymentStatus.DISPUTED: {
        PaymentStatus.REFUND_REQUIRED,
        PaymentStatus.REFUNDED,
    },
    PaymentStatus.REFUND_REQUIRED: {
        PaymentStatus.REFUNDED,
    },
    PaymentStatus.FAILED: set(),       # Terminal state
    PaymentStatus.REFUNDED: set(),     # Terminal state
}


def transition_payment(payment: Payment, to_status: PaymentStatus) -> None:
    """
    Enforces canonical payment state machine transitions.
    Terminal states permit no outgoing transitions.
    Raises InvalidPaymentStateTransitionException if transition is forbidden.
    """
    allowed = ALLOWED_PAYMENT_TRANSITIONS.get(payment.status, set())
    if to_status not in allowed:
        raise InvalidPaymentStateTransitionException(
            current_status=payment.status.value,
            requested_status=to_status.value,
            payment_id=payment.id,
        )
    payment.status = to_status


def validate_event_type_and_status(event_type: str, payload_status: str) -> None:
    """
    Validates semantic consistency between event_type and data.status:
    - 'payment.succeeded' requires payload_status == 'succeeded'
    - 'payment.failed' requires payload_status == 'failed'
    Raises FinancialMismatchError if contradictory.
    """
    if event_type == "payment.succeeded" and payload_status != "succeeded":
        raise FinancialMismatchError(
            f"Event type '{event_type}' contradicts payload status '{payload_status}'."
        )
    if event_type == "payment.failed" and payload_status != "failed":
        raise FinancialMismatchError(
            f"Event type '{event_type}' contradicts payload status '{payload_status}'."
        )
    if event_type not in ("payment.succeeded", "payment.failed"):
        raise FinancialMismatchError(f"Unsupported payment event type: '{event_type}'.")


def validate_financial_match(
    payment: Payment,
    booking: Booking,
    incoming_payment_id: uuid.UUID,
    incoming_booking_id: uuid.UUID,
    incoming_amount_str: str,
    incoming_currency_norm: str,
    incoming_mock_provider_ref: str,
) -> None:
    """
    Validates exact financial parameters and entity linkage:
    1. incoming_payment_id == payment.id
    2. incoming_booking_id == payment.booking_id == booking.id
    3. Decimal(incoming_amount_str) == payment.amount
    4. incoming_currency_norm == payment.currency
    5. payment.mock_provider_ref is None or matches incoming_mock_provider_ref
    Raises FinancialMismatchError on discrepancy.
    """
    if incoming_payment_id != payment.id:
        raise FinancialMismatchError(
            f"Payment ID mismatch: expected {payment.id}, received {incoming_payment_id}."
        )
    if incoming_booking_id != payment.booking_id or incoming_booking_id != booking.id:
        raise FinancialMismatchError(
            f"Booking ID mismatch: stored payment.booking_id={payment.booking_id}, booking.id={booking.id}, incoming={incoming_booking_id}."
        )
    incoming_decimal = Decimal(incoming_amount_str)
    if incoming_decimal != payment.amount:
        raise FinancialMismatchError(
            f"Amount mismatch: stored {payment.amount}, received {incoming_decimal}."
        )
    if incoming_currency_norm != payment.currency:
        raise FinancialMismatchError(
            f"Currency mismatch: stored '{payment.currency}', received '{incoming_currency_norm}'."
        )
    if payment.mock_provider_ref is not None and payment.mock_provider_ref != incoming_mock_provider_ref:
        raise FinancialMismatchError(
            f"Provider reference mismatch: stored '{payment.mock_provider_ref}', received '{incoming_mock_provider_ref}'."
        )


async def initiate_payment(
    db: AsyncSession,
    booking_id: uuid.UUID,
    customer_id: uuid.UUID,
) -> tuple[Payment, bool]:
    """
    Executes payment initiation workflow with explicit transaction ownership.
    Locks booking row FOR UPDATE, evaluates expiration via database clock,
    handles concurrent replays idempotently, and persists EXPIRED states before raising.
    Returns (payment, was_created).
    """
    try:
        # 0. Acquire shared lock on customer account BEFORE locking Booking
        #    (strict global lock order: users -> bookings -> payments)
        customer = (
            await db.execute(
                select(User)
                .where(User.id == customer_id)
                .with_for_update(read=True)
            )
        ).scalar_one_or_none()
        if not customer or not customer.is_active:
            raise ForbiddenException("User account is inactive or unavailable for payment initiation.")

        # 1. Lock booking row (triggers AsyncSession autobegin)
        stmt = (
            select(Booking)
            .where(Booking.id == booking_id)
            .with_for_update()
        )
        booking = (await db.execute(stmt)).scalar_one_or_none()
        if not booking:
            raise EntityNotFoundException("Booking", booking_id)

        # 2. Authorization check
        if booking.customer_id != customer_id:
            raise ForbiddenException("You do not have permission to pay for this booking.")

        # 3. Terminal or non-payable status check
        if booking.status in (
            BookingStatus.CONFIRMED,
            BookingStatus.PAYMENT_FAILED,
            BookingStatus.CANCELLED,
            BookingStatus.EXPIRED,
        ):
            raise InvalidStateTransitionException(
                current_status=booking.status.value,
                requested_status="pending_payment",
            )

        # 4. Check authoritative database engine clock
        db_clock = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        is_expired = booking.expires_at is not None and booking.expires_at <= db_clock

        # BRANCH A: Expired booking (hold or pending_payment timed out)
        if is_expired:
            transition_booking(booking, BookingStatus.EXPIRED)
            booking.updated_at = db_clock
            # Commit immediately to PostgreSQL to durably free the GiST exclusion slot
            await db.commit()
            raise ConflictException("Payment session has expired. A new booking is required.")

        # BRANCH B: Active PENDING_PAYMENT (idempotent replay)
        if booking.status == BookingStatus.PENDING_PAYMENT:
            stmt_payment = select(Payment).where(Payment.booking_id == booking_id)
            payment = (await db.execute(stmt_payment)).scalar_one_or_none()
            if not payment:
                await db.rollback()
                raise ConflictException("Booking in PENDING_PAYMENT state missing associated payment record.")
            await db.commit()  # Commit read transaction
            return payment, False

        # BRANCH C: Active PENDING_HOLD (create payment)
        if booking.status == BookingStatus.PENDING_HOLD:
            transition_booking(booking, BookingStatus.PENDING_PAYMENT)
            # Authoritative expires_at is preserved
            idempotency_key = hashlib.sha256(
                f"{booking.id}:{customer_id}:{booking.created_at.isoformat()}".encode("utf-8")
            ).hexdigest()

            new_payment = Payment(
                id=uuid.uuid4(),
                booking_id=booking.id,
                amount=booking.total_price,
                currency="USD",
                status=PaymentStatus.PENDING,
                idempotency_key=idempotency_key,
                created_at=db_clock,
                updated_at=db_clock,
            )
            db.add(new_payment)
            booking.updated_at = db_clock
            await db.commit()  # Atomic business commit
            return new_payment, True

    except Exception:
        if db.in_transaction():
            await db.rollback()
        raise


async def execute_quarantine_transaction(
    session_factory: async_sessionmaker[AsyncSession],
    event_id: uuid.UUID,
    worker_token: uuid.UUID,
    error_message: str,
) -> bool:
    """
    Executes an isolated, durable quarantine update on payment_events.
    Runs after Transaction B rolls back, ensuring zero business mutations survive.
    Fenced by lease_token so a stale worker cannot quarantine a reclaimed event.
    Returns True if event was updated, False if fenced out.
    """
    async with session_factory() as db:
        async with db.begin():
            stmt = (
                update(PaymentEvent)
                .where(
                    PaymentEvent.id == event_id,
                    PaymentEvent.lease_token == worker_token,
                )
                .values(
                    status=WebhookEventStatus.INVALID_PAYLOAD,
                    error_message=error_message,
                    lease_token=None,
                    processing_lease_until=None,
                    next_retry_at=None,
                    last_attempt_at=func.clock_timestamp(),
                )
            )
            result = await db.execute(stmt)
            return result.rowcount == 1


async def execute_recovery_transaction_c(
    session_factory: async_sessionmaker[AsyncSession],
    event_id: uuid.UUID,
    worker_token: uuid.UUID,
    failure_status: WebhookEventStatus,
    error_message: str,
    attempts: int,
    next_retry_at: Optional[datetime],
) -> bool:
    """
    Executes Transaction C in an isolated session:
    UPDATE payment_events
    SET status = :failure_status,
        error_message = :error_message,
        attempts = :attempts,
        next_retry_at = :next_retry_at,
        lease_token = NULL,
        processing_lease_until = NULL,
        updated_at = clock_timestamp()
    WHERE id = :event_id
      AND lease_token = :worker_token;
    Returns True if rowcount == 1, False if worker was fenced out.
    """
    async with session_factory() as db:
        async with db.begin():
            stmt = (
                update(PaymentEvent)
                .where(
                    PaymentEvent.id == event_id,
                    PaymentEvent.lease_token == worker_token,
                )
                .values(
                    status=failure_status,
                    error_message=error_message,
                    attempts=attempts,
                    next_retry_at=next_retry_at,
                    lease_token=None,
                    processing_lease_until=None,
                    last_attempt_at=func.clock_timestamp(),
                )
            )
            result = await db.execute(stmt)
            return result.rowcount == 1


async def execute_payment_transaction_b(
    db: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    event_id: uuid.UUID,
    worker_token: uuid.UUID,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """
    Executes Transaction B within caller's session:
    1. Locks payment_events row FOR UPDATE.
    2. Explicitly ends transaction and returns if event is already PROCESSED.
    3. Asserts dual lease: lease_token == worker_token AND processing_lease_until > clock_timestamp().
    4. Validates event_type and status consistency; quarantines on contradiction.
    5. Locks bookings row FOR UPDATE.
    6. Locks payments row FOR UPDATE (by payment_id).
    7. Records missing dependencies as UNRESOLVED via isolated Transaction C.
    8. Validates financial parameters; quarantines on mismatch.
    9. Mutates booking and payment states (handling expiration race conditions).
    10. Marks event PROCESSED and commits atomically.
    """
    try:
        # Step 1: Lock event row
        stmt_event = (
            select(PaymentEvent)
            .where(PaymentEvent.id == event_id)
            .with_for_update()
        )
        event = (await db.execute(stmt_event)).scalar_one_or_none()
        if not event:
            await db.rollback()
            return {"status": "event_not_found"}

        # Step 2: Idempotency check for already processed events
        if event.status == WebhookEventStatus.PROCESSED:
            # Explicitly end the read transaction before returning
            await db.commit()
            return {"status": "already_processed"}

        # Step 3: Dual lease fencing check
        db_clock = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        is_lease_valid = (
            event.lease_token == worker_token
            and event.processing_lease_until is not None
            and event.processing_lease_until > db_clock
        )
        if not is_lease_valid:
            await db.rollback()
            raise FencedWorkerException("Worker lease token mismatch or lease expired.")

        # Step 4: Semantic event_type and data.status consistency
        event_type = payload.get("type", "")
        data = payload.get("data", {})
        payload_status = data.get("status", "")
        try:
            validate_event_type_and_status(event_type, payload_status)
        except FinancialMismatchError as exc:
            await db.rollback()
            await execute_quarantine_transaction(session_factory, event_id, worker_token, str(exc))
            return {"status": "invalid_payload", "reason": str(exc)}

        # Update event status to PROCESSING
        event.status = WebhookEventStatus.PROCESSING

        # Parse target IDs from payload
        try:
            incoming_payment_id = uuid.UUID(data.get("payment_id"))
            incoming_booking_id = uuid.UUID(data.get("booking_id"))
        except (ValueError, TypeError) as exc:
            await db.rollback()
            err_msg = f"Malformed UUID in payload: {exc}"
            await execute_quarantine_transaction(session_factory, event_id, worker_token, err_msg)
            return {"status": "invalid_payload", "reason": err_msg}

        # Step 5 & 6: Lock bookings and payments in strict global order
        stmt_booking = (
            select(Booking)
            .where(Booking.id == incoming_booking_id)
            .with_for_update()
        )
        booking = (await db.execute(stmt_booking)).scalar_one_or_none()

        stmt_payment = (
            select(Payment)
            .where(Payment.id == incoming_payment_id)
            .with_for_update()
        )
        payment = (await db.execute(stmt_payment)).scalar_one_or_none()

        # Step 7: Missing dependency handling
        if not booking or not payment:
            missing_target = "booking" if not booking else "payment"
            await db.rollback()
            err_msg = f"Missing dependency: {missing_target}"
            # Durably record UNRESOLVED via isolated Transaction C with exponential backoff
            await execute_recovery_transaction_c(
                session_factory=session_factory,
                event_id=event_id,
                worker_token=worker_token,
                failure_status=WebhookEventStatus.UNRESOLVED,
                error_message=err_msg,
                attempts=event.attempts,
                next_retry_at=datetime.now(timezone.utc),
            )
            return {"status": "missing_dependency", "target": missing_target}

        # Step 8: Financial and reference validation
        incoming_amount_str = str(data.get("amount", ""))
        incoming_currency_norm = str(data.get("currency", "")).upper()
        incoming_mock_provider_ref = str(data.get("mock_provider_ref", ""))
        try:
            validate_financial_match(
                payment=payment,
                booking=booking,
                incoming_payment_id=incoming_payment_id,
                incoming_booking_id=incoming_booking_id,
                incoming_amount_str=incoming_amount_str,
                incoming_currency_norm=incoming_currency_norm,
                incoming_mock_provider_ref=incoming_mock_provider_ref,
            )
        except FinancialMismatchError as exc:
            await db.rollback()
            await execute_quarantine_transaction(session_factory, event_id, worker_token, str(exc))
            return {"status": "invalid_payload", "reason": str(exc)}

        # Record mock provider reference if not already set
        if payment.mock_provider_ref is None:
            payment.mock_provider_ref = incoming_mock_provider_ref

        # Step 9: Evaluate cancelled booking, expiration race, or active state transitions
        if booking.status == BookingStatus.CANCELLED:
            # Booking was already cancelled (including before original expires_at): never reactivate
            target_status = PaymentStatus.DISPUTED if event_type == "payment.succeeded" else PaymentStatus.FAILED
            if target_status in ALLOWED_PAYMENT_TRANSITIONS.get(payment.status, set()):
                transition_payment(payment, target_status)
                payment.updated_at = db_clock
            else:
                logger.warning(
                    "Skipping %s transition for CANCELLED booking %s: payment %s already in status '%s'.",
                    target_status.value,
                    booking.id,
                    payment.id,
                    payment.status.value,
                )
        else:
            is_booking_expired = (
                booking.expires_at is not None
                and booking.expires_at <= db_clock
            )

            if is_booking_expired:
                # Booking hold or checkout expired
                if booking.status in (BookingStatus.PENDING_HOLD, BookingStatus.PENDING_PAYMENT):
                    transition_booking(booking, BookingStatus.EXPIRED)
                    booking.updated_at = db_clock

                if event_type == "payment.succeeded":
                    # Late payment capture: booking expired, payment disputed for refund
                    transition_payment(payment, PaymentStatus.DISPUTED)
                    payment.updated_at = db_clock
                else:
                    transition_payment(payment, PaymentStatus.FAILED)
                    payment.updated_at = db_clock
            else:
                # Booking active
                if event_type == "payment.succeeded":
                    transition_payment(payment, PaymentStatus.SUCCEEDED)
                    transition_booking(booking, BookingStatus.CONFIRMED)
                    payment.processed_at = db_clock
                    payment.updated_at = db_clock
                else:
                    transition_payment(payment, PaymentStatus.FAILED)
                    transition_booking(booking, BookingStatus.PAYMENT_FAILED)
                    payment.processed_at = db_clock
                    payment.updated_at = db_clock

        # Step 10: Finalize event record and commit
        event.status = WebhookEventStatus.PROCESSED
        event.payment_id = payment.id
        event.processed_at = db_clock
        event.lease_token = None
        event.processing_lease_until = None
        event.last_attempt_at = db_clock

        await db.commit()
        return {
            "status": "processed",
            "payment_status": payment.status.value,
            "booking_status": booking.status.value,
        }

    except Exception:
        if db.in_transaction():
            await db.rollback()
        raise
