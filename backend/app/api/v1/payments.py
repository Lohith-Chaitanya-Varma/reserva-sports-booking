"""
Payment API Router adhering to RESERVA Milestone 5 Blueprint and Architecture v2.11.
Provides payment checkout initiation, webhook ingestion, tenant-isolated inquiry,
and dev/test simulation endpoints.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any, Dict, Optional
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, get_db, require_role
from app.core.config import settings
from app.core.exceptions import (
    ConflictException,
    EntityNotFoundException,
    ForbiddenException,
    ReservaException,
)
from app.db.session import async_session_factory
from app.models.booking import Booking
from app.models.enums import BookingStatus, PaymentStatus, UserRole, WebhookEventStatus
from app.models.facility import Facility
from app.models.payment import Payment, PaymentEvent
from app.models.resource import Resource
from app.models.user import User
from app.schemas.payment import (
    PaymentInitiateRequest,
    PaymentInitiateResponse,
    PaymentResponse,
    PaymentSimulateRequest,
    PaymentSimulateResponse,
    WebhookIngestResponse,
)
from app.services.mock_gateway_service import (
    generate_mock_webhook_payload,
    sign_webhook_payload,
    verify_webhook_signature,
)
from app.services.payment_exceptions import (
    FinancialMismatchError,
    HMACSignatureVerificationError,
    InvalidPaymentStateTransitionException,
)
from app.services.payment_service import (
    execute_payment_transaction_b,
    initiate_payment,
)

router = APIRouter(tags=["Payments"])


# =============================================================================
# Helper: Core Webhook Ingestion Engine (Transaction A + Transaction B)
# =============================================================================
async def process_webhook_payload(
    raw_body: bytes,
    sig_header: Optional[str],
) -> WebhookIngestResponse:
    """
    Executes the unified two-phase webhook ingestion pipeline:
    1. Pre-database HMAC signature and 300s timestamp tolerance verification.
    2. Envelope parsing and raw SHA-256 fingerprinting.
    3. Transaction A: Claiming, unified deduplication, and concurrent insertion race recovery.
    4. Transaction B: Fenced business mutations and financial ledger verification.
    """
    # -------------------------------------------------------------------------
    # Step 1: Pre-Database Cryptographic Verification
    # -------------------------------------------------------------------------
    verify_webhook_signature(
        raw_body=raw_body,
        header_val=sig_header or "",
        secret=settings.PAYMENT_WEBHOOK_SECRET,
        tolerance_seconds=300,
    )

    # -------------------------------------------------------------------------
    # Step 2: Envelope Parsing & Validation
    # -------------------------------------------------------------------------
    try:
        payload_dict = json.loads(raw_body.decode("utf-8"))
        if not isinstance(payload_dict, dict):
            raise ValueError("Payload must be a JSON object.")
    except Exception as exc:
        raise ReservaException(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_type="https://reserva.internal/errors/invalid-payload",
            title="Malformed JSON Payload",
            message=f"Request body is not valid JSON: {exc}",
        )

    event_id_raw = payload_dict.get("event_id")
    if not event_id_raw or not isinstance(event_id_raw, str) or not event_id_raw.strip():
        raise ReservaException(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_type="https://reserva.internal/errors/missing-event-identifier",
            title="Missing Event Identifier",
            message="Top-level webhook envelope missing required 'event_id'.",
        )

    provider_event_id = event_id_raw.strip()
    payload_hash = hashlib.sha256(raw_body).hexdigest()

    # Determine event type validity
    raw_event_type = payload_dict.get("type")
    is_invalid_event_type = raw_event_type not in ("payment.succeeded", "payment.failed")
    safe_event_type = str(raw_event_type or "unknown")[:100]
    invalid_event_error = (
        f"Missing or unsupported event type: '{raw_event_type}'"
        if is_invalid_event_type else None
    )

    # -------------------------------------------------------------------------
    # Step 3: Transaction A — Claim, Deduplicate & Race Recovery
    # -------------------------------------------------------------------------
    worker_token = uuid.uuid4()
    event_id = uuid.uuid4()
    should_execute_tx_b = False

    async with async_session_factory() as session_a:
        try:
            stmt = (
                select(PaymentEvent)
                .where(PaymentEvent.provider_event_id == provider_event_id)
                .with_for_update()
            )
            existing_event = (await session_a.execute(stmt)).scalar_one_or_none()

            if existing_event is None:
                # ---------------------------------------------------------
                # Branch A1: New Identifiable Event
                # ---------------------------------------------------------
                if is_invalid_event_type:
                    # Malformed type: Persist directly as INVALID_PAYLOAD with no lease
                    invalid_event = PaymentEvent(
                        id=event_id,
                        payment_id=None,
                        provider_event_id=provider_event_id,
                        event_type=safe_event_type,
                        status=WebhookEventStatus.INVALID_PAYLOAD,
                        lease_token=None,
                        processing_lease_until=None,
                        attempts=1,
                        max_attempts=5,
                        error_message=invalid_event_error,
                        payload=payload_dict,
                        payload_hash=payload_hash,
                        claimed_at=func.clock_timestamp(),
                        last_attempt_at=func.clock_timestamp(),
                    )
                    session_a.add(invalid_event)
                    should_execute_tx_b = False
                else:
                    # Valid event: Persist as CLAIMED under worker lease
                    target_payment_id = None
                    data_part = payload_dict.get("data", {})
                    if isinstance(data_part, dict) and "payment_id" in data_part:
                        try:
                            target_payment_id = uuid.UUID(str(data_part["payment_id"]))
                        except Exception:
                            pass

                    new_event = PaymentEvent(
                        id=event_id,
                        payment_id=target_payment_id,
                        provider_event_id=provider_event_id,
                        event_type=safe_event_type,
                        status=WebhookEventStatus.CLAIMED,
                        lease_token=worker_token,
                        processing_lease_until=func.clock_timestamp() + timedelta(seconds=120),
                        attempts=1,
                        max_attempts=5,
                        payload=payload_dict,
                        payload_hash=payload_hash,
                        claimed_at=func.clock_timestamp(),
                        last_attempt_at=func.clock_timestamp(),
                    )
                    session_a.add(new_event)
                    should_execute_tx_b = True
                await session_a.commit()
            else:
                # ---------------------------------------------------------
                # Branch A2: Existing Event (Unified Deduplication)
                # ---------------------------------------------------------
                # Pre-extract attributes before any rollback to avoid expired attribute reload
                existing_id = existing_event.id
                existing_status = existing_event.status
                existing_hash = existing_event.payload_hash
                existing_lease_until = existing_event.processing_lease_until
                existing_attempts = existing_event.attempts
                existing_max_attempts = existing_event.max_attempts
                existing_next_retry = existing_event.next_retry_at

                # 1. Collision Attack Detection
                if payload_hash != existing_hash:
                    await session_a.rollback()
                    raise ReservaException(
                        status_code=status.HTTP_409_CONFLICT,
                        error_type="https://reserva.internal/errors/event-id-collision",
                        title="Event Collision Detected",
                        message=f"provider_event_id '{provider_event_id}' was already received with a different payload hash.",
                    )

                # 2. Terminal States (PROCESSED, DEAD_LETTER, INVALID_PAYLOAD)
                if existing_status in (
                    WebhookEventStatus.PROCESSED,
                    WebhookEventStatus.DEAD_LETTER,
                    WebhookEventStatus.INVALID_PAYLOAD,
                ):
                    await session_a.rollback()
                    return WebhookIngestResponse(
                        status="already_processed",
                        event_id=str(existing_id),
                    )

                # 3. Active Lease vs. Expired Lease
                db_clock = (await session_a.execute(select(func.clock_timestamp()))).scalar_one()
                if existing_status in (WebhookEventStatus.CLAIMED, WebhookEventStatus.PROCESSING):
                    if existing_lease_until is not None and existing_lease_until > db_clock:
                        await session_a.rollback()
                        return WebhookIngestResponse(status="processing_in_progress", event_id=str(existing_id))
                    else:
                        # Expired lease
                        if existing_attempts < existing_max_attempts:
                            event_id = existing_id
                            existing_event.status = WebhookEventStatus.CLAIMED
                            existing_event.lease_token = worker_token
                            existing_event.processing_lease_until = db_clock + timedelta(seconds=120)
                            existing_event.attempts += 1
                            existing_event.last_attempt_at = db_clock
                            existing_event.claimed_at = db_clock
                            should_execute_tx_b = True
                            await session_a.commit()
                        else:
                            await session_a.rollback()
                            return WebhookIngestResponse(status="dead_letter", event_id=str(existing_id))

                # 4. Retry Backoff States (FAILED_RETRYABLE, UNRESOLVED)
                elif existing_status in (WebhookEventStatus.FAILED_RETRYABLE, WebhookEventStatus.UNRESOLVED):
                    if existing_next_retry is not None and existing_next_retry > db_clock:
                        # In backoff window: strictly preserve timer, do not increment attempts, do not acquire lease
                        await session_a.rollback()
                        return WebhookIngestResponse(
                            status="retry_scheduled",
                            event_id=str(existing_id),
                            next_retry_at=existing_next_retry.isoformat(),
                            attempts=existing_attempts,
                        )
                    else:
                        # Backoff elapsed
                        if existing_attempts < existing_max_attempts:
                            event_id = existing_id
                            existing_event.status = WebhookEventStatus.CLAIMED
                            existing_event.lease_token = worker_token
                            existing_event.processing_lease_until = db_clock + timedelta(seconds=120)
                            existing_event.attempts += 1
                            existing_event.last_attempt_at = db_clock
                            existing_event.claimed_at = db_clock
                            should_execute_tx_b = True
                            await session_a.commit()
                        else:
                            await session_a.rollback()
                            return WebhookIngestResponse(status="dead_letter", event_id=str(existing_id))
                else:
                    await session_a.rollback()
                    return WebhookIngestResponse(status="already_processed", event_id=str(existing_id))

        except IntegrityError as exc:
            if session_a.in_transaction():
                await session_a.rollback()
            # Check specific uniqueness constraint on provider_event_id
            is_provider_event_id_conflict = (
                "uq_payment_events_provider_event_id" in str(exc)
                or (hasattr(exc, "orig") and "uq_payment_events_provider_event_id" in str(exc.orig))
            )
            if not is_provider_event_id_conflict:
                # Unrelated integrity error -> RE-RAISE immediately
                raise exc

            # -----------------------------------------------------------------
            # CONCURRENT INSERTION RACE RECOVERY
            # -----------------------------------------------------------------
            # Open fresh independent session to inspect the winning event
            async with async_session_factory() as recovery_session:
                stmt = select(PaymentEvent).where(PaymentEvent.provider_event_id == provider_event_id)
                winning_event = (await recovery_session.execute(stmt)).scalar_one_or_none()
                if not winning_event:
                    raise exc

                win_id = winning_event.id
                win_status = winning_event.status
                win_hash = winning_event.payload_hash
                win_next_retry = winning_event.next_retry_at
                win_attempts = winning_event.attempts

                # 1. Compare payload_hash
                if payload_hash != win_hash:
                    raise ReservaException(
                        status_code=status.HTTP_409_CONFLICT,
                        error_type="https://reserva.internal/errors/event-id-collision",
                        title="Event Collision Detected",
                        message=f"provider_event_id '{provider_event_id}' was already received with a different payload hash.",
                    )

                # 2. Identical duplicate: Return winning worker's status without mutating state
                if win_status == WebhookEventStatus.INVALID_PAYLOAD:
                    return WebhookIngestResponse(status="already_processed", event_id=str(win_id))
                elif win_status in (WebhookEventStatus.CLAIMED, WebhookEventStatus.PROCESSING):
                    return WebhookIngestResponse(status="processing_in_progress", event_id=str(win_id))
                elif win_status == WebhookEventStatus.PROCESSED:
                    return WebhookIngestResponse(status="already_processed", event_id=str(win_id))
                elif win_status in (WebhookEventStatus.FAILED_RETRYABLE, WebhookEventStatus.UNRESOLVED):
                    return WebhookIngestResponse(
                        status="retry_scheduled",
                        event_id=str(win_id),
                        next_retry_at=win_next_retry.isoformat() if win_next_retry else None,
                        attempts=win_attempts,
                    )
                else:
                    return WebhookIngestResponse(status="already_processed", event_id=str(win_id))
        except Exception:
            if session_a.in_transaction():
                await session_a.rollback()
            raise

    # Fast-path error response for newly persisted invalid-type event
    if is_invalid_event_type:
        raise FinancialMismatchError(message=invalid_event_error or "Invalid event type.")

    # -------------------------------------------------------------------------
    # Step 4: Transaction B — Business Execution
    # -------------------------------------------------------------------------
    if should_execute_tx_b:
        async with async_session_factory() as session_b:
            result = await execute_payment_transaction_b(
                db=session_b,
                session_factory=async_session_factory,
                event_id=event_id,
                worker_token=worker_token,
                payload=payload_dict,
            )

            if result.get("status") == "processed":
                return WebhookIngestResponse(
                    status="processed",
                    event_id=str(event_id),
                    payment_status=result.get("payment_status"),
                    booking_status=result.get("booking_status"),
                )
            elif result.get("status") == "invalid_payload":
                raise FinancialMismatchError(message=result.get("reason", "Invalid payload parameters."))
            elif result.get("status") == "missing_dependency":
                return WebhookIngestResponse(
                    status="unresolved_recorded",
                    event_id=str(event_id),
                )
            else:
                return WebhookIngestResponse(
                    status=result.get("status", "processed"),
                    event_id=str(event_id),
                )

    return WebhookIngestResponse(status="already_processed", event_id=str(event_id))


# =============================================================================
# Endpoint 1: Payment Initiation
# =============================================================================
@router.post(
    "/payments/initiate",
    response_model=PaymentInitiateResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"model": PaymentInitiateResponse, "description": "Idempotent replay of active payment session"},
        403: {"description": "Customer does not own target booking"},
        404: {"description": "Booking not found"},
        409: {"description": "Booking hold has expired or invalid state transition"},
    },
)
async def initiate_booking_payment(
    data: PaymentInitiateRequest,
    response: Response,
    current_user: User = Depends(require_role(UserRole.CUSTOMER)),
    db: AsyncSession = Depends(get_db),
) -> PaymentInitiateResponse:
    """
    Initiates payment for an active reservation hold.
    Locks the booking row FOR UPDATE, evaluates wall-clock expiration via PostgreSQL clock_timestamp(),
    idempotently replays active checkout sessions, or atomically creates a new payment ledger row.
    """
    payment, was_created = await initiate_payment(
        db=db,
        booking_id=data.booking_id,
        customer_id=current_user.id,
    )
    if not was_created:
        response.status_code = status.HTTP_200_OK

    return PaymentInitiateResponse(
        payment_id=payment.id,
        booking_id=payment.booking_id,
        amount=payment.amount,
        currency=payment.currency,
        status=payment.status.value,
        idempotency_key=payment.idempotency_key,
    )


# =============================================================================
# Endpoint 2: Webhook Ingestion
# =============================================================================
@router.post(
    "/payments/webhook",
    response_model=WebhookIngestResponse,
    status_code=status.HTTP_200_OK,
    responses={
        400: {"description": "Missing, invalid, or expired HMAC signature; or malformed JSON envelope"},
        409: {"description": "Event ID collision with differing payload hash"},
        422: {"description": "Financial parameter mismatch or invalid event type durably quarantined as invalid_payload"},
    },
)
async def handle_payment_webhook(
    request: Request,
) -> WebhookIngestResponse:
    """
    Ingests inbound payment gateway webhook notifications.
    Enforces pre-database HMAC signature and 300s timestamp tolerance verification,
    executes Transaction A deduplication and concurrent race recovery, and delegates
    to Transaction B for atomic business mutations.
    """
    raw_body = await request.body()
    sig_header = request.headers.get("X-Reserva-Signature")
    return await process_webhook_payload(raw_body=raw_body, sig_header=sig_header)


# =============================================================================
# Endpoint 3: Payment Inquiry
# =============================================================================
@router.get(
    "/payments/{booking_id}",
    response_model=PaymentResponse,
    status_code=status.HTTP_200_OK,
    responses={
        403: {"description": "Unauthorized access to payment details"},
        404: {"description": "Booking or payment record not found"},
    },
)
async def get_booking_payment(
    booking_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaymentResponse:
    """
    Retrieves payment details for a specific reservation.
    Enforces strict role-based tenant isolation:
    - Customer: Allowed only for reservations they own.
    - Facility Owner: Allowed only for reservations at their facilities.
    - Admin: Allowed globally.
    """
    stmt_booking = (
        select(Booking)
        .options(selectinload(Booking.resource).selectinload(Resource.facility))
        .where(Booking.id == booking_id)
    )
    booking = (await db.execute(stmt_booking)).scalar_one_or_none()
    if not booking:
        raise EntityNotFoundException("Booking", booking_id)

    # RBAC check
    is_admin = current_user.role == UserRole.ADMIN
    is_customer_owner = current_user.role == UserRole.CUSTOMER and booking.customer_id == current_user.id
    is_facility_owner = (
        current_user.role == UserRole.OWNER
        and booking.resource is not None
        and booking.resource.facility is not None
        and booking.resource.facility.owner_id == current_user.id
    )

    if not (is_admin or is_customer_owner or is_facility_owner):
        raise ForbiddenException("You do not have permission to view payment details for this booking.")

    stmt_payment = select(Payment).where(Payment.booking_id == booking_id)
    payment = (await db.execute(stmt_payment)).scalar_one_or_none()
    if not payment:
        raise EntityNotFoundException("Payment", booking_id)

    return PaymentResponse.model_validate(payment)


# =============================================================================
# Endpoint 4: Simulation Dispatcher
# =============================================================================
@router.post(
    "/payments/simulate",
    response_model=PaymentSimulateResponse,
    status_code=status.HTTP_200_OK,
    responses={
        403: {"description": "Simulation disabled in production, or user not authorized"},
        404: {"description": "Booking or payment record not found"},
    },
)
async def simulate_payment_action(
    data: PaymentSimulateRequest,
    current_user: User = Depends(get_current_user),
) -> PaymentSimulateResponse:
    """
    Simulates asynchronous gateway callbacks in development and testing environments.
    Strictly disabled in production. Constructs mock gateway payloads, computes valid
    HMAC signatures, and executes end-to-end webhook ingestion.
    """
    # 1. Environment Gate
    if settings.ENVIRONMENT not in ("development", "test"):
        raise ReservaException(
            status_code=status.HTTP_403_FORBIDDEN,
            error_type="https://reserva.internal/errors/forbidden",
            title="Simulation Disabled",
            message="Simulation endpoint is strictly disabled in production environments.",
        )

    # 2. Phase 1: Dedicated Read Session (Completely closed before crypto/ingestion)
    async with async_session_factory() as read_session:
        stmt_booking = select(Booking).where(Booking.id == data.booking_id)
        booking = (await read_session.execute(stmt_booking)).scalar_one_or_none()
        if not booking:
            raise EntityNotFoundException("Booking", data.booking_id)

        # Authorization: Customer owning booking or Admin
        if current_user.role != UserRole.ADMIN and booking.customer_id != current_user.id:
            raise ForbiddenException("You do not have permission to simulate payment for this booking.")

        stmt_payment = select(Payment).where(Payment.booking_id == data.booking_id)
        payment = (await read_session.execute(stmt_payment)).scalar_one_or_none()
        if not payment:
            raise EntityNotFoundException("Payment", data.booking_id)

        # Construct mock payload inside active read session
        event_type = "payment.succeeded" if data.action == "succeeded" else "payment.failed"
        payload_dict, raw_bytes = generate_mock_webhook_payload(
            event_type=event_type,
            payment=payment,
            booking=booking,
            failure_reason=data.failure_reason,
        )
        await read_session.commit()
    # read_session is CLOSED here. Zero open connections held!

    # 3. Phase 2: In-Memory HMAC Signing
    sig_header, _, _ = sign_webhook_payload(raw_body=raw_bytes, secret=settings.PAYMENT_WEBHOOK_SECRET)

    # 4. Phase 3: Decoupled Ingestion Pipeline
    ingestion_result = await process_webhook_payload(raw_body=raw_bytes, sig_header=sig_header)

    return PaymentSimulateResponse(
        event_id=payload_dict["event_id"],
        event_type=event_type,
        action=data.action,
        signature_header=sig_header,
        ingestion_result=ingestion_result.model_dump(),
    )
