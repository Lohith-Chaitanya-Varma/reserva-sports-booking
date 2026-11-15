"""
Live PostgreSQL Integration Tests for Booking Engine & Concurrency Control (Milestone 4).
Adheres to RESERVA v2.11 Sections 7.7, 8, 10, 11, and 14.
"""
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import AsyncGenerator, Dict
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.db.session import async_session_factory
from app.main import app
from app.models.booking import Booking
from app.models.enums import BookingStatus, UserRole
from app.models.user import User


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_factory() as session:
        yield session


@pytest.fixture(autouse=True)
async def cleanup_db_engine():
    yield
    from app.db.session import engine
    await engine.dispose()


@pytest.fixture
async def owner_user(db_session: AsyncSession) -> AsyncGenerator[Dict, None]:
    uid = uuid.uuid4()
    suffix = uid.hex[:8]
    user = User(
        id=uid,
        email=f"owner_book_{suffix}@reserva-test.com",
        hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
        full_name=f"Owner Book {suffix}",
        role=UserRole.OWNER,
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    token = create_access_token(user_id=uid, email=user.email, role=user.role.value)
    yield {
        "id": uid,
        "email": user.email,
        "role": UserRole.OWNER,
        "headers": {"Authorization": f"Bearer {token}"},
    }

    try:
        await db_session.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": uid})
        await db_session.commit()
    except Exception:
        await db_session.rollback()


@pytest.fixture
async def second_owner_user(db_session: AsyncSession) -> AsyncGenerator[Dict, None]:
    uid = uuid.uuid4()
    suffix = uid.hex[:8]
    user = User(
        id=uid,
        email=f"owner2_book_{suffix}@reserva-test.com",
        hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
        full_name=f"Owner Two Book {suffix}",
        role=UserRole.OWNER,
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    token = create_access_token(user_id=uid, email=user.email, role=user.role.value)
    yield {
        "id": uid,
        "email": user.email,
        "role": UserRole.OWNER,
        "headers": {"Authorization": f"Bearer {token}"},
    }

    try:
        await db_session.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": uid})
        await db_session.commit()
    except Exception:
        await db_session.rollback()


@pytest.fixture
async def customer_user(db_session: AsyncSession) -> AsyncGenerator[Dict, None]:
    uid = uuid.uuid4()
    suffix = uid.hex[:8]
    user = User(
        id=uid,
        email=f"cust_book_{suffix}@reserva-test.com",
        hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
        full_name=f"Customer Book {suffix}",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    token = create_access_token(user_id=uid, email=user.email, role=user.role.value)
    yield {
        "id": uid,
        "email": user.email,
        "role": UserRole.CUSTOMER,
        "headers": {"Authorization": f"Bearer {token}"},
    }

    try:
        await db_session.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": uid})
        await db_session.commit()
    except Exception:
        await db_session.rollback()


@pytest.fixture
async def second_customer_user(db_session: AsyncSession) -> AsyncGenerator[Dict, None]:
    uid = uuid.uuid4()
    suffix = uid.hex[:8]
    user = User(
        id=uid,
        email=f"cust2_book_{suffix}@reserva-test.com",
        hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
        full_name=f"Customer Two Book {suffix}",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    token = create_access_token(user_id=uid, email=user.email, role=user.role.value)
    yield {
        "id": uid,
        "email": user.email,
        "role": UserRole.CUSTOMER,
        "headers": {"Authorization": f"Bearer {token}"},
    }

    try:
        await db_session.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": uid})
        await db_session.commit()
    except Exception:
        await db_session.rollback()


async def setup_facility_and_resource(client: AsyncClient, owner: Dict):
    """Helper to create a fully configured facility, hours, resource, and pricing rule."""
    f_res = await client.post(
        "/api/v1/facilities",
        json={
            "name": "Metro Arena",
            "sport_categories": ["tennis"],
            "city": "London",
            "timezone": "UTC",
            "hold_duration_minutes": 15,
        },
        headers=owner["headers"],
    )
    assert f_res.status_code == 201
    fid = f_res.json()["id"]

    # Operating hours: 08:00 to 22:00 UTC daily
    hours_payload = {
        "hours": [
            {"day_of_week": d, "is_closed": False, "is_24_hours": False, "open_time": "08:00:00", "close_time": "22:00:00"}
            for d in range(7)
        ]
    }
    await client.put(f"/api/v1/facilities/{fid}/hours", json=hours_payload, headers=owner["headers"])

    # Resource: Tennis Court 1 (60 min slot)
    r_res = await client.post(
        f"/api/v1/facilities/{fid}/resources",
        json={"name": "Tennis Court 1", "sport_type": "tennis", "slot_duration_minutes": 60},
        headers=owner["headers"],
    )
    assert r_res.status_code == 201
    rid = r_res.json()["id"]

    # Pricing rule: $40.00/hr
    p_res = await client.post(
        f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules",
        json={"name": "Standard Rate", "price_per_hour": 40.00, "priority": 0},
        headers=owner["headers"],
    )
    assert p_res.status_code == 201

    return fid, rid


@pytest.mark.anyio
async def test_create_booking_hold_success(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession
):
    """Verifies successful booking hold creation with authoritative idempotency and pricing."""
    fid, rid = await setup_facility_and_resource(client, owner_user)

    try:
        # Customer creates a hold: 2026-06-15 10:00:00 to 11:00:00 UTC
        payload = {
            "resource_id": rid,
            "start_time": "2026-06-15T10:00:00Z",
            "end_time": "2026-06-15T11:00:00Z",
            "idempotency_key": f"key-hold-{uuid.uuid4().hex[:8]}",
            "notes": "Tournament warmup",
        }
        res = await client.post("/api/v1/bookings", json=payload, headers=customer_user["headers"])
        assert res.status_code == 201
        data = res.json()
        assert data["status"] == "pending_hold"
        assert Decimal(data["total_price"]) == Decimal("40.00")
        assert data["notes"] == "Tournament warmup"
        assert data["expires_at"] is not None

        bid = data["id"]
        # Verify single customer listing
        list_res = await client.get("/api/v1/bookings", headers=customer_user["headers"])
        assert list_res.status_code == 200
        assert any(b["id"] == bid for b in list_res.json()["items"])

    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_create_booking_hold_idempotency_replay(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession
):
    """Verifies that duplicate requests with identical parameters replay the original booking."""
    fid, rid = await setup_facility_and_resource(client, owner_user)
    idem_key = f"key-replay-{uuid.uuid4().hex[:8]}"

    try:
        payload = {
            "resource_id": rid,
            "start_time": "2026-06-15T12:00:00Z",
            "end_time": "2026-06-15T13:00:00Z",
            "idempotency_key": idem_key,
            "notes": "Semi-final",
        }
        res1 = await client.post("/api/v1/bookings", json=payload, headers=customer_user["headers"])
        assert res1.status_code == 201
        bid1 = res1.json()["id"]

        # Duplicate request with identical payload
        res2 = await client.post("/api/v1/bookings", json=payload, headers=customer_user["headers"])
        assert res2.status_code in (200, 201)
        bid2 = res2.json()["id"]
        assert bid1 == bid2

        # Verify exactly one row in bookings table
        count = (await db_session.execute(
            text("SELECT count(*) FROM bookings WHERE idempotency_key = :key"), {"key": idem_key}
        )).scalar()
        assert count == 1

    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_create_booking_hold_idempotency_mismatch_returns_422(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession
):
    """Verifies parameter mismatch with identical idempotency key returns HTTP 422."""
    fid, rid = await setup_facility_and_resource(client, owner_user)
    idem_key = f"key-mismatch-{uuid.uuid4().hex[:8]}"

    try:
        payload1 = {
            "resource_id": rid,
            "start_time": "2026-06-15T14:00:00Z",
            "end_time": "2026-06-15T15:00:00Z",
            "idempotency_key": idem_key,
            "notes": "Original notes",
        }
        res1 = await client.post("/api/v1/bookings", json=payload1, headers=customer_user["headers"])
        assert res1.status_code == 201

        # Mismatched notes with same key
        payload2 = dict(payload1, notes="Tampered notes")
        res2 = await client.post("/api/v1/bookings", json=payload2, headers=customer_user["headers"])
        assert res2.status_code == 422
        assert "different request parameters" in res2.json()["detail"].lower()

    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_create_booking_hold_double_booking_conflict_returns_409(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, second_customer_user: Dict, db_session: AsyncSession
):
    """Verifies PostgreSQL GiST exclusion constraint blocks overlapping slot reservation with 409."""
    fid, rid = await setup_facility_and_resource(client, owner_user)

    try:
        # Customer 1 books 16:00 to 17:00
        res1 = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": "2026-06-15T16:00:00Z",
                "end_time": "2026-06-15T17:00:00Z",
                "idempotency_key": f"key-c1-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert res1.status_code == 201

        # Customer 2 attempts to book overlapping slot (16:00 to 17:00)
        res2 = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": "2026-06-15T16:00:00Z",
                "end_time": "2026-06-15T17:00:00Z",
                "idempotency_key": f"key-c2-{uuid.uuid4().hex[:8]}",
            },
            headers=second_customer_user["headers"],
        )
        assert res2.status_code == 409
        assert "no longer available" in res2.json()["detail"].lower()

    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id IN (:c1, :c2)"), {"c1": customer_user["id"], "c2": second_customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_mechanism_a_synchronous_expired_hold_sweep(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, second_customer_user: Dict, db_session: AsyncSession
):
    """Verifies that Mechanism A expires stale holds within the transaction, freeing the slot immediately."""
    fid, rid = await setup_facility_and_resource(client, owner_user)

    try:
        # 1. Create a hold with Customer 1
        res1 = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": "2026-06-15T18:00:00Z",
                "end_time": "2026-06-15T19:00:00Z",
                "idempotency_key": f"key-stale-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert res1.status_code == 201
        bid1 = res1.json()["id"]

        # 2. Artificially expire the hold in the database (expires_at in past)
        await db_session.execute(
            text("UPDATE bookings SET expires_at = NOW() - INTERVAL '5 minutes' WHERE id = :bid"),
            {"bid": bid1},
        )
        await db_session.commit()

        # 3. Customer 2 books the exact same slot -> Mechanism A sweeps stale hold, insert succeeds!
        res2 = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": "2026-06-15T18:00:00Z",
                "end_time": "2026-06-15T19:00:00Z",
                "idempotency_key": f"key-fresh-{uuid.uuid4().hex[:8]}",
            },
            headers=second_customer_user["headers"],
        )
        assert res2.status_code == 201

        # 4. Verify first booking is now marked EXPIRED
        status1 = (await db_session.execute(
            text("SELECT status FROM bookings WHERE id = :bid"), {"bid": bid1}
        )).scalar()
        assert status1 == "expired"

    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id IN (:c1, :c2)"), {"c1": customer_user["id"], "c2": second_customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_booking_cancellation_and_slot_release(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, second_customer_user: Dict, db_session: AsyncSession
):
    """Verifies that booking cancellation frees the exclusion constraint slot for rebooking."""
    fid, rid = await setup_facility_and_resource(client, owner_user)

    try:
        # Customer 1 books slot
        res1 = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": "2026-06-15T20:00:00Z",
                "end_time": "2026-06-15T21:00:00Z",
                "idempotency_key": f"key-cancel-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert res1.status_code == 201
        bid = res1.json()["id"]

        # Customer 1 cancels the booking
        cancel_res = await client.post(
            f"/api/v1/bookings/{bid}/cancel",
            json={"cancellation_reason": "Injury"},
            headers=customer_user["headers"],
        )
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "cancelled"
        assert cancel_res.json()["cancellation_reason"] == "Injury"

        # Customer 2 books the freed slot -> Must succeed!
        res2 = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": "2026-06-15T20:00:00Z",
                "end_time": "2026-06-15T21:00:00Z",
                "idempotency_key": f"key-takeover-{uuid.uuid4().hex[:8]}",
            },
            headers=second_customer_user["headers"],
        )
        assert res2.status_code == 201

    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id IN (:c1, :c2)"), {"c1": customer_user["id"], "c2": second_customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_booking_tenant_and_customer_isolation(
    client: AsyncClient,
    owner_user: Dict,
    second_owner_user: Dict,
    customer_user: Dict,
    second_customer_user: Dict,
    db_session: AsyncSession,
):
    """Verifies RBAC and multi-tenant isolation across bookings endpoints."""
    fid, rid = await setup_facility_and_resource(client, owner_user)

    try:
        # Customer 1 creates booking
        res = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": "2026-06-15T09:00:00Z",
                "end_time": "2026-06-15T10:00:00Z",
                "idempotency_key": f"key-iso-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert res.status_code == 201
        bid = res.json()["id"]

        # Customer 2 attempts to view Customer 1's booking -> 403 Forbidden
        view_res = await client.get(f"/api/v1/bookings/{bid}", headers=second_customer_user["headers"])
        assert view_res.status_code == 403

        # Customer 2 attempts to cancel Customer 1's booking -> 403 Forbidden
        cancel_res = await client.post(f"/api/v1/bookings/{bid}/cancel", headers=second_customer_user["headers"])
        assert cancel_res.status_code == 403

        # Owner 2 (unrelated facility owner) attempts to view facility bookings -> 403 Forbidden
        fac_list = await client.get(f"/api/v1/facilities/{fid}/bookings", headers=second_owner_user["headers"])
        assert fac_list.status_code == 403

        # Facility Owner CAN view facility bookings
        fac_list_owner = await client.get(f"/api/v1/facilities/{fid}/bookings", headers=owner_user["headers"])
        assert fac_list_owner.status_code == 200
        assert any(b["id"] == bid for b in fac_list_owner.json()["items"])

    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_availability_reflects_active_and_cancelled_holds(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession
):
    """Verifies that availability queries dynamically reflect newly held and cancelled slots."""
    fid, rid = await setup_facility_and_resource(client, owner_user)

    try:
        # 1. Query availability on 2026-06-15 before booking
        avail_before = await client.get(f"/api/v1/resources/{rid}/availability?date=2026-06-15")
        assert avail_before.status_code == 200
        slots_before = avail_before.json()["slots"]
        slot_10_exists = any(s["start"] == "2026-06-15T10:00:00Z" for s in slots_before)
        assert slot_10_exists is True

        # 2. Customer holds 10:00 to 11:00 UTC
        b_res = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": "2026-06-15T10:00:00Z",
                "end_time": "2026-06-15T11:00:00Z",
                "idempotency_key": f"key-dyn-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert b_res.status_code == 201
        bid = b_res.json()["id"]

        # 3. Query availability again -> 10:00 slot must now be missing!
        avail_during = await client.get(f"/api/v1/resources/{rid}/availability?date=2026-06-15")
        assert avail_during.status_code == 200
        slots_during = avail_during.json()["slots"]
        slot_10_during = any(s["start"] == "2026-06-15T10:00:00Z" for s in slots_during)
        assert slot_10_during is False
        assert len(slots_during) == len(slots_before) - 1

        # 4. Cancel the booking
        await client.post(f"/api/v1/bookings/{bid}/cancel", headers=customer_user["headers"])

        # 5. Query availability again -> 10:00 slot must reappear!
        avail_after = await client.get(f"/api/v1/resources/{rid}/availability?date=2026-06-15")
        assert avail_after.status_code == 200
        slots_after = avail_after.json()["slots"]
        slot_10_after = any(s["start"] == "2026-06-15T10:00:00Z" for s in slots_after)
        assert slot_10_after is True
        assert len(slots_after) == len(slots_before)

    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()

