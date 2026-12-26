"""
Live PostgreSQL Integration Tests for User PII Pseudonymization & Concurrency
(RESERVA v2.11 Sections 7.1.1, 13.2 & M5 Phase 4 Plan v2.3).
Covers:
- All 7 v2.11 §13.2 scenarios (adapted to direct bcrypt / verify_password)
- POST /api/v1/admin/users/{id}/erase end-to-end verification, idempotency, self-erasure guard
- Atomic rollback verification on mid-transaction failure
- Real two-connection concurrency races:
  * Erasure vs create_booking_hold
  * Erasure vs initiate_payment
  * Erasure vs rotate_refresh_token
  * Peer-admin mutual erasure (Admin A -> B vs Admin B -> A) deadlock-free serialization
  * Concurrent customer booking & payment requests remaining unblocked
"""
import asyncio
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from typing import AsyncGenerator, Dict, List
import uuid
from unittest.mock import AsyncMock

import bcrypt
from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenException
from app.core.security import create_access_token, hash_password, hash_token, verify_password
from app.db.session import async_session_factory
from app.main import app
from app.models.booking import Booking
from app.models.enums import BookingStatus, IdempotencyStatus, PaymentStatus, UserRole, WebhookEventStatus
from app.models.facility import Facility
from app.models.idempotency import IdempotencyRegistry
from app.models.operating_hours import OperatingHours
from app.models.payment import Payment, PaymentEvent
from app.models.pricing_rule import PricingRule
from app.models.refresh_token import RefreshToken
from app.models.resource import Resource
from app.models.user import User
from app.schemas.booking import BookingCreateRequest
from app.services import auth_service, booking_service, payment_service
from app.services.admin_service import pseudonymize_user_account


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


async def _create_user(
    db: AsyncSession,
    *,
    role: UserRole = UserRole.CUSTOMER,
    password: str = "SecurePassword123!",
    full_name: str = "Test PII User",
) -> Dict:
    uid = uuid.uuid4()
    email = f"erase_{role.value}_{uid.hex[:8]}@reserva-test.internal"
    user = User(
        id=uid,
        email=email,
        hashed_password=hash_password(password),
        full_name=full_name,
        role=role,
        is_active=True,
    )
    db.add(user)
    await db.commit()
    token = create_access_token(user_id=uid, email=email, role=role.value)
    return {
        "id": uid,
        "email": email,
        "password": password,
        "role": role,
        "headers": {"Authorization": f"Bearer {token}"},
    }


async def _setup_facility_env(db: AsyncSession, owner_id: uuid.UUID) -> Dict[str, uuid.UUID]:
    fid = uuid.uuid4()
    rid = uuid.uuid4()
    fac = Facility(
        id=fid,
        owner_id=owner_id,
        name=f"Erase Arena {fid.hex[:6]}",
        slug=f"erase-arena-{fid.hex[:6]}",
        sport_categories=["tennis"],
        timezone="UTC",
        hold_duration_minutes=15,
        is_active=True,
    )
    res = Resource(
        id=rid,
        facility_id=fid,
        name="Court 1",
        sport_type="tennis",
        slot_duration_minutes=60,
        is_active=True,
    )
    db.add_all([fac, res])
    await db.flush()

    for d in range(7):
        db.add(
            OperatingHours(
                id=uuid.uuid4(),
                facility_id=fid,
                day_of_week=d,
                is_closed=False,
                is_24_hours=True,
                open_time=None,
                close_time=None,
            )
        )
    db.add(
        PricingRule(
            id=uuid.uuid4(),
            resource_id=rid,
            name="Base",
            price_per_hour=Decimal("50.00"),
            priority=0,
        )
    )
    await db.commit()
    return {"facility_id": fid, "resource_id": rid}


async def _cleanup_all(
    db: AsyncSession,
    *,
    facility_ids: List[uuid.UUID],
    user_ids: List[uuid.UUID],
) -> None:
    if facility_ids:
        await db.execute(
            text(
                "DELETE FROM payment_events WHERE payment_id IN ("
                "  SELECT p.id FROM payments p "
                "  JOIN bookings b ON p.booking_id = b.id "
                "  JOIN resources r ON b.resource_id = r.id "
                "  WHERE r.facility_id = ANY(:fids)"
                ")"
            ),
            {"fids": facility_ids},
        )
        await db.execute(
            text(
                "DELETE FROM payments WHERE booking_id IN ("
                "  SELECT b.id FROM bookings b JOIN resources r ON b.resource_id = r.id "
                "  WHERE r.facility_id = ANY(:fids)"
                ")"
            ),
            {"fids": facility_ids},
        )
    if user_ids:
        await db.execute(
            text("DELETE FROM idempotency_registry WHERE customer_id = ANY(:uids)"),
            {"uids": user_ids},
        )
        await db.execute(
            text("DELETE FROM bookings WHERE customer_id = ANY(:uids)"),
            {"uids": user_ids},
        )
    if facility_ids:
        await db.execute(
            text(
                "DELETE FROM bookings WHERE resource_id IN ("
                "  SELECT id FROM resources WHERE facility_id = ANY(:fids)"
                ")"
            ),
            {"fids": facility_ids},
        )
        await db.execute(
            text(
                "DELETE FROM pricing_rules WHERE resource_id IN ("
                "  SELECT id FROM resources WHERE facility_id = ANY(:fids)"
                ")"
            ),
            {"fids": facility_ids},
        )
        await db.execute(
            text("DELETE FROM resources WHERE facility_id = ANY(:fids)"),
            {"fids": facility_ids},
        )
        await db.execute(
            text("DELETE FROM operating_hours WHERE facility_id = ANY(:fids)"),
            {"fids": facility_ids},
        )
        await db.execute(
            text("DELETE FROM blackout_dates WHERE facility_id = ANY(:fids)"),
            {"fids": facility_ids},
        )
        await db.execute(
            text("DELETE FROM facilities WHERE id = ANY(:fids)"),
            {"fids": facility_ids},
        )
    if user_ids:
        await db.execute(
            text("DELETE FROM refresh_tokens WHERE user_id = ANY(:uids)"),
            {"uids": user_ids},
        )
        await db.execute(
            text("DELETE FROM users WHERE id = ANY(:uids)"),
            {"uids": user_ids},
        )
    await db.commit()


# ==============================================================================
# v2.11 Section 13.2 Canonical Pseudonymization Scenarios (1 - 7)
# ==============================================================================


@pytest.mark.anyio
async def test_user_pseudonymization_with_booking_history(db_session: AsyncSession):
    owner = await _create_user(db_session, role=UserRole.OWNER)
    cust = await _create_user(db_session, password="SecurePassword123!", full_name="Alice Real")
    env = await _setup_facility_env(db_session, owner["id"])

    bid = uuid.uuid4()
    start_t = datetime.now(timezone.utc) + timedelta(days=2)
    booking = Booking(
        id=bid,
        customer_id=cust["id"],
        resource_id=env["resource_id"],
        time_range=Range(start_t, start_t + timedelta(hours=1), bounds="[)"),
        status=BookingStatus.CONFIRMED,
        total_price=Decimal("50.00"),
        idempotency_key=f"idem-hist-{bid.hex}",
        request_hash="h" * 64,
    )
    db_session.add(booking)
    await db_session.commit()

    try:
        uid = cust["id"]
        await pseudonymize_user_account(uid, db_session)

        user_row = (
            await db_session.execute(text("SELECT * FROM users WHERE id = :uid"), {"uid": uid})
        ).mappings().one()
        assert user_row["id"] == uid
        assert user_row["email"] == f"deleted_{uid}@anonymized.reserva.internal"
        assert user_row["full_name"] == "[Deleted User]"
        assert user_row["is_active"] is False
        assert user_row["hashed_password"].startswith("$2b$12$")
        assert bcrypt.checkpw(b"SecurePassword123!", user_row["hashed_password"].encode("utf-8")) is False
        assert verify_password("SecurePassword123!", user_row["hashed_password"]) is False
        assert "phone" not in user_row

        cnt = (
            await db_session.execute(
                text("SELECT count(*) FROM bookings WHERE customer_id = :uid"), {"uid": uid}
            )
        ).scalar()
        assert cnt >= 1
    finally:
        await _cleanup_all(
            db_session, facility_ids=[env["facility_id"]], user_ids=[cust["id"], owner["id"]]
        )


@pytest.mark.anyio
async def test_user_erasure_ephemeral_secret_unrecoverable(db_session: AsyncSession):
    user = await _create_user(db_session, password="InitialStrongPassword99!")
    try:
        uid = user["id"]
        await pseudonymize_user_account(uid, db_session)

        user_row = (
            await db_session.execute(text("SELECT * FROM users WHERE id = :uid"), {"uid": uid})
        ).mappings().one()
        for candidate in ["password", "secret", "deleted", "", "12345678", user["password"]]:
            assert verify_password(candidate, user_row["hashed_password"]) is False
    finally:
        await _cleanup_all(db_session, facility_ids=[], user_ids=[user["id"]])


@pytest.mark.anyio
async def test_user_erasure_revokes_all_refresh_tokens(db_session: AsyncSession):
    user = await _create_user(db_session)
    for idx in range(3):
        db_session.add(
            RefreshToken(
                id=uuid.uuid4(),
                user_id=user["id"],
                token_hash=hash_token(f"tok-{user['id'].hex}-{idx}"),
                csrf_token_hash=hash_token(f"csrf-{user['id'].hex}-{idx}"),
                family_id=uuid.uuid4(),
                expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            )
        )
    await db_session.commit()

    try:
        await pseudonymize_user_account(user["id"], db_session)
        active_tokens = (
            await db_session.execute(
                text("SELECT * FROM refresh_tokens WHERE user_id = :uid AND revoked_at IS NULL"),
                {"uid": user["id"]},
            )
        ).scalars().all()
        assert len(active_tokens) == 0
    finally:
        await _cleanup_all(db_session, facility_ids=[], user_ids=[user["id"]])


@pytest.mark.anyio
async def test_user_erasure_scrubs_booking_notes_and_cancellation_reason_pii(
    db_session: AsyncSession,
):
    owner = await _create_user(db_session, role=UserRole.OWNER)
    cust = await _create_user(db_session)
    env = await _setup_facility_env(db_session, owner["id"])

    bid = uuid.uuid4()
    start_t = datetime.now(timezone.utc) + timedelta(days=3)
    db_session.add(
        Booking(
            id=bid,
            customer_id=cust["id"],
            resource_id=env["resource_id"],
            time_range=Range(start_t, start_t + timedelta(hours=1), bounds="[)"),
            status=BookingStatus.CANCELLED,
            total_price=Decimal("50.00"),
            idempotency_key=f"idem-notes-{bid.hex}",
            request_hash="n" * 64,
            notes="Call me at +1-555-0199 before arriving",
            cancelled_at=datetime.now(timezone.utc),
            cancellation_reason="Family emergency, email me at alice@private.org",
        )
    )
    await db_session.commit()

    try:
        await pseudonymize_user_account(cust["id"], db_session)
        row = (
            await db_session.execute(
                text(
                    "SELECT notes, cancellation_reason, status, total_price "
                    "FROM bookings WHERE customer_id = :uid"
                ),
                {"uid": cust["id"]},
            )
        ).mappings().one()
        assert row["notes"] == "[Contact Info Scrubbed]"
        assert row["cancellation_reason"] == "[Cancellation Reason Scrubbed]"
        assert row["status"] == "cancelled"
        assert Decimal(row["total_price"]) == Decimal("50.00")
    finally:
        await _cleanup_all(
            db_session, facility_ids=[env["facility_id"]], user_ids=[cust["id"], owner["id"]]
        )


@pytest.mark.anyio
async def test_user_pseudonymization_preserves_idempotency_reservations(
    db_session: AsyncSession,
):
    cust = await _create_user(db_session)
    key = f"idem-preserve-{cust['id'].hex[:8]}"
    db_session.add(
        IdempotencyRegistry(
            id=uuid.uuid4(),
            customer_id=cust["id"],
            idempotency_key=key,
            request_hash="r" * 64,
            status=IdempotencyStatus.ACTIVE,
        )
    )
    await db_session.commit()

    try:
        uid = cust["id"]
        await pseudonymize_user_account(uid, db_session)

        reg_row = (
            await db_session.execute(
                text("SELECT * FROM idempotency_registry WHERE customer_id = :uid"),
                {"uid": uid},
            )
        ).mappings().one()
        assert reg_row["customer_id"] == uid
        assert reg_row["idempotency_key"] == key

        with pytest.raises(IntegrityError):
            await db_session.execute(
                text(
                    "INSERT INTO idempotency_registry (id, customer_id, idempotency_key, request_hash) "
                    "VALUES (:id, :uid, :key, 'hash')"
                ),
                {"id": uuid.uuid4(), "uid": uid, "key": key},
            )
            await db_session.commit()
        await db_session.rollback()
    finally:
        await _cleanup_all(db_session, facility_ids=[], user_ids=[cust["id"]])


@pytest.mark.anyio
async def test_user_pseudonymized_email_uniqueness_no_collision(db_session: AsyncSession):
    u1 = await _create_user(db_session)
    u2 = await _create_user(db_session)
    try:
        await pseudonymize_user_account(u1["id"], db_session)
        await pseudonymize_user_account(u2["id"], db_session)

        rows = (
            await db_session.execute(
                text("SELECT id, email FROM users WHERE id IN (:id1, :id2)"),
                {"id1": u1["id"], "id2": u2["id"]},
            )
        ).mappings().all()
        by_id = {r["id"]: r["email"] for r in rows}
        assert len(by_id) == 2
        assert by_id[u1["id"]] != by_id[u2["id"]]
        assert by_id[u1["id"]] == f"deleted_{u1['id']}@anonymized.reserva.internal"
        assert by_id[u2["id"]] == f"deleted_{u2['id']}@anonymized.reserva.internal"
    finally:
        await _cleanup_all(db_session, facility_ids=[], user_ids=[u1["id"], u2["id"]])


@pytest.mark.anyio
async def test_user_hard_delete_blocked_by_restrict(db_session: AsyncSession):
    owner = await _create_user(db_session, role=UserRole.OWNER)
    cust = await _create_user(db_session)
    env = await _setup_facility_env(db_session, owner["id"])

    bid = uuid.uuid4()
    start_t = datetime.now(timezone.utc) + timedelta(days=4)
    db_session.add(
        Booking(
            id=bid,
            customer_id=cust["id"],
            resource_id=env["resource_id"],
            time_range=Range(start_t, start_t + timedelta(hours=1), bounds="[)"),
            status=BookingStatus.CONFIRMED,
            total_price=Decimal("50.00"),
            idempotency_key=f"idem-rest-{bid.hex}",
            request_hash="x" * 64,
        )
    )
    await db_session.commit()

    try:
        with pytest.raises(IntegrityError):
            await db_session.execute(
                text("DELETE FROM users WHERE id = :uid"), {"uid": cust["id"]}
            )
            await db_session.commit()
        await db_session.rollback()
    finally:
        await _cleanup_all(
            db_session, facility_ids=[env["facility_id"]], user_ids=[cust["id"], owner["id"]]
        )


# ==============================================================================
# Endpoint, Ledger Preservation, Idempotency, Rollback & Self-Guard Tests
# ==============================================================================


@pytest.mark.anyio
async def test_post_admin_erase_endpoint_e2e_preserves_ledgers_and_is_idempotent(
    client: AsyncClient, db_session: AsyncSession
):
    admin = await _create_user(db_session, role=UserRole.ADMIN)
    owner = await _create_user(db_session, role=UserRole.OWNER)
    cust = await _create_user(db_session, password="CustomerLoginPass123!", full_name="Jane Private")
    env = await _setup_facility_env(db_session, owner["id"])

    # Login customer to create refresh token + session
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": cust["email"], "password": cust["password"]},
    )
    assert login_res.status_code == 200
    rt_cookie = login_res.cookies.get("refresh_token")
    csrf_cookie = login_res.cookies.get("csrf_token")
    cust_jwt = login_res.json()["access_token"]

    # Seed Booking + Idempotency + Payment + PaymentEvent
    bid = uuid.uuid4()
    pid = uuid.uuid4()
    ev_id = f"evt_erase_{bid.hex[:8]}"
    start_t = datetime.now(timezone.utc) + timedelta(days=5)
    db_session.add(
        Booking(
            id=bid,
            customer_id=cust["id"],
            resource_id=env["resource_id"],
            time_range=Range(start_t, start_t + timedelta(hours=1), bounds="[)"),
            status=BookingStatus.CANCELLED,
            total_price=Decimal("50.00"),
            idempotency_key=f"idem-e2e-{bid.hex}",
            request_hash="e" * 64,
            notes="Contact phone 555-8888",
            cancellation_reason="Call Jane at 555-8888",
        )
    )
    await db_session.flush()
    db_session.add(
        IdempotencyRegistry(
            id=uuid.uuid4(),
            customer_id=cust["id"],
            idempotency_key=f"idem-e2e-{bid.hex}",
            request_hash="e" * 64,
            booking_id=bid,
            status=IdempotencyStatus.ACTIVE,
        )
    )
    db_session.add(
        Payment(
            id=pid,
            booking_id=bid,
            amount=Decimal("50.00"),
            currency="USD",
            status=PaymentStatus.REFUNDED,
            idempotency_key=f"pay-e2e-{bid.hex}",
            processed_at=datetime.now(timezone.utc),
        )
    )
    await db_session.flush()
    db_session.add(
        PaymentEvent(
            id=uuid.uuid4(),
            payment_id=pid,
            provider_event_id=ev_id,
            event_type="payment.succeeded",
            status=WebhookEventStatus.PROCESSED,
            payload={"event_id": ev_id},
            payload_hash="p" * 64,
        )
    )
    await db_session.commit()

    try:
        # 1. Self-erasure & unknown user guards
        self_res = await client.post(
            f"/api/v1/admin/users/{admin['id']}/erase",
            headers=admin["headers"],
        )
        assert self_res.status_code == 409
        assert (
            await client.post(
                f"/api/v1/admin/users/{uuid.uuid4()}/erase",
                headers=admin["headers"],
            )
        ).status_code == 404

        # 2. First erasure call -> 200 OK
        res1 = await client.post(
            f"/api/v1/admin/users/{cust['id']}/erase",
            headers=admin["headers"],
        )
        assert res1.status_code == 200
        body1 = res1.json()
        assert body1["user_id"] == str(cust["id"])
        assert body1["email"] == f"deleted_{cust['id']}@anonymized.reserva.internal"
        assert body1["full_name"] == "[Deleted User]"
        assert body1["is_active"] is False
        assert body1["tokens_revoked_count"] == 1
        assert body1["notes_scrubbed_count"] == 1
        assert body1["cancellation_reasons_scrubbed_count"] == 1

        # Verify all relational ledgers & tokens in PostgreSQL
        b_row = (
            await db_session.execute(
                text("SELECT id, notes, cancellation_reason FROM bookings WHERE id = :bid"),
                {"bid": bid},
            )
        ).mappings().one()
        assert b_row["notes"] == "[Contact Info Scrubbed]"
        assert b_row["cancellation_reason"] == "[Cancellation Reason Scrubbed]"

        assert (
            await db_session.execute(text("SELECT count(*) FROM payments WHERE id = :pid"), {"pid": pid})
        ).scalar_one() == 1
        assert (
            await db_session.execute(
                text("SELECT count(*) FROM payment_events WHERE payment_id = :pid"), {"pid": pid}
            )
        ).scalar_one() == 1
        assert (
            await db_session.execute(
                text("SELECT count(*) FROM idempotency_registry WHERE customer_id = :uid"),
                {"uid": cust["id"]},
            )
        ).scalar_one() == 1

        # Auth attempts rejected
        assert (
            await client.post(
                "/api/v1/auth/login",
                json={"email": cust["email"], "password": cust["password"]},
            )
        ).status_code == 401
        assert (
            await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {cust_jwt}"})
        ).status_code == 401
        assert (
            await client.post(
                "/api/v1/auth/refresh",
                cookies={"refresh_token": rt_cookie, "csrf_token": csrf_cookie},
                headers={"X-CSRF-Token": csrf_cookie},
            )
        ).status_code == 401

        # 3. Repeated erasure call -> idempotent 200 OK with 0 newly scrubbed/revoked
        res2 = await client.post(
            f"/api/v1/admin/users/{cust['id']}/erase",
            headers=admin["headers"],
        )
        assert res2.status_code == 200
        body2 = res2.json()
        assert body2["email"] == body1["email"]
        assert body2["full_name"] == "[Deleted User]"
        assert body2["tokens_revoked_count"] == 0
        assert body2["notes_scrubbed_count"] == 0
        assert body2["cancellation_reasons_scrubbed_count"] == 0
    finally:
        await _cleanup_all(
            db_session,
            facility_ids=[env["facility_id"]],
            user_ids=[admin["id"], owner["id"], cust["id"]],
        )


@pytest.mark.anyio
async def test_erasure_atomic_rollback_on_failure(db_session: AsyncSession, monkeypatch):
    cust = await _create_user(db_session, full_name="Rollback Target")
    original_email = cust["email"]

    async with async_session_factory() as fail_session:
        original_execute = fail_session.execute
        call_count = 0

        async def _failing_execute(stmt, *args, **kwargs):
            nonlocal call_count
            call_count += 1
            # Fail after locking user & executing refresh_tokens revoke update
            if call_count == 3:
                raise RuntimeError("Simulated DB write failure mid-erasure")
            return await original_execute(stmt, *args, **kwargs)

        monkeypatch.setattr(fail_session, "execute", _failing_execute)
        with pytest.raises(RuntimeError, match="Simulated DB write failure"):
            await pseudonymize_user_account(cust["id"], fail_session)

    try:
        async with async_session_factory() as verify_session:
            row = (
                await verify_session.execute(
                    text("SELECT email, full_name, is_active FROM users WHERE id = :uid"),
                    {"uid": cust["id"]},
                )
            ).mappings().one()
            assert row["email"] == original_email
            assert row["full_name"] == "Rollback Target"
            assert row["is_active"] is True
    finally:
        await _cleanup_all(db_session, facility_ids=[], user_ids=[cust["id"]])


# ==============================================================================
# Real Multi-Connection Concurrency & Peer-Admin Deadlock Tests
# ==============================================================================


@pytest.mark.anyio
async def test_concurrent_erasure_blocks_booking_creation(db_session: AsyncSession):
    owner = await _create_user(db_session, role=UserRole.OWNER)
    cust = await _create_user(db_session)
    env = await _setup_facility_env(db_session, owner["id"])

    start_t = (datetime.now(timezone.utc) + timedelta(days=6)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    req = BookingCreateRequest(
        resource_id=env["resource_id"],
        start_time=start_t,
        end_time=start_t + timedelta(hours=1),
        idempotency_key=f"conc-book-{uuid.uuid4().hex}",
        notes="Concurrent PII note",
    )

    try:
        erase_holding_lock = asyncio.Event()
        booking_started = asyncio.Event()

        async def admin_erasure_tx():
            async with async_session_factory() as s1:
                await s1.execute(
                    text("SELECT id FROM users WHERE id = :uid FOR UPDATE"),
                    {"uid": cust["id"]},
                )
                erase_holding_lock.set()
                await asyncio.wait_for(booking_started.wait(), timeout=10.0)
                await asyncio.sleep(0.1)
                await pseudonymize_user_account(cust["id"], s1)

        async def customer_booking_tx():
            await asyncio.wait_for(erase_holding_lock.wait(), timeout=10.0)
            booking_started.set()
            async with async_session_factory() as s2:
                with pytest.raises(ForbiddenException):
                    await booking_service.create_booking_hold(s2, cust["id"], req)

        await asyncio.wait_for(
            asyncio.gather(admin_erasure_tx(), customer_booking_tx()),
            timeout=15.0,
        )

        # Verify zero bookings created after erasure committed
        booking_cnt = (
            await db_session.execute(
                text("SELECT count(*) FROM bookings WHERE customer_id = :uid"),
                {"uid": cust["id"]},
            )
        ).scalar_one()
        assert booking_cnt == 0
    finally:
        await _cleanup_all(
            db_session, facility_ids=[env["facility_id"]], user_ids=[cust["id"], owner["id"]]
        )


@pytest.mark.anyio
async def test_concurrent_erasure_blocks_payment_initiation(db_session: AsyncSession):
    owner = await _create_user(db_session, role=UserRole.OWNER)
    cust = await _create_user(db_session)
    env = await _setup_facility_env(db_session, owner["id"])

    bid = uuid.uuid4()
    start_t = datetime.now(timezone.utc) + timedelta(days=7)
    db_session.add(
        Booking(
            id=bid,
            customer_id=cust["id"],
            resource_id=env["resource_id"],
            time_range=Range(start_t, start_t + timedelta(hours=1), bounds="[)"),
            status=BookingStatus.PENDING_HOLD,
            total_price=Decimal("50.00"),
            idempotency_key=f"conc-pay-{bid.hex}",
            request_hash="y" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        )
    )
    await db_session.commit()

    try:
        erase_holding_lock = asyncio.Event()
        payment_started = asyncio.Event()

        async def admin_erasure_tx():
            async with async_session_factory() as s1:
                await s1.execute(
                    text("SELECT id FROM users WHERE id = :uid FOR UPDATE"),
                    {"uid": cust["id"]},
                )
                erase_holding_lock.set()
                await asyncio.wait_for(payment_started.wait(), timeout=10.0)
                await asyncio.sleep(0.1)
                await pseudonymize_user_account(cust["id"], s1)

        async def customer_payment_tx():
            await asyncio.wait_for(erase_holding_lock.wait(), timeout=10.0)
            payment_started.set()
            async with async_session_factory() as s2:
                with pytest.raises(ForbiddenException):
                    await payment_service.initiate_payment(s2, bid, cust["id"])

        await asyncio.wait_for(
            asyncio.gather(admin_erasure_tx(), customer_payment_tx()),
            timeout=15.0,
        )

        pay_cnt = (
            await db_session.execute(
                text("SELECT count(*) FROM payments WHERE booking_id = :bid"), {"bid": bid}
            )
        ).scalar_one()
        b_status = (
            await db_session.execute(
                text("SELECT status FROM bookings WHERE id = :bid"), {"bid": bid}
            )
        ).scalar_one()
        assert pay_cnt == 0
        assert b_status == "pending_hold"
    finally:
        await _cleanup_all(
            db_session, facility_ids=[env["facility_id"]], user_ids=[cust["id"], owner["id"]]
        )


@pytest.mark.anyio
async def test_concurrent_erasure_and_refresh_token_rotation_revokes_all(
    db_session: AsyncSession,
):
    # Case A: Erasure holds User FOR UPDATE first -> concurrent rotation aborts with 401
    user_a = await _create_user(db_session)
    rt_a_plain = f"rt_a_{uuid.uuid4().hex}"
    csrf_a_plain = f"csrf_a_{uuid.uuid4().hex}"
    db_session.add(
        RefreshToken(
            id=uuid.uuid4(),
            user_id=user_a["id"],
            token_hash=hash_token(rt_a_plain),
            csrf_token_hash=hash_token(csrf_a_plain),
            family_id=uuid.uuid4(),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        )
    )
    await db_session.commit()

    # Case B: Refresh rotation holds User FOR SHARE first -> issues R2 -> waiting erasure unblocks and revokes R2 too!
    user_b = await _create_user(db_session)
    rt_b_plain = f"rt_b_{uuid.uuid4().hex}"
    csrf_b_plain = f"csrf_b_{uuid.uuid4().hex}"
    db_session.add(
        RefreshToken(
            id=uuid.uuid4(),
            user_id=user_b["id"],
            token_hash=hash_token(rt_b_plain),
            csrf_token_hash=hash_token(csrf_b_plain),
            family_id=uuid.uuid4(),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        )
    )
    await db_session.commit()

    try:
        # Case A execution
        lock_a = asyncio.Event()
        rot_a_started = asyncio.Event()

        async def erase_first_a():
            async with async_session_factory() as s1:
                await s1.execute(
                    text("SELECT id FROM users WHERE id = :uid FOR UPDATE"),
                    {"uid": user_a["id"]},
                )
                lock_a.set()
                await asyncio.wait_for(rot_a_started.wait(), timeout=10.0)
                await asyncio.sleep(0.1)
                await pseudonymize_user_account(user_a["id"], s1)

        async def rotate_second_a():
            await asyncio.wait_for(lock_a.wait(), timeout=10.0)
            rot_a_started.set()
            async with async_session_factory() as s2:
                from fastapi import HTTPException

                with pytest.raises(HTTPException) as exc:
                    await auth_service.rotate_refresh_token(rt_a_plain, csrf_a_plain, s2)
                assert exc.value.status_code == 401

        await asyncio.wait_for(asyncio.gather(erase_first_a(), rotate_second_a()), timeout=15.0)
        assert (
            await db_session.execute(
                text("SELECT count(*) FROM refresh_tokens WHERE user_id = :uid"),
                {"uid": user_a["id"]},
            )
        ).scalar_one() == 1

        # Case B execution (rotation holds FOR SHARE, erasure waits for FOR UPDATE)
        share_b = asyncio.Event()
        erase_b_started = asyncio.Event()

        async def rotate_first_b():
            async with async_session_factory() as s1:
                await s1.execute(
                    text("SELECT id FROM users WHERE id = :uid FOR SHARE"),
                    {"uid": user_b["id"]},
                )
                share_b.set()
                await asyncio.wait_for(erase_b_started.wait(), timeout=10.0)
                await asyncio.sleep(0.1)
                new_at, new_rt, _ = await auth_service.rotate_refresh_token(
                    rt_b_plain, csrf_b_plain, s1
                )
                assert new_at and new_rt

        async def erase_second_b():
            await asyncio.wait_for(share_b.wait(), timeout=10.0)
            erase_b_started.set()
            async with async_session_factory() as s2:
                await pseudonymize_user_account(user_b["id"], s2)

        await asyncio.wait_for(asyncio.gather(rotate_first_b(), erase_second_b()), timeout=15.0)

        # Both original R1 and rotated R2 must be revoked!
        total_b_tokens = (
            await db_session.execute(
                text("SELECT count(*) FROM refresh_tokens WHERE user_id = :uid"),
                {"uid": user_b["id"]},
            )
        ).scalar_one()
        active_b_tokens = (
            await db_session.execute(
                text(
                    "SELECT count(*) FROM refresh_tokens WHERE user_id = :uid AND revoked_at IS NULL"
                ),
                {"uid": user_b["id"]},
            )
        ).scalar_one()
        assert total_b_tokens == 2
        assert active_b_tokens == 0
    finally:
        await _cleanup_all(db_session, facility_ids=[], user_ids=[user_a["id"], user_b["id"]])


@pytest.mark.anyio
async def test_concurrent_peer_admin_mutual_erasure_no_deadlock_and_customer_traffic_unblocked(
    client: AsyncClient, db_session: AsyncSession
):
    admin_a = await _create_user(db_session, role=UserRole.ADMIN, full_name="Admin A")
    admin_b = await _create_user(db_session, role=UserRole.ADMIN, full_name="Admin B")
    owner = await _create_user(db_session, role=UserRole.OWNER, full_name="Normal Owner")
    cust_1 = await _create_user(db_session, role=UserRole.CUSTOMER, full_name="Cust 1")
    cust_2 = await _create_user(db_session, role=UserRole.CUSTOMER, full_name="Cust 2")
    env = await _setup_facility_env(db_session, owner["id"])

    # Create 2 parallel resources/slots for unrelated customer traffic verification
    res2 = Resource(
        id=uuid.uuid4(),
        facility_id=env["facility_id"],
        name="Court 2",
        sport_type="tennis",
        slot_duration_minutes=60,
        is_active=True,
    )
    db_session.add(res2)
    await db_session.flush()
    db_session.add(
        PricingRule(
            id=uuid.uuid4(),
            resource_id=res2.id,
            name="Base 2",
            price_per_hour=Decimal("50.00"),
            priority=0,
        )
    )
    await db_session.commit()

    slot_start = (datetime.now(timezone.utc) + timedelta(days=8)).replace(
        hour=14, minute=0, second=0, microsecond=0
    )

    try:
        # 1. HTTP race: Admin A -> erase B while Admin B -> erase A,
        #    concurrently with two ordinary customer booking + payment flows!
        async def book_and_pay(cust_dict: Dict, resource_id: uuid.UUID, idx: int) -> int:
            b_res = await client.post(
                "/api/v1/bookings",
                json={
                    "resource_id": str(resource_id),
                    "start_time": slot_start.isoformat(),
                    "end_time": (slot_start + timedelta(hours=1)).isoformat(),
                    "idempotency_key": f"peer-cust-{idx}-{uuid.uuid4().hex}",
                },
                headers=cust_dict["headers"],
            )
            assert b_res.status_code == 201
            p_res = await client.post(
                "/api/v1/payments/initiate",
                json={"booking_id": b_res.json()["id"]},
                headers=cust_dict["headers"],
            )
            return p_res.status_code

        res_a_erases_b, res_b_erases_a, pay1_status, pay2_status = await asyncio.wait_for(
            asyncio.gather(
                client.post(
                    f"/api/v1/admin/users/{admin_b['id']}/erase",
                    headers=admin_a["headers"],
                ),
                client.post(
                    f"/api/v1/admin/users/{admin_a['id']}/erase",
                    headers=admin_b["headers"],
                ),
                book_and_pay(cust_1, env["resource_id"], 1),
                book_and_pay(cust_2, res2.id, 2),
            ),
            timeout=15.0,
        )

        # Both customer booking+payment flows succeed without interference
        assert pay1_status == 201
        assert pay2_status == 201

        # Peer-admin mutual erasure: ZERO 500/deadlock; exactly 1 wins (200) and 1 fails (401)
        statuses = sorted([res_a_erases_b.status_code, res_b_erases_a.status_code])
        assert statuses == [200, 401], (
            f"Expected [200, 401], got {[res_a_erases_b.status_code, res_b_erases_a.status_code]}"
        )

        rows = (
            await db_session.execute(
                text("SELECT id, is_active FROM users WHERE id IN (:a, :b)"),
                {"a": admin_a["id"], "b": admin_b["id"]},
            )
        ).mappings().all()
        active_flags = [r["is_active"] for r in rows]
        assert sorted(active_flags) == [False, True]
    finally:
        await _cleanup_all(
            db_session,
            facility_ids=[env["facility_id"]],
            user_ids=[admin_a["id"], admin_b["id"], owner["id"], cust_1["id"], cust_2["id"]],
        )
