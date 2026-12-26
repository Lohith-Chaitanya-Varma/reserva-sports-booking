"""
Integration Tests for Payment Transactions against Real PostgreSQL Database.
Covers Scenarios 13 through 16 of Phase 2 Test Plan:
- Scenario 13: Payment Initiation Idempotency & Booking Guard
- Scenario 14: Transaction B Execution, Duplicate Replay, & Lease Fencing
- Scenario 15: Transaction C Recovery Fencing & Quarantine Durability
- Scenario 16: Late Webhook Expiration Race Condition
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import uuid
import pytest
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException
from app.db.session import async_session_factory
from app.models.booking import Booking
from app.models.enums import BookingStatus, PaymentStatus, UserRole, WebhookEventStatus
from app.models.facility import Facility
from app.models.payment import Payment, PaymentEvent
from app.models.resource import Resource
from app.models.user import User
from app.services.mock_gateway_service import generate_mock_webhook_payload
from app.services.payment_exceptions import FencedWorkerException
from app.services.payment_service import (
    execute_payment_transaction_b,
    execute_quarantine_transaction,
    execute_recovery_transaction_c,
    initiate_payment,
)


@pytest.fixture(autouse=True)
async def cleanup_db_engine():
    yield
    from app.db.session import engine
    await engine.dispose()


@pytest.fixture
async def test_env(db_session: AsyncSession):
    """Creates isolated user, facility, and resource records for transactional testing."""
    # 1. Customer user
    cust_id = uuid.uuid4()
    customer = User(
        id=cust_id,
        email=f"pay_cust_{cust_id.hex[:8]}@example.com",
        hashed_password="hashed_pw_dummy",
        full_name="Payment Customer",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    # 2. Owner user
    owner_id = uuid.uuid4()
    owner = User(
        id=owner_id,
        email=f"pay_owner_{owner_id.hex[:8]}@example.com",
        hashed_password="hashed_pw_dummy",
        full_name="Payment Owner",
        role=UserRole.OWNER,
        is_active=True,
    )
    db_session.add_all([customer, owner])
    await db_session.flush()

    # 3. Facility
    fac_id = uuid.uuid4()
    facility = Facility(
        id=fac_id,
        owner_id=owner.id,
        name=f"Payment Test Facility {fac_id.hex[:6]}",
        slug=f"payment-facility-{fac_id.hex[:6]}",
        sport_categories=["tennis"],
        timezone="UTC",
        hold_duration_minutes=15,
        is_active=True,
    )
    db_session.add(facility)
    await db_session.flush()

    # 4. Resource
    res_id = uuid.uuid4()
    resource = Resource(
        id=res_id,
        facility_id=facility.id,
        name="Tennis Court A",
        sport_type="tennis",
        slot_duration_minutes=60,
        is_active=True,
    )
    db_session.add(resource)
    await db_session.commit()

    yield {
        "customer": customer,
        "owner": owner,
        "facility": facility,
        "resource": resource,
    }

    try:
        await db_session.execute(text("DELETE FROM payment_events WHERE payment_id IN (SELECT id FROM payments WHERE booking_id IN (SELECT id FROM bookings WHERE resource_id = :rid))"), {"rid": res_id})
        await db_session.execute(text("DELETE FROM payments WHERE booking_id IN (SELECT id FROM bookings WHERE resource_id = :rid)"), {"rid": res_id})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": res_id})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": res_id})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fac_id})
        await db_session.execute(text("DELETE FROM users WHERE id IN (:cid, :oid)"), {"cid": cust_id, "oid": owner_id})
        await db_session.commit()
    except Exception:
        await db_session.rollback()


def create_db_booking(
    customer_id: uuid.UUID,
    resource_id: uuid.UUID,
    status: BookingStatus = BookingStatus.PENDING_HOLD,
    expires_at: datetime = None,
    total_price: Decimal = Decimal("100.00"),
) -> Booking:
    start_time = datetime.now(timezone.utc) + timedelta(days=2)
    end_time = start_time + timedelta(hours=1)
    return Booking(
        id=uuid.uuid4(),
        customer_id=customer_id,
        resource_id=resource_id,
        time_range=Range(start_time, end_time, bounds="[)"),
        status=status,
        total_price=total_price,
        idempotency_key=f"idemp_{uuid.uuid4().hex[:16]}",
        request_hash="a" * 64,
        expires_at=expires_at or (datetime.now(timezone.utc) + timedelta(minutes=15)),
    )


class TestPaymentTransactionsIntegration:
    """Verifies end-to-end database transactions, lock ordering, lease fencing, and race conditions."""

    async def test_scenario_13_initiate_payment_active_hold_and_idempotency(self, test_env, db_session: AsyncSession):
        """
        Scenario 13:
        1. initiate_payment on active PENDING_HOLD transitions booking to PENDING_PAYMENT and creates Payment row.
        2. Second call on PENDING_PAYMENT replays existing Payment row idempotently without creating duplicate.
        """
        customer = test_env["customer"]
        resource = test_env["resource"]

        booking = create_db_booking(
            customer_id=customer.id,
            resource_id=resource.id,
            status=BookingStatus.PENDING_HOLD,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
            total_price=Decimal("150.00"),
        )
        db_session.add(booking)
        await db_session.commit()

        # Call 1: First initiation
        payment1, was_created1 = await initiate_payment(db_session, booking.id, customer.id)
        assert was_created1 is True
        assert payment1.status == PaymentStatus.PENDING
        assert payment1.amount == Decimal("150.00")
        assert payment1.currency == "USD"
        assert payment1.idempotency_key is not None

        # Verify booking in fresh session
        async with async_session_factory() as verify_session:
            b_fresh = await verify_session.get(Booking, booking.id)
            assert b_fresh.status == BookingStatus.PENDING_PAYMENT
            assert b_fresh.expires_at == booking.expires_at  # Preserved!

        # Call 2: Idempotent replay
        payment2, was_created2 = await initiate_payment(db_session, booking.id, customer.id)
        assert was_created2 is False
        assert payment2.id == payment1.id
        assert payment2.idempotency_key == payment1.idempotency_key

        # Verify exactly one payment row exists
        async with async_session_factory() as verify_session:
            stmt = select(func.count()).select_from(Payment).where(Payment.booking_id == booking.id)
            count = (await verify_session.execute(stmt)).scalar()
            assert count == 1

    async def test_scenario_13_initiate_payment_expired_booking(self, test_env, db_session: AsyncSession):
        """
        Scenario 13b: Calling initiate_payment on expired booking transitions booking to EXPIRED,
        commits to PostgreSQL, and raises ConflictException.
        """
        customer = test_env["customer"]
        resource = test_env["resource"]

        # Expired 5 minutes ago
        booking = create_db_booking(
            customer_id=customer.id,
            resource_id=resource.id,
            status=BookingStatus.PENDING_HOLD,
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        )
        db_session.add(booking)
        await db_session.commit()

        with pytest.raises(ConflictException) as exc_info:
            await initiate_payment(db_session, booking.id, customer.id)
        assert exc_info.value.status_code == 409
        assert "Payment session has expired" in str(exc_info.value)

        # Verify booking was committed as EXPIRED in DB (freeing GiST slot)
        async with async_session_factory() as verify_session:
            b_fresh = await verify_session.get(Booking, booking.id)
            assert b_fresh.status == BookingStatus.EXPIRED

    async def test_scenario_14_transaction_b_success_and_duplicate_replay(self, test_env, db_session: AsyncSession):
        """
        Scenario 14:
        1. Transaction B under active lease processes payment.succeeded and confirms booking.
        2. Duplicate replay of already-processed event returns 'already_processed' without mutation.
        3. Worker with invalid lease_token raises FencedWorkerException.
        """
        customer = test_env["customer"]
        resource = test_env["resource"]

        booking = create_db_booking(
            customer_id=customer.id,
            resource_id=resource.id,
            status=BookingStatus.PENDING_PAYMENT,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
            total_price=Decimal("120.00"),
        )
        db_session.add(booking)
        await db_session.flush()

        payment = Payment(
            id=uuid.uuid4(),
            booking_id=booking.id,
            amount=Decimal("120.00"),
            currency="USD",
            status=PaymentStatus.PENDING,
            idempotency_key=f"idemp_{uuid.uuid4().hex[:12]}",
        )
        db_session.add(payment)
        await db_session.commit()

        # Build payload and event
        payload_dict, raw_bytes = generate_mock_webhook_payload("payment.succeeded", payment, booking)
        worker_token = uuid.uuid4()
        event = PaymentEvent(
            id=uuid.uuid4(),
            payment_id=payment.id,
            provider_event_id=payload_dict["event_id"],
            event_type="payment.succeeded",
            status=WebhookEventStatus.CLAIMED,
            lease_token=worker_token,
            processing_lease_until=datetime.now(timezone.utc) + timedelta(seconds=120),
            payload=payload_dict,
            payload_hash=hashlib.sha256(raw_bytes).hexdigest(),
        )
        db_session.add(event)
        await db_session.commit()

        # 1. Execute Transaction B
        async with async_session_factory() as tx_session:
            res = await execute_payment_transaction_b(
                db=tx_session,
                session_factory=async_session_factory,
                event_id=event.id,
                worker_token=worker_token,
                payload=payload_dict,
            )
            assert res["status"] == "processed"
            assert res["payment_status"] == "succeeded"
            assert res["booking_status"] == "confirmed"

        # Verify DB state
        async with async_session_factory() as verify_session:
            b_fresh = await verify_session.get(Booking, booking.id)
            p_fresh = await verify_session.get(Payment, payment.id)
            e_fresh = await verify_session.get(PaymentEvent, event.id)
            assert b_fresh.status == BookingStatus.CONFIRMED
            assert p_fresh.status == PaymentStatus.SUCCEEDED
            assert e_fresh.status == WebhookEventStatus.PROCESSED
            assert e_fresh.lease_token is None

        # 2. Duplicate redelivery of already-processed event
        async with async_session_factory() as tx_session2:
            res_dup = await execute_payment_transaction_b(
                db=tx_session2,
                session_factory=async_session_factory,
                event_id=event.id,
                worker_token=worker_token,
                payload=payload_dict,
            )
            assert res_dup["status"] == "already_processed"

        # 3. Worker with invalid lease token raises FencedWorkerException
        event_fenced = PaymentEvent(
            id=uuid.uuid4(),
            provider_event_id=f"evt_{uuid.uuid4().hex[:12]}",
            event_type="payment.succeeded",
            status=WebhookEventStatus.CLAIMED,
            lease_token=uuid.uuid4(),  # Different token
            processing_lease_until=datetime.now(timezone.utc) + timedelta(seconds=120),
            payload=payload_dict,
            payload_hash="b" * 64,
        )
        db_session.add(event_fenced)
        await db_session.commit()

        async with async_session_factory() as tx_session3:
            with pytest.raises(FencedWorkerException):
                await execute_payment_transaction_b(
                    db=tx_session3,
                    session_factory=async_session_factory,
                    event_id=event_fenced.id,
                    worker_token=worker_token,  # Mismatched token
                    payload=payload_dict,
                )

    async def test_scenario_15_recovery_fencing_and_quarantine_durability(self, test_env, db_session: AsyncSession):
        """
        Scenario 15:
        1. Transaction C with valid lease_token updates status to failed_retryable.
        2. Zombie worker with mismatched lease_token returns False (fenced out).
        3. Financial mismatch in Transaction B triggers durable quarantine as INVALID_PAYLOAD.
        """
        customer = test_env["customer"]
        resource = test_env["resource"]

        booking = create_db_booking(customer.id, resource.id, status=BookingStatus.PENDING_PAYMENT)
        db_session.add(booking)
        await db_session.flush()

        payment = Payment(
            id=uuid.uuid4(),
            booking_id=booking.id,
            amount=Decimal("100.00"),
            currency="USD",
            status=PaymentStatus.PENDING,
            idempotency_key=f"idemp_{uuid.uuid4().hex[:12]}",
        )
        db_session.add(payment)
        await db_session.flush()

        worker_token = uuid.uuid4()
        event = PaymentEvent(
            id=uuid.uuid4(),
            payment_id=payment.id,
            provider_event_id=f"evt_{uuid.uuid4().hex[:12]}",
            event_type="payment.failed",
            status=WebhookEventStatus.CLAIMED,
            lease_token=worker_token,
            processing_lease_until=datetime.now(timezone.utc) + timedelta(seconds=120),
            payload={},
            payload_hash="c" * 64,
        )
        db_session.add(event)
        await db_session.commit()

        # 1. Valid Transaction C recovery
        updated = await execute_recovery_transaction_c(
            session_factory=async_session_factory,
            event_id=event.id,
            worker_token=worker_token,
            failure_status=WebhookEventStatus.FAILED_RETRYABLE,
            error_message="Simulated network failure",
            attempts=1,
            next_retry_at=datetime.now(timezone.utc) + timedelta(minutes=2),
        )
        assert updated is True

        # 2. Zombie worker with stale token attempts recovery -> returns False
        zombie_token = uuid.uuid4()
        updated_zombie = await execute_recovery_transaction_c(
            session_factory=async_session_factory,
            event_id=event.id,
            worker_token=zombie_token,
            failure_status=WebhookEventStatus.FAILED_RETRYABLE,
            error_message="Zombie attempt",
            attempts=2,
            next_retry_at=datetime.now(timezone.utc),
        )
        assert updated_zombie is False

        # 3. Financial mismatch quarantine
        quarantine_worker_token = uuid.uuid4()
        event_mismatch = PaymentEvent(
            id=uuid.uuid4(),
            payment_id=payment.id,
            provider_event_id=f"evt_{uuid.uuid4().hex[:12]}",
            event_type="payment.succeeded",
            status=WebhookEventStatus.CLAIMED,
            lease_token=quarantine_worker_token,
            processing_lease_until=datetime.now(timezone.utc) + timedelta(seconds=120),
            payload={},
            payload_hash="d" * 64,
        )
        db_session.add(event_mismatch)
        await db_session.commit()

        # Forged payload claiming $200.00 instead of stored $100.00
        forged_payload = {
            "type": "payment.succeeded",
            "data": {
                "payment_id": str(payment.id),
                "booking_id": str(booking.id),
                "amount": "200.00",  # Mismatch!
                "currency": "USD",
                "status": "succeeded",
                "mock_provider_ref": "ch_mock_forged",
            },
        }

        async with async_session_factory() as tx_session:
            res_q = await execute_payment_transaction_b(
                db=tx_session,
                session_factory=async_session_factory,
                event_id=event_mismatch.id,
                worker_token=quarantine_worker_token,
                payload=forged_payload,
            )
            assert res_q["status"] == "invalid_payload"
            assert "Amount mismatch" in res_q["reason"]

        # Verify DB: event quarantined, NO mutations survived on Payment or Booking
        async with async_session_factory() as verify_session:
            e_q = await verify_session.get(PaymentEvent, event_mismatch.id)
            p_q = await verify_session.get(Payment, payment.id)
            b_q = await verify_session.get(Booking, booking.id)
            assert e_q.status == WebhookEventStatus.INVALID_PAYLOAD
            assert e_q.lease_token is None
            assert "Amount mismatch" in e_q.error_message
            assert p_q.status == PaymentStatus.PENDING  # Unmutated!
            assert b_q.status == BookingStatus.PENDING_PAYMENT  # Unmutated!

    async def test_scenario_16_late_webhook_race_condition(self, test_env, db_session: AsyncSession):
        """
        Scenario 16: Webhook payment.succeeded arrives for a booking whose expires_at has passed.
        Booking transitions to EXPIRED; Payment transitions to DISPUTED (for refund).
        GiST exclusion slot freed; booking is NEVER confirmed.
        """
        customer = test_env["customer"]
        resource = test_env["resource"]

        # Expired 2 minutes ago
        booking = create_db_booking(
            customer_id=customer.id,
            resource_id=resource.id,
            status=BookingStatus.PENDING_PAYMENT,
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=2),
            total_price=Decimal("130.00"),
        )
        db_session.add(booking)
        await db_session.flush()

        payment = Payment(
            id=uuid.uuid4(),
            booking_id=booking.id,
            amount=Decimal("130.00"),
            currency="USD",
            status=PaymentStatus.PENDING,
            idempotency_key=f"idemp_{uuid.uuid4().hex[:12]}",
        )
        db_session.add(payment)
        await db_session.flush()

        worker_token = uuid.uuid4()
        payload_dict, raw_bytes = generate_mock_webhook_payload("payment.succeeded", payment, booking)

        event = PaymentEvent(
            id=uuid.uuid4(),
            payment_id=payment.id,
            provider_event_id=payload_dict["event_id"],
            event_type="payment.succeeded",
            status=WebhookEventStatus.CLAIMED,
            lease_token=worker_token,
            processing_lease_until=datetime.now(timezone.utc) + timedelta(seconds=120),
            payload=payload_dict,
            payload_hash=hashlib.sha256(raw_bytes).hexdigest(),
        )
        db_session.add(event)
        await db_session.commit()

        # Execute Transaction B
        async with async_session_factory() as tx_session:
            res = await execute_payment_transaction_b(
                db=tx_session,
                session_factory=async_session_factory,
                event_id=event.id,
                worker_token=worker_token,
                payload=payload_dict,
            )
            assert res["status"] == "processed"
            assert res["payment_status"] == "disputed"
            assert res["booking_status"] == "expired"

        # Verify DB state
        async with async_session_factory() as verify_session:
            b_fresh = await verify_session.get(Booking, booking.id)
            p_fresh = await verify_session.get(Payment, payment.id)
            assert b_fresh.status == BookingStatus.EXPIRED  # NOT CONFIRMED
            assert p_fresh.status == PaymentStatus.DISPUTED  # Flagged for refund
            assert p_fresh.mock_provider_ref is not None  # Preserved for refund audit

    @pytest.mark.parametrize(
        "event_type,expected_payment_status",
        [
            ("payment.succeeded", PaymentStatus.DISPUTED),
            ("payment.failed", PaymentStatus.FAILED),
        ],
    )
    async def test_scenario_17_webhook_for_cancelled_booking_before_expiry(
        self, test_env, db_session: AsyncSession, event_type: str, expected_payment_status: PaymentStatus
    ):
        """
        Scenario 17 (Defect 3.4):
        Webhook arrives for an already-CANCELLED booking BEFORE its original expires_at:
        - Booking remains CANCELLED (never reactivated or confirmed).
        - payment.succeeded -> DISPUTED; payment.failed -> FAILED.
        - PaymentEvent transitions cleanly to PROCESSED and releases worker lease.
        - Replaying the handled event returns already_processed without mutation.
        """
        customer = test_env["customer"]
        resource = test_env["resource"]
        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()

        booking = create_db_booking(
            customer_id=customer.id,
            resource_id=resource.id,
            status=BookingStatus.CANCELLED,
            expires_at=db_now + timedelta(minutes=12),
            total_price=Decimal("110.00"),
        )
        db_session.add(booking)
        await db_session.flush()

        payment = Payment(
            id=uuid.uuid4(),
            booking_id=booking.id,
            amount=Decimal("110.00"),
            currency="USD",
            status=PaymentStatus.PENDING,
            idempotency_key=f"idemp_{uuid.uuid4().hex[:12]}",
        )
        db_session.add(payment)
        await db_session.flush()

        worker_token = uuid.uuid4()
        payload_dict, raw_bytes = generate_mock_webhook_payload(event_type, payment, booking)
        event = PaymentEvent(
            id=uuid.uuid4(),
            payment_id=payment.id,
            provider_event_id=payload_dict["event_id"],
            event_type=event_type,
            status=WebhookEventStatus.CLAIMED,
            lease_token=worker_token,
            processing_lease_until=db_now + timedelta(seconds=120),
            payload=payload_dict,
            payload_hash=hashlib.sha256(raw_bytes).hexdigest(),
        )
        db_session.add(event)
        await db_session.commit()

        async with async_session_factory() as tx_session:
            res = await execute_payment_transaction_b(
                db=tx_session,
                session_factory=async_session_factory,
                event_id=event.id,
                worker_token=worker_token,
                payload=payload_dict,
            )
            assert res["status"] == "processed"
            assert res["payment_status"] == expected_payment_status.value
            assert res["booking_status"] == "cancelled"

        async with async_session_factory() as verify_session:
            b_fresh = await verify_session.get(Booking, booking.id)
            p_fresh = await verify_session.get(Payment, payment.id)
            e_fresh = await verify_session.get(PaymentEvent, event.id)
            assert b_fresh.status == BookingStatus.CANCELLED
            assert b_fresh.confirmed_at is None
            assert p_fresh.status == expected_payment_status
            assert e_fresh.status == WebhookEventStatus.PROCESSED
            assert e_fresh.lease_token is None

        # Replay idempotency check
        async with async_session_factory() as replay_session:
            replay_res = await execute_payment_transaction_b(
                db=replay_session,
                session_factory=async_session_factory,
                event_id=event.id,
                worker_token=worker_token,
                payload=payload_dict,
            )
            assert replay_res["status"] == "already_processed"

