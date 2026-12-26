"""
Integration Tests for Payment Endpoints adhering to Milestone 5 Phase 3 Blueprint.
Covers 27 Integration Tests across 4 Endpoints:
- Endpoint 1: POST /api/v1/payments/initiate (Tests 1–6)
- Endpoint 2: POST /api/v1/payments/webhook (Tests 7–17, including invalid-event deduplication & race recovery)
- Endpoint 3: GET /api/v1/payments/{booking_id} (Tests 18–23)
- Endpoint 4: POST /api/v1/payments/simulate (Tests 24–27)
"""
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from typing import Any, AsyncGenerator, Dict, Optional
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import create_access_token
from app.db.session import async_session_factory
from app.main import app
from app.models.booking import Booking
from app.models.enums import BookingStatus, PaymentStatus, UserRole, WebhookEventStatus
from app.models.facility import Facility
from app.models.payment import Payment, PaymentEvent
from app.models.resource import Resource
from app.models.user import User
from app.services.mock_gateway_service import generate_mock_webhook_payload, sign_webhook_payload


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
async def cleanup_db_engine():
    yield
    from app.db.session import engine
    await engine.dispose()


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def test_env(db_session: AsyncSession):
    """Creates isolated users, facility, and resource for payment API testing."""
    # 1. Customer A
    cust_id = uuid.uuid4()
    customer = User(
        id=cust_id,
        email=f"pay_cust_a_{cust_id.hex[:8]}@example.com",
        hashed_password="hashed_pw_dummy",
        full_name="Payment Customer A",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    # 2. Customer B
    cust_b_id = uuid.uuid4()
    customer_b = User(
        id=cust_b_id,
        email=f"pay_cust_b_{cust_b_id.hex[:8]}@example.com",
        hashed_password="hashed_pw_dummy",
        full_name="Payment Customer B",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    # 3. Owner A
    owner_id = uuid.uuid4()
    owner = User(
        id=owner_id,
        email=f"pay_owner_a_{owner_id.hex[:8]}@example.com",
        hashed_password="hashed_pw_dummy",
        full_name="Payment Owner A",
        role=UserRole.OWNER,
        is_active=True,
    )
    # 4. Owner B
    owner_b_id = uuid.uuid4()
    owner_b = User(
        id=owner_b_id,
        email=f"pay_owner_b_{owner_b_id.hex[:8]}@example.com",
        hashed_password="hashed_pw_dummy",
        full_name="Payment Owner B",
        role=UserRole.OWNER,
        is_active=True,
    )
    # 5. Admin
    admin_id = uuid.uuid4()
    admin = User(
        id=admin_id,
        email=f"pay_admin_{admin_id.hex[:8]}@example.com",
        hashed_password="hashed_pw_dummy",
        full_name="Payment Admin",
        role=UserRole.ADMIN,
        is_active=True,
    )
    db_session.add_all([customer, customer_b, owner, owner_b, admin])
    await db_session.flush()

    # 6. Facility A (owned by Owner A)
    fac_id = uuid.uuid4()
    facility = Facility(
        id=fac_id,
        owner_id=owner.id,
        name=f"API Facility A {fac_id.hex[:6]}",
        slug=f"api-facility-a-{fac_id.hex[:6]}",
        sport_categories=["tennis"],
        timezone="UTC",
        hold_duration_minutes=15,
        is_active=True,
    )
    # 7. Facility B (owned by Owner B)
    fac_b_id = uuid.uuid4()
    facility_b = Facility(
        id=fac_b_id,
        owner_id=owner_b.id,
        name=f"API Facility B {fac_b_id.hex[:6]}",
        slug=f"api-facility-b-{fac_b_id.hex[:6]}",
        sport_categories=["tennis"],
        timezone="UTC",
        hold_duration_minutes=15,
        is_active=True,
    )
    db_session.add_all([facility, facility_b])
    await db_session.flush()

    # 8. Resource A
    res_id = uuid.uuid4()
    resource = Resource(
        id=res_id,
        facility_id=facility.id,
        name="API Court A",
        sport_type="tennis",
        slot_duration_minutes=60,
        is_active=True,
    )
    # 9. Resource B
    res_b_id = uuid.uuid4()
    resource_b = Resource(
        id=res_b_id,
        facility_id=facility_b.id,
        name="API Court B",
        sport_type="tennis",
        slot_duration_minutes=60,
        is_active=True,
    )
    db_session.add_all([resource, resource_b])
    await db_session.commit()

    token_customer = create_access_token(user_id=cust_id, email=customer.email, role=UserRole.CUSTOMER.value)
    token_customer_b = create_access_token(user_id=cust_b_id, email=customer_b.email, role=UserRole.CUSTOMER.value)
    token_owner = create_access_token(user_id=owner_id, email=owner.email, role=UserRole.OWNER.value)
    token_owner_b = create_access_token(user_id=owner_b_id, email=owner_b.email, role=UserRole.OWNER.value)
    token_admin = create_access_token(user_id=admin_id, email=admin.email, role=UserRole.ADMIN.value)

    yield {
        "customer": customer,
        "customer_b": customer_b,
        "owner": owner,
        "owner_b": owner_b,
        "admin": admin,
        "facility": facility,
        "facility_b": facility_b,
        "resource": resource,
        "resource_b": resource_b,
        "headers_customer": {"Authorization": f"Bearer {token_customer}"},
        "headers_customer_b": {"Authorization": f"Bearer {token_customer_b}"},
        "headers_owner": {"Authorization": f"Bearer {token_owner}"},
        "headers_owner_b": {"Authorization": f"Bearer {token_owner_b}"},
        "headers_admin": {"Authorization": f"Bearer {token_admin}"},
    }

    try:
        await db_session.execute(text("DELETE FROM payment_events WHERE payment_id IN (SELECT id FROM payments WHERE booking_id IN (SELECT id FROM bookings WHERE resource_id IN (:r1, :r2)))"), {"r1": res_id, "r2": res_b_id})
        await db_session.execute(text("DELETE FROM payments WHERE booking_id IN (SELECT id FROM bookings WHERE resource_id IN (:r1, :r2))"), {"r1": res_id, "r2": res_b_id})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id IN (:r1, :r2)"), {"r1": res_id, "r2": res_b_id})
        await db_session.execute(text("DELETE FROM resources WHERE id IN (:r1, :r2)"), {"r1": res_id, "r2": res_b_id})
        await db_session.execute(text("DELETE FROM facilities WHERE id IN (:f1, :f2)"), {"f1": fac_id, "f2": fac_b_id})
        await db_session.execute(text("DELETE FROM users WHERE id IN (:u1, :u2, :u3, :u4, :u5)"), {"u1": cust_id, "u2": cust_b_id, "u3": owner_id, "u4": owner_b_id, "u5": admin_id})
        await db_session.commit()
    except Exception:
        await db_session.rollback()


def create_test_booking(
    customer_id: uuid.UUID,
    resource_id: uuid.UUID,
    status: BookingStatus = BookingStatus.PENDING_HOLD,
    expires_at: Optional[datetime] = None,
    total_price: Decimal = Decimal("100.00"),
) -> Booking:
    start_time = datetime.now(timezone.utc) + timedelta(days=5)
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


# =============================================================================
# ENDPOINT 1: POST /api/v1/payments/initiate (Tests 1–6)
# =============================================================================
class TestPaymentInitiateAPI:

    async def test_01_initiate_active_hold_success(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 1: Active PENDING_HOLD checkout -> 201 Created with PaymentInitiateResponse."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_HOLD)
        db_session.add(booking)
        await db_session.commit()

        res = await client.post(
            "/api/v1/payments/initiate",
            json={"booking_id": str(booking.id)},
            headers=test_env["headers_customer"],
        )
        assert res.status_code == 201
        data = res.json()
        assert data["booking_id"] == str(booking.id)
        assert data["status"] == "pending"
        assert Decimal(str(data["amount"])) == Decimal("100.00")
        assert "payment_id" in data
        assert "idempotency_key" in data

    async def test_02_initiate_idempotent_replay(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 2: Idempotent initiation replay on active PENDING_PAYMENT -> 200 OK returning existing payment."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_HOLD)
        db_session.add(booking)
        await db_session.commit()

        # Call 1 -> 201 Created
        res1 = await client.post("/api/v1/payments/initiate", json={"booking_id": str(booking.id)}, headers=test_env["headers_customer"])
        assert res1.status_code == 201
        data1 = res1.json()

        # Call 2 -> 200 OK replay
        res2 = await client.post("/api/v1/payments/initiate", json={"booking_id": str(booking.id)}, headers=test_env["headers_customer"])
        assert res2.status_code == 200
        data2 = res2.json()
        assert data1["payment_id"] == data2["payment_id"]
        assert data1["idempotency_key"] == data2["idempotency_key"]

    async def test_03_initiate_expired_hold_returns_409(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 3: Initiation on expired hold -> 409 Conflict; booking transitioned to EXPIRED, slot released."""
        past_time = datetime.now(timezone.utc) - timedelta(seconds=10)
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_HOLD, expires_at=past_time)
        db_session.add(booking)
        await db_session.commit()

        res = await client.post("/api/v1/payments/initiate", json={"booking_id": str(booking.id)}, headers=test_env["headers_customer"])
        assert res.status_code == 409
        assert "expired" in res.json().get("detail", "").lower()

        # Verify database transition to EXPIRED
        await db_session.refresh(booking)
        assert booking.status == BookingStatus.EXPIRED

    async def test_04_initiate_non_owner_customer_forbidden(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 4: Customer B attempting initiation on Customer A's booking -> 403 Forbidden."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_HOLD)
        db_session.add(booking)
        await db_session.commit()

        res = await client.post("/api/v1/payments/initiate", json={"booking_id": str(booking.id)}, headers=test_env["headers_customer_b"])
        assert res.status_code == 403

    async def test_05_initiate_nonexistent_booking_not_found(self, client: AsyncClient, test_env):
        """Test 5: Non-existent booking_id -> 404 Not Found."""
        res = await client.post("/api/v1/payments/initiate", json={"booking_id": str(uuid.uuid4())}, headers=test_env["headers_customer"])
        assert res.status_code == 404

    async def test_06_initiate_non_customer_role_forbidden(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 6: Facility Owner attempting initiation -> 403 Forbidden."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_HOLD)
        db_session.add(booking)
        await db_session.commit()

        res = await client.post("/api/v1/payments/initiate", json={"booking_id": str(booking.id)}, headers=test_env["headers_owner"])
        assert res.status_code == 403


# =============================================================================
# ENDPOINT 2: POST /api/v1/payments/webhook (Tests 7–17)
# =============================================================================
class TestPaymentWebhookAPI:

    async def test_07_valid_signed_payment_succeeded(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 7: Valid signed payment.succeeded -> 200 OK; confirms booking, updates payment."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_PAYMENT)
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
        await db_session.commit()

        payload_dict, raw_bytes = generate_mock_webhook_payload("payment.succeeded", payment, booking)
        sig_header, _, _ = sign_webhook_payload(raw_bytes, secret=settings.PAYMENT_WEBHOOK_SECRET)

        res = await client.post(
            "/api/v1/payments/webhook",
            content=raw_bytes,
            headers={"Content-Type": "application/json", "X-Reserva-Signature": sig_header},
        )
        assert res.status_code == 200
        assert res.json()["status"] == "processed"

        # Verify mutations
        await db_session.refresh(booking)
        await db_session.refresh(payment)
        assert booking.status == BookingStatus.CONFIRMED
        assert payment.status == PaymentStatus.SUCCEEDED

    async def test_08_missing_or_malformed_signature_header_rejected(self, client: AsyncClient):
        """Test 8: Missing or malformed signature header -> 400 Bad Request."""
        res_missing = await client.post("/api/v1/payments/webhook", content=b"{}", headers={"Content-Type": "application/json"})
        assert res_missing.status_code == 400

        res_malformed = await client.post(
            "/api/v1/payments/webhook",
            content=b"{}",
            headers={"Content-Type": "application/json", "X-Reserva-Signature": "malformed_no_t"},
        )
        assert res_malformed.status_code == 400

    async def test_09_tampered_payload_rejected(self, client: AsyncClient):
        """Test 9: Tampered raw payload (HMAC mismatch) -> 400 Bad Request."""
        raw_bytes = b'{"event_id":"evt_1","type":"payment.succeeded"}'
        sig_header, _, _ = sign_webhook_payload(raw_bytes, secret=settings.PAYMENT_WEBHOOK_SECRET)

        tampered_bytes = b'{"event_id":"evt_1","type":"payment.succeeded","tampered":true}'
        res = await client.post(
            "/api/v1/payments/webhook",
            content=tampered_bytes,
            headers={"Content-Type": "application/json", "X-Reserva-Signature": sig_header},
        )
        assert res.status_code == 400

    async def test_10_stale_timestamp_rejected(self, client: AsyncClient):
        """Test 10: Stale timestamp (> 300s skew) -> 400 Bad Request."""
        raw_bytes = b'{"event_id":"evt_stale","type":"payment.succeeded"}'
        old_time = int(datetime.now(timezone.utc).timestamp()) - 350
        sig_header, _, _ = sign_webhook_payload(raw_bytes, secret=settings.PAYMENT_WEBHOOK_SECRET, timestamp=old_time)

        res = await client.post(
            "/api/v1/payments/webhook",
            content=raw_bytes,
            headers={"Content-Type": "application/json", "X-Reserva-Signature": sig_header},
        )
        assert res.status_code == 400

    async def test_11_duplicate_event_identical_hash_idempotent_replay(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 11: Duplicate provider_event_id with identical payload hash -> 200 OK idempotent replay (already_processed)."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_PAYMENT)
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
        await db_session.commit()

        payload_dict, raw_bytes = generate_mock_webhook_payload("payment.succeeded", payment, booking)
        sig_header, _, _ = sign_webhook_payload(raw_bytes, secret=settings.PAYMENT_WEBHOOK_SECRET)

        # Delivery 1 -> 200 OK processed
        res1 = await client.post("/api/v1/payments/webhook", content=raw_bytes, headers={"Content-Type": "application/json", "X-Reserva-Signature": sig_header})
        assert res1.status_code == 200

        # Delivery 2 (Duplicate) -> 200 OK already_processed
        res2 = await client.post("/api/v1/payments/webhook", content=raw_bytes, headers={"Content-Type": "application/json", "X-Reserva-Signature": sig_header})
        assert res2.status_code == 200
        assert res2.json()["status"] == "already_processed"

    async def test_12_concurrent_webhook_insertion_race_recovery(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 12: Concurrent webhook insertion race on valid event -> Recovery catches uq_payment_events_provider_event_id and resolves idempotently."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_PAYMENT)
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
        await db_session.commit()

        payload_dict, raw_bytes = generate_mock_webhook_payload("payment.succeeded", payment, booking)
        sig_header, _, _ = sign_webhook_payload(raw_bytes, secret=settings.PAYMENT_WEBHOOK_SECRET)

        # Send two simultaneous webhook calls
        async def post_webhook():
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as ac:
                return await ac.post("/api/v1/payments/webhook", content=raw_bytes, headers={"Content-Type": "application/json", "X-Reserva-Signature": sig_header})

        res1, res2 = await asyncio.gather(post_webhook(), post_webhook())
        assert res1.status_code == 200
        assert res2.status_code == 200
        statuses = {res1.json()["status"], res2.json()["status"]}
        assert "processed" in statuses or "already_processed" in statuses or "processing_in_progress" in statuses

    async def test_13_duplicate_event_different_hash_collision_attack_rejected(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 13: Duplicate provider_event_id with differing payload hash -> 409 Conflict."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_PAYMENT)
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
        await db_session.commit()

        payload_dict, raw_bytes = generate_mock_webhook_payload("payment.succeeded", payment, booking)
        sig_header, _, _ = sign_webhook_payload(raw_bytes, secret=settings.PAYMENT_WEBHOOK_SECRET)

        # Delivery 1 -> 200 OK
        res1 = await client.post("/api/v1/payments/webhook", content=raw_bytes, headers={"Content-Type": "application/json", "X-Reserva-Signature": sig_header})
        assert res1.status_code == 200

        # Delivery 2 with same event_id but altered amount
        altered_dict = dict(payload_dict)
        altered_dict["data"]["amount"] = "200.00"
        altered_bytes = json.dumps(altered_dict, separators=(",", ":")).encode("utf-8")
        altered_sig, _, _ = sign_webhook_payload(altered_bytes, secret=settings.PAYMENT_WEBHOOK_SECRET)

        res2 = await client.post("/api/v1/payments/webhook", content=altered_bytes, headers={"Content-Type": "application/json", "X-Reserva-Signature": altered_sig})
        assert res2.status_code == 409

    async def test_14_missing_or_unsupported_event_type_quarantined(self, client: AsyncClient):
        """Test 14: Missing/unsupported event type with valid event_id -> Durably quarantined as INVALID_PAYLOAD with HTTP 422."""
        invalid_dict = {
            "event_id": f"evt_inv_{uuid.uuid4().hex[:12]}",
            "type": "unsupported.action.event",
            "created": int(datetime.now(timezone.utc).timestamp()),
            "data": {},
        }
        raw_bytes = json.dumps(invalid_dict, separators=(",", ":")).encode("utf-8")
        sig_header, _, _ = sign_webhook_payload(raw_bytes, secret=settings.PAYMENT_WEBHOOK_SECRET)

        res = await client.post("/api/v1/payments/webhook", content=raw_bytes, headers={"Content-Type": "application/json", "X-Reserva-Signature": sig_header})
        assert res.status_code == 422

        # Verify durable quarantine in payment_events
        async with async_session_factory() as session:
            stmt = select(PaymentEvent).where(PaymentEvent.provider_event_id == invalid_dict["event_id"])
            evt = (await session.execute(stmt)).scalar_one_or_none()
            assert evt is not None
            assert evt.status == WebhookEventStatus.INVALID_PAYLOAD
            assert evt.event_type == "unsupported.action.event"

    async def test_15_repeated_invalid_event_identical_hash_idempotent(self, client: AsyncClient):
        """Test 15: Repeated invalid event with identical provider_event_id and payload_hash -> idempotent duplicate response."""
        invalid_dict = {
            "event_id": f"evt_inv_rep_{uuid.uuid4().hex[:12]}",
            "type": "unknown.event.type",
            "created": int(datetime.now(timezone.utc).timestamp()),
            "data": {},
        }
        raw_bytes = json.dumps(invalid_dict, separators=(",", ":")).encode("utf-8")
        sig_header, _, _ = sign_webhook_payload(raw_bytes, secret=settings.PAYMENT_WEBHOOK_SECRET)

        # First call -> 422 quarantined
        res1 = await client.post("/api/v1/payments/webhook", content=raw_bytes, headers={"Content-Type": "application/json", "X-Reserva-Signature": sig_header})
        assert res1.status_code == 422

        # Second identical call -> 200 OK already_processed
        res2 = await client.post("/api/v1/payments/webhook", content=raw_bytes, headers={"Content-Type": "application/json", "X-Reserva-Signature": sig_header})
        assert res2.status_code == 200
        assert res2.json()["status"] == "already_processed"

    async def test_16_invalid_event_id_reused_with_different_hash_rejected(self, client: AsyncClient):
        """Test 16: Invalid event provider_event_id reused with differing payload_hash -> 409 Conflict."""
        event_id = f"evt_inv_col_{uuid.uuid4().hex[:12]}"
        payload1 = {"event_id": event_id, "type": "bad.type1", "created": int(datetime.now(timezone.utc).timestamp()), "data": {}}
        raw_bytes1 = json.dumps(payload1, separators=(",", ":")).encode("utf-8")
        sig1, _, _ = sign_webhook_payload(raw_bytes1, secret=settings.PAYMENT_WEBHOOK_SECRET)

        res1 = await client.post("/api/v1/payments/webhook", content=raw_bytes1, headers={"Content-Type": "application/json", "X-Reserva-Signature": sig1})
        assert res1.status_code == 422

        # Reused event_id with different payload
        payload2 = {"event_id": event_id, "type": "bad.type2", "created": int(datetime.now(timezone.utc).timestamp()), "data": {}}
        raw_bytes2 = json.dumps(payload2, separators=(",", ":")).encode("utf-8")
        sig2, _, _ = sign_webhook_payload(raw_bytes2, secret=settings.PAYMENT_WEBHOOK_SECRET)

        res2 = await client.post("/api/v1/payments/webhook", content=raw_bytes2, headers={"Content-Type": "application/json", "X-Reserva-Signature": sig2})
        assert res2.status_code == 409

    async def test_17_concurrent_insertion_of_same_invalid_event(self, client: AsyncClient):
        """Test 17: Concurrent simultaneous insertion of same identifiable invalid event -> race recovery resolves idempotently."""
        invalid_dict = {
            "event_id": f"evt_inv_conc_{uuid.uuid4().hex[:12]}",
            "type": "invalid.concurrent.test",
            "created": int(datetime.now(timezone.utc).timestamp()),
            "data": {},
        }
        raw_bytes = json.dumps(invalid_dict, separators=(",", ":")).encode("utf-8")
        sig_header, _, _ = sign_webhook_payload(raw_bytes, secret=settings.PAYMENT_WEBHOOK_SECRET)

        async def post_invalid():
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as ac:
                return await ac.post("/api/v1/payments/webhook", content=raw_bytes, headers={"Content-Type": "application/json", "X-Reserva-Signature": sig_header})

        res1, res2 = await asyncio.gather(post_invalid(), post_invalid())
        statuses = {res1.status_code, res2.status_code}
        # One request quarantines (422), the other safely recovers as duplicate (200 or 422)
        assert 422 in statuses or 200 in statuses

    @pytest.mark.parametrize(
        "event_type,expected_payment_status",
        [
            ("payment.succeeded", PaymentStatus.DISPUTED),
            ("payment.failed", PaymentStatus.FAILED),
        ],
    )
    async def test_17b_webhook_cancelled_booking_before_expiry_and_replay(
        self, client: AsyncClient, test_env, db_session: AsyncSession, event_type: str, expected_payment_status: PaymentStatus
    ):
        """
        Test 17b (Defect 3.4): Webhook for already-CANCELLED booking before expires_at:
        - Returns 200 OK processed (never 409 / never leaves event in CLAIMED).
        - Replay returns 200 OK already_processed without corrupting state.
        """
        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
        booking = create_test_booking(
            test_env["customer"].id,
            test_env["resource"].id,
            BookingStatus.CANCELLED,
            expires_at=db_now + timedelta(minutes=12),
        )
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
        await db_session.commit()

        payload_dict, raw_bytes = generate_mock_webhook_payload(event_type, payment, booking)
        sig_header, _, _ = sign_webhook_payload(raw_bytes, secret=settings.PAYMENT_WEBHOOK_SECRET)

        res1 = await client.post(
            "/api/v1/payments/webhook",
            content=raw_bytes,
            headers={"Content-Type": "application/json", "X-Reserva-Signature": sig_header},
        )
        assert res1.status_code == 200
        body1 = res1.json()
        assert body1["status"] == "processed"
        assert body1["booking_status"] == "cancelled"
        assert body1["payment_status"] == expected_payment_status.value

        # Replay identical webhook -> already_processed
        res2 = await client.post(
            "/api/v1/payments/webhook",
            content=raw_bytes,
            headers={"Content-Type": "application/json", "X-Reserva-Signature": sig_header},
        )
        assert res2.status_code == 200
        assert res2.json()["status"] == "already_processed"

        async with async_session_factory() as verify_session:
            b_fresh = await verify_session.get(Booking, booking.id)
            p_fresh = await verify_session.get(Payment, payment.id)
            evt_fresh = (
                await verify_session.execute(
                    select(PaymentEvent).where(PaymentEvent.provider_event_id == payload_dict["event_id"])
                )
            ).scalar_one()
            assert b_fresh.status == BookingStatus.CANCELLED
            assert p_fresh.status == expected_payment_status
            assert evt_fresh.status == WebhookEventStatus.PROCESSED
            assert evt_fresh.lease_token is None


# =============================================================================
# ENDPOINT 3: GET /api/v1/payments/{booking_id} (Tests 18–23)
# =============================================================================
class TestPaymentInquiryAPI:

    async def test_18_customer_view_own_payment_success(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 18: Customer viewing their own booking payment -> 200 OK with PaymentResponse."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_PAYMENT)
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
        await db_session.commit()

        res = await client.get(f"/api/v1/payments/{booking.id}", headers=test_env["headers_customer"])
        assert res.status_code == 200
        data = res.json()
        assert data["id"] == str(payment.id)
        assert data["booking_id"] == str(booking.id)
        assert Decimal(str(data["amount"])) == Decimal("100.00")

    async def test_19_facility_owner_view_payment_success(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 19: Facility Owner viewing payment for a booking at their facility -> 200 OK."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_PAYMENT)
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
        await db_session.commit()

        res = await client.get(f"/api/v1/payments/{booking.id}", headers=test_env["headers_owner"])
        assert res.status_code == 200
        assert res.json()["id"] == str(payment.id)

    async def test_20_admin_view_any_payment_success(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 20: Admin viewing any booking payment globally -> 200 OK."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_PAYMENT)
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
        await db_session.commit()

        res = await client.get(f"/api/v1/payments/{booking.id}", headers=test_env["headers_admin"])
        assert res.status_code == 200

    async def test_21_unauthorized_customer_forbidden(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 21: Customer B attempting to view Customer A's payment -> 403 Forbidden."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_PAYMENT)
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
        await db_session.commit()

        res = await client.get(f"/api/v1/payments/{booking.id}", headers=test_env["headers_customer_b"])
        assert res.status_code == 403

    async def test_22_unauthorized_facility_owner_forbidden(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 22: Owner of Facility B attempting to view payment for Facility A -> 403 Forbidden."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_PAYMENT)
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
        await db_session.commit()

        res = await client.get(f"/api/v1/payments/{booking.id}", headers=test_env["headers_owner_b"])
        assert res.status_code == 403

    async def test_23_nonexistent_booking_or_payment_not_found(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 23: Non-existent booking or uninitiated payment -> 404 Not Found."""
        res_nonexistent = await client.get(f"/api/v1/payments/{uuid.uuid4()}", headers=test_env["headers_customer"])
        assert res_nonexistent.status_code == 404

        # Booking exists but has no payment
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_HOLD)
        db_session.add(booking)
        await db_session.commit()

        res_no_pay = await client.get(f"/api/v1/payments/{booking.id}", headers=test_env["headers_customer"])
        assert res_no_pay.status_code == 404


# =============================================================================
# ENDPOINT 4: POST /api/v1/payments/simulate (Tests 24–27)
# =============================================================================
class TestPaymentSimulationAPI:

    async def test_24_simulate_success_in_dev_environment(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 24: Simulation success in development environment -> 200 OK, transitions booking to CONFIRMED."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_PAYMENT)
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
        await db_session.commit()

        res = await client.post(
            "/api/v1/payments/simulate",
            json={"booking_id": str(booking.id), "action": "succeeded"},
            headers=test_env["headers_customer"],
        )
        assert res.status_code == 200
        data = res.json()
        assert data["action"] == "succeeded"
        assert "signature_header" in data

        # Verify database transition to CONFIRMED
        await db_session.refresh(booking)
        await db_session.refresh(payment)
        assert booking.status == BookingStatus.CONFIRMED
        assert payment.status == PaymentStatus.SUCCEEDED

    async def test_25_simulate_failure_in_dev_environment(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 25: Simulation failure in development environment -> 200 OK, transitions booking to PAYMENT_FAILED."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_PAYMENT)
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
        await db_session.commit()

        res = await client.post(
            "/api/v1/payments/simulate",
            json={"booking_id": str(booking.id), "action": "failed", "failure_reason": "insufficient_funds"},
            headers=test_env["headers_customer"],
        )
        assert res.status_code == 200

        # Verify database transition to PAYMENT_FAILED
        await db_session.refresh(booking)
        await db_session.refresh(payment)
        assert booking.status == BookingStatus.PAYMENT_FAILED
        assert payment.status == PaymentStatus.FAILED

    async def test_26_simulate_blocked_in_production(self, client: AsyncClient, test_env, db_session: AsyncSession, monkeypatch):
        """Test 26: Simulation blocked in production environment (settings.ENVIRONMENT = 'production') -> 403 Forbidden."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_PAYMENT)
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
        await db_session.commit()

        # Monkeypatch environment to production
        monkeypatch.setattr(settings, "ENVIRONMENT", "production")

        res = await client.post(
            "/api/v1/payments/simulate",
            json={"booking_id": str(booking.id), "action": "succeeded"},
            headers=test_env["headers_customer"],
        )
        assert res.status_code == 403
        assert "disabled in production" in res.json().get("detail", "").lower()

    async def test_27_simulate_unauthorized_customer_forbidden(self, client: AsyncClient, test_env, db_session: AsyncSession):
        """Test 27: Simulation attempted by unauthorized customer -> 403 Forbidden."""
        booking = create_test_booking(test_env["customer"].id, test_env["resource"].id, BookingStatus.PENDING_PAYMENT)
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
        await db_session.commit()

        res = await client.post(
            "/api/v1/payments/simulate",
            json={"booking_id": str(booking.id), "action": "succeeded"},
            headers=test_env["headers_customer_b"],
        )
        assert res.status_code == 403
