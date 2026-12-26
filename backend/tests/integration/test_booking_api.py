"""
Live PostgreSQL Integration Tests for Booking Engine & Concurrency Control (Milestone 4).
Adheres to RESERVA v2.11 Sections 7.7, 8, 10, 11, and 14.
"""
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import AsyncGenerator, Dict
from zoneinfo import ZoneInfo
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.db.session import async_session_factory
from app.main import app
from app.models.blackout_date import BlackoutDate
from app.models.booking import Booking
from app.models.enums import BookingStatus, PaymentStatus, UserRole
from app.models.payment import Payment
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


async def get_future_utc_day(db_session: AsyncSession, days_ahead: int = 7) -> str:
    """Computes a future UTC calendar date (YYYY-MM-DD) from PostgreSQL clock_timestamp()."""
    db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
    return (db_now.astimezone(timezone.utc).date() + timedelta(days=days_ahead)).isoformat()


@pytest.mark.anyio
async def test_create_booking_hold_success(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession
):
    """Verifies successful booking hold creation with authoritative idempotency and pricing."""
    fid, rid = await setup_facility_and_resource(client, owner_user)

    try:
        future_day = await get_future_utc_day(db_session)
        # Customer creates a hold: 10:00:00 to 11:00:00 UTC on future_day
        payload = {
            "resource_id": rid,
            "start_time": f"{future_day}T10:00:00Z",
            "end_time": f"{future_day}T11:00:00Z",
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
        future_day = await get_future_utc_day(db_session)
        payload = {
            "resource_id": rid,
            "start_time": f"{future_day}T12:00:00Z",
            "end_time": f"{future_day}T13:00:00Z",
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
        future_day = await get_future_utc_day(db_session)
        payload1 = {
            "resource_id": rid,
            "start_time": f"{future_day}T14:00:00Z",
            "end_time": f"{future_day}T15:00:00Z",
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
        future_day = await get_future_utc_day(db_session)
        # Customer 1 books 16:00 to 17:00
        res1 = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": f"{future_day}T16:00:00Z",
                "end_time": f"{future_day}T17:00:00Z",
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
                "start_time": f"{future_day}T16:00:00Z",
                "end_time": f"{future_day}T17:00:00Z",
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
        future_day = await get_future_utc_day(db_session)
        # 1. Create a hold with Customer 1
        res1 = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": f"{future_day}T18:00:00Z",
                "end_time": f"{future_day}T19:00:00Z",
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
                "start_time": f"{future_day}T18:00:00Z",
                "end_time": f"{future_day}T19:00:00Z",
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
        future_day = await get_future_utc_day(db_session)
        # Customer 1 books slot
        res1 = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": f"{future_day}T20:00:00Z",
                "end_time": f"{future_day}T21:00:00Z",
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
                "start_time": f"{future_day}T20:00:00Z",
                "end_time": f"{future_day}T21:00:00Z",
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
        future_day = await get_future_utc_day(db_session)
        # Customer 1 creates booking
        res = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": f"{future_day}T09:00:00Z",
                "end_time": f"{future_day}T10:00:00Z",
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
        future_day = await get_future_utc_day(db_session)
        # 1. Query availability before booking
        avail_before = await client.get(f"/api/v1/resources/{rid}/availability?date={future_day}")
        assert avail_before.status_code == 200
        slots_before = avail_before.json()["slots"]
        slot_10_exists = any(s["start"] == f"{future_day}T10:00:00Z" for s in slots_before)
        assert slot_10_exists is True

        # 2. Customer holds 10:00 to 11:00 UTC
        b_res = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": f"{future_day}T10:00:00Z",
                "end_time": f"{future_day}T11:00:00Z",
                "idempotency_key": f"key-dyn-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert b_res.status_code == 201
        bid = b_res.json()["id"]

        # 3. Query availability again -> 10:00 slot must now be missing!
        avail_during = await client.get(f"/api/v1/resources/{rid}/availability?date={future_day}")
        assert avail_during.status_code == 200
        slots_during = avail_during.json()["slots"]
        slot_10_during = any(s["start"] == f"{future_day}T10:00:00Z" for s in slots_during)
        assert slot_10_during is False
        assert len(slots_during) == len(slots_before) - 1

        # 4. Cancel the booking
        await client.post(f"/api/v1/bookings/{bid}/cancel", headers=customer_user["headers"])

        # 5. Query availability again -> 10:00 slot must reappear!
        avail_after = await client.get(f"/api/v1/resources/{rid}/availability?date={future_day}")
        assert avail_after.status_code == 200
        slots_after = avail_after.json()["slots"]
        slot_10_after = any(s["start"] == f"{future_day}T10:00:00Z" for s in slots_after)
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


@pytest.mark.anyio
async def test_confirmed_booking_future_cancellation_allowed(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession
):
    """Future CONFIRMED booking (time_range.lower > database clock_timestamp()) can still be cancelled."""
    fid, rid = await setup_facility_and_resource(client, owner_user)

    try:
        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
        future_start = db_now + timedelta(hours=2)
        future_end = future_start + timedelta(hours=1)
        booking = Booking(
            id=uuid.uuid4(),
            customer_id=customer_user["id"],
            resource_id=uuid.UUID(rid),
            time_range=Range(future_start, future_end, bounds="[)"),
            status=BookingStatus.CONFIRMED,
            total_price=Decimal("40.00"),
            idempotency_key=f"key-conf-future-{uuid.uuid4().hex[:8]}",
            request_hash="a" * 64,
            confirmed_at=db_now - timedelta(minutes=10),
        )
        booking_id = booking.id
        db_session.add(booking)
        await db_session.commit()

        cancel_res = await client.post(
            f"/api/v1/bookings/{booking_id}/cancel",
            json={"cancellation_reason": "Plans changed"},
            headers=customer_user["headers"],
        )
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "cancelled"
        assert cancel_res.json()["cancelled_at"] is not None

        db_session.expire_all()
        updated = await db_session.get(Booking, booking_id)
        assert updated.status == BookingStatus.CANCELLED
        assert updated.cancelled_at is not None
    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
@pytest.mark.parametrize("start_offset", [timedelta(hours=-2), timedelta(0)])
async def test_confirmed_booking_past_or_started_cancellation_rejected(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession, start_offset: timedelta
):
    """CONFIRMED booking with time_range.lower <= database clock_timestamp() cannot be cancelled."""
    fid, rid = await setup_facility_and_resource(client, owner_user)

    try:
        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
        slot_start = db_now + start_offset
        slot_end = slot_start + timedelta(hours=1)
        booking = Booking(
            id=uuid.uuid4(),
            customer_id=customer_user["id"],
            resource_id=uuid.UUID(rid),
            time_range=Range(slot_start, slot_end, bounds="[)"),
            status=BookingStatus.CONFIRMED,
            total_price=Decimal("40.00"),
            idempotency_key=f"key-conf-past-{uuid.uuid4().hex[:8]}",
            request_hash="a" * 64,
            confirmed_at=db_now - timedelta(hours=3),
        )
        booking_id = booking.id
        db_session.add(booking)
        await db_session.commit()

        cancel_res = await client.post(
            f"/api/v1/bookings/{booking_id}/cancel",
            json={"cancellation_reason": "Too late"},
            headers=customer_user["headers"],
        )
        assert cancel_res.status_code == 409

        db_session.expire_all()
        unchanged = await db_session.get(Booking, booking_id)
        assert unchanged.status == BookingStatus.CONFIRMED
        assert unchanged.cancelled_at is None
    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
@pytest.mark.parametrize("hold_status", [BookingStatus.PENDING_HOLD, BookingStatus.PENDING_PAYMENT])
async def test_expired_hold_cancellation_marks_expired_never_cancelled(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession, hold_status: BookingStatus
):
    """Expired PENDING_HOLD / PENDING_PAYMENT transition to EXPIRED (not CANCELLED) on cancel."""
    fid, rid = await setup_facility_and_resource(client, owner_user)

    try:
        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
        slot_start = db_now + timedelta(hours=2)
        slot_end = slot_start + timedelta(hours=1)
        booking = Booking(
            id=uuid.uuid4(),
            customer_id=customer_user["id"],
            resource_id=uuid.UUID(rid),
            time_range=Range(slot_start, slot_end, bounds="[)"),
            status=hold_status,
            total_price=Decimal("40.00"),
            idempotency_key=f"key-exp-hold-{uuid.uuid4().hex[:8]}",
            request_hash="a" * 64,
            expires_at=db_now - timedelta(minutes=5),
        )
        booking_id = booking.id
        db_session.add(booking)
        await db_session.commit()

        cancel_res = await client.post(
            f"/api/v1/bookings/{booking_id}/cancel",
            json={"cancellation_reason": "Expired attempt"},
            headers=customer_user["headers"],
        )
        assert cancel_res.status_code == 409

        db_session.expire_all()
        updated = await db_session.get(Booking, booking_id)
        assert updated.status == BookingStatus.EXPIRED
        assert updated.cancelled_at is None
        assert updated.cancellation_reason is None
    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
@pytest.mark.parametrize("hold_status", [BookingStatus.PENDING_HOLD, BookingStatus.PENDING_PAYMENT])
async def test_active_unexpired_hold_cancellation_marks_cancelled(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession, hold_status: BookingStatus
):
    """Active, unexpired PENDING_HOLD / PENDING_PAYMENT bookings retain existing cancellation behavior."""
    fid, rid = await setup_facility_and_resource(client, owner_user)

    try:
        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
        slot_start = db_now + timedelta(hours=2)
        slot_end = slot_start + timedelta(hours=1)
        booking = Booking(
            id=uuid.uuid4(),
            customer_id=customer_user["id"],
            resource_id=uuid.UUID(rid),
            time_range=Range(slot_start, slot_end, bounds="[)"),
            status=hold_status,
            total_price=Decimal("40.00"),
            idempotency_key=f"key-act-hold-{uuid.uuid4().hex[:8]}",
            request_hash="a" * 64,
            expires_at=db_now + timedelta(minutes=10),
        )
        booking_id = booking.id
        db_session.add(booking)
        await db_session.commit()

        cancel_res = await client.post(
            f"/api/v1/bookings/{booking_id}/cancel",
            json={"cancellation_reason": "Changed mind"},
            headers=customer_user["headers"],
        )
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "cancelled"
        assert cancel_res.json()["cancelled_at"] is not None

        db_session.expire_all()
        updated = await db_session.get(Booking, booking_id)
        assert updated.status == BookingStatus.CANCELLED
        assert updated.cancelled_at is not None
        assert updated.cancellation_reason == "Changed mind"
    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_confirmed_cancellation_transitions_succeeded_payment_to_refund_required_and_excludes_revenue(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession
):
    """
    Defect 3.3 end-to-end verification:
    - Cancelling a future CONFIRMED booking atomically updates Booking -> CANCELLED and Payment -> REFUND_REQUIRED.
    - Facility revenue analytics excludes the cancelled booking's REFUND_REQUIRED payment.
    """
    fid, rid = await setup_facility_and_resource(client, owner_user)

    try:
        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
        slot_start = db_now + timedelta(hours=2)
        slot_end = slot_start + timedelta(hours=1)
        booking = Booking(
            id=uuid.uuid4(),
            customer_id=customer_user["id"],
            resource_id=uuid.UUID(rid),
            time_range=Range(slot_start, slot_end, bounds="[)"),
            status=BookingStatus.CONFIRMED,
            total_price=Decimal("40.00"),
            idempotency_key=f"key-conf-pay-{uuid.uuid4().hex[:8]}",
            request_hash="a" * 64,
            confirmed_at=db_now - timedelta(minutes=10),
        )
        payment = Payment(
            id=uuid.uuid4(),
            booking_id=booking.id,
            amount=Decimal("40.00"),
            currency="USD",
            status=PaymentStatus.SUCCEEDED,
            idempotency_key=f"pay-conf-{uuid.uuid4().hex[:8]}",
            processed_at=db_now - timedelta(minutes=10),
        )
        booking_id = booking.id
        payment_id = payment.id
        db_session.add_all([booking, payment])
        await db_session.commit()

        before_rev = await client.get(f"/api/v1/analytics/facility/{fid}/overview", headers=owner_user["headers"])
        assert before_rev.status_code == 200
        assert Decimal(before_rev.json()["total_revenue"]) == Decimal("40.00")

        cancel_res = await client.post(
            f"/api/v1/bookings/{booking_id}/cancel",
            json={"cancellation_reason": "Need refund"},
            headers=customer_user["headers"],
        )
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "cancelled"

        db_session.expire_all()
        updated_booking = await db_session.get(Booking, booking_id)
        updated_payment = await db_session.get(Payment, payment_id)
        assert updated_booking.status == BookingStatus.CANCELLED
        assert updated_payment.status == PaymentStatus.REFUND_REQUIRED

        after_rev = await client.get(f"/api/v1/analytics/facility/{fid}/overview", headers=owner_user["headers"])
        assert after_rev.status_code == 200
        assert Decimal(after_rev.json()["total_revenue"]) == Decimal("0.00")
    finally:
        await db_session.execute(text("DELETE FROM payments WHERE booking_id IN (SELECT id FROM bookings WHERE resource_id = :rid)"), {"rid": rid})
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_confirmed_cancellation_payment_transition_failure_rolls_back_booking(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession, monkeypatch
):
    """A failure during payment transition rolls back booking cancellation too."""
    from app.services import payment_service
    from app.services.booking_service import cancel_booking as service_cancel_booking

    fid, rid = await setup_facility_and_resource(client, owner_user)

    try:
        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
        slot_start = db_now + timedelta(hours=2)
        slot_end = slot_start + timedelta(hours=1)
        booking = Booking(
            id=uuid.uuid4(),
            customer_id=customer_user["id"],
            resource_id=uuid.UUID(rid),
            time_range=Range(slot_start, slot_end, bounds="[)"),
            status=BookingStatus.CONFIRMED,
            total_price=Decimal("40.00"),
            idempotency_key=f"key-rollback-{uuid.uuid4().hex[:8]}",
            request_hash="a" * 64,
            confirmed_at=db_now - timedelta(minutes=10),
        )
        payment = Payment(
            id=uuid.uuid4(),
            booking_id=booking.id,
            amount=Decimal("40.00"),
            currency="USD",
            status=PaymentStatus.SUCCEEDED,
            idempotency_key=f"pay-rollback-{uuid.uuid4().hex[:8]}",
            processed_at=db_now - timedelta(minutes=10),
        )
        booking_id = booking.id
        payment_id = payment.id
        db_session.add_all([booking, payment])
        await db_session.commit()

        def fail_transition(pay, to_status):
            raise RuntimeError("Simulated payment transition failure")

        monkeypatch.setattr(payment_service, "transition_payment", fail_transition)

        with pytest.raises(RuntimeError, match="Simulated payment transition failure"):
            await service_cancel_booking(
                db_session, booking_id, customer_user["id"], customer_user["role"], cancellation_reason="Should rollback"
            )

        db_session.expire_all()
        persisted_booking = await db_session.get(Booking, booking_id)
        persisted_payment = await db_session.get(Payment, payment_id)
        assert persisted_booking.status == BookingStatus.CONFIRMED
        assert persisted_booking.cancelled_at is None
        assert persisted_payment.status == PaymentStatus.SUCCEEDED
    finally:
        await db_session.execute(text("DELETE FROM payments WHERE booking_id IN (SELECT id FROM bookings WHERE resource_id = :rid)"), {"rid": rid})
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "non_succeeded_status",
    [PaymentStatus.PENDING, PaymentStatus.FAILED, PaymentStatus.DISPUTED, PaymentStatus.REFUND_REQUIRED, PaymentStatus.REFUNDED],
)
async def test_confirmed_cancellation_non_succeeded_payment_unchanged(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession, non_succeeded_status: PaymentStatus
):
    """Confirmed booking with a non-SUCCEEDED payment cancels cleanly without an invalid payment transition."""
    fid, rid = await setup_facility_and_resource(client, owner_user)

    try:
        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
        slot_start = db_now + timedelta(hours=2)
        slot_end = slot_start + timedelta(hours=1)
        booking = Booking(
            id=uuid.uuid4(),
            customer_id=customer_user["id"],
            resource_id=uuid.UUID(rid),
            time_range=Range(slot_start, slot_end, bounds="[)"),
            status=BookingStatus.CONFIRMED,
            total_price=Decimal("40.00"),
            idempotency_key=f"key-nonsucc-{uuid.uuid4().hex[:8]}",
            request_hash="a" * 64,
            confirmed_at=db_now - timedelta(minutes=10),
        )
        payment = Payment(
            id=uuid.uuid4(),
            booking_id=booking.id,
            amount=Decimal("40.00"),
            currency="USD",
            status=non_succeeded_status,
            idempotency_key=f"pay-nonsucc-{uuid.uuid4().hex[:8]}",
        )
        booking_id = booking.id
        payment_id = payment.id
        db_session.add_all([booking, payment])
        await db_session.commit()

        cancel_res = await client.post(
            f"/api/v1/bookings/{booking_id}/cancel",
            json={"cancellation_reason": "Cancel without SUCCEEDED"},
            headers=customer_user["headers"],
        )
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "cancelled"

        db_session.expire_all()
        updated_booking = await db_session.get(Booking, booking_id)
        updated_payment = await db_session.get(Payment, payment_id)
        assert updated_booking.status == BookingStatus.CANCELLED
        assert updated_payment.status == non_succeeded_status
    finally:
        await db_session.execute(text("DELETE FROM payments WHERE booking_id IN (SELECT id FROM bookings WHERE resource_id = :rid)"), {"rid": rid})
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
@pytest.mark.parametrize("start_offset", [timedelta(hours=-2), timedelta(0)])
async def test_create_booking_hold_past_or_started_timestamp_rejected(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession, start_offset: timedelta
):
    """
    Defect 2.1: Booking requests with start_time <= database clock_timestamp() must be rejected (422)
    without persisting any Booking or IdempotencyRegistry records.
    """
    f_res = await client.post(
        "/api/v1/facilities",
        json={"name": "24h Past Guard Arena", "sport_categories": ["tennis"], "timezone": "UTC", "hold_duration_minutes": 15},
        headers=owner_user["headers"],
    )
    assert f_res.status_code == 201
    fid = f_res.json()["id"]
    rid = None

    try:
        # Use 24-hour schedule so failure isolates past-timestamp validation rather than closed hours
        await client.put(
            f"/api/v1/facilities/{fid}/hours",
            json={"hours": [{"day_of_week": d, "is_closed": False, "is_24_hours": True, "open_time": None, "close_time": None} for d in range(7)]},
            headers=owner_user["headers"],
        )
        r_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Court 24h", "sport_type": "tennis", "slot_duration_minutes": 60},
            headers=owner_user["headers"],
        )
        assert r_res.status_code == 201
        rid = r_res.json()["id"]
        await client.post(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules",
            json={"name": "Base Rate", "price_per_hour": 40.00, "priority": 0},
            headers=owner_user["headers"],
        )

        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
        req_start = db_now + start_offset
        req_end = req_start + timedelta(hours=1)
        idem_key = f"key-past-reject-{uuid.uuid4().hex[:8]}"

        resource_bookings_before = (
            await db_session.execute(
                text("SELECT count(*) FROM bookings WHERE resource_id = :rid"),
                {"rid": rid},
            )
        ).scalar_one()
        customer_bookings_before = (
            await db_session.execute(
                text("SELECT count(*) FROM bookings WHERE customer_id = :cid"),
                {"cid": customer_user["id"]},
            )
        ).scalar_one()
        idem_before = (
            await db_session.execute(
                text(
                    "SELECT count(*) FROM idempotency_registry "
                    "WHERE customer_id = :cid AND idempotency_key = :key"
                ),
                {"cid": customer_user["id"], "key": idem_key},
            )
        ).scalar_one()

        res = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": req_start.isoformat(),
                "end_time": req_end.isoformat(),
                "idempotency_key": idem_key,
            },
            headers=customer_user["headers"],
        )
        assert res.status_code == 422
        assert "past" in res.json().get("detail", "").lower()

        resource_bookings_after = (
            await db_session.execute(
                text("SELECT count(*) FROM bookings WHERE resource_id = :rid"),
                {"rid": rid},
            )
        ).scalar_one()
        customer_bookings_after = (
            await db_session.execute(
                text("SELECT count(*) FROM bookings WHERE customer_id = :cid"),
                {"cid": customer_user["id"]},
            )
        ).scalar_one()
        idem_after = (
            await db_session.execute(
                text(
                    "SELECT count(*) FROM idempotency_registry "
                    "WHERE customer_id = :cid AND idempotency_key = :key"
                ),
                {"cid": customer_user["id"], "key": idem_key},
            )
        ).scalar_one()
        assert resource_bookings_after == resource_bookings_before
        assert customer_bookings_after == customer_bookings_before
        assert idem_after == idem_before
    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_overnight_post_midnight_and_daytime_booking_validation(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession
):
    """
    Defect 2.2 end-to-end verification in America/New_York:
    - Monday 18:00-02:00 (overnight), Tuesday 18:00-23:00 (daytime/evening).
    - Tuesday 01:00 booking succeeds under Monday's overnight schedule.
    - Tuesday 03:00 booking is rejected (422) outside both schedules.
    - Tuesday 19:00 booking succeeds under Tuesday's own schedule.
    """
    tz_ny = ZoneInfo("America/New_York")
    f_res = await client.post(
        "/api/v1/facilities",
        json={
            "name": "Overnight IANA Club",
            "sport_categories": ["tennis"],
            "timezone": "America/New_York",
            "hold_duration_minutes": 15,
        },
        headers=owner_user["headers"],
    )
    assert f_res.status_code == 201
    fid = f_res.json()["id"]
    rid = None

    try:
        hours_payload = []
        for d in range(7):
            if d == 0:
                hours_payload.append({"day_of_week": 0, "is_closed": False, "is_24_hours": False, "open_time": "18:00:00", "close_time": "02:00:00"})
            elif d == 1:
                hours_payload.append({"day_of_week": 1, "is_closed": False, "is_24_hours": False, "open_time": "18:00:00", "close_time": "23:00:00"})
            else:
                hours_payload.append({"day_of_week": d, "is_closed": True, "is_24_hours": False, "open_time": None, "close_time": None})
        h_res = await client.put(f"/api/v1/facilities/{fid}/hours", json={"hours": hours_payload}, headers=owner_user["headers"])
        assert h_res.status_code == 200

        r_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Overnight Court", "sport_type": "tennis", "slot_duration_minutes": 60},
            headers=owner_user["headers"],
        )
        assert r_res.status_code == 201
        rid = r_res.json()["id"]
        p_res = await client.post(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules",
            json={"name": "Standard Rate", "price_per_hour": 40.00, "priority": 0},
            headers=owner_user["headers"],
        )
        assert p_res.status_code == 201

        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
        future_mon = db_now.astimezone(tz_ny).date() + timedelta(days=7)
        while future_mon.weekday() != 0:
            future_mon += timedelta(days=1)
        future_tue = future_mon + timedelta(days=1)

        # Availability for Monday includes Tuesday 01:00 local slot
        avail_res = await client.get(f"/api/v1/resources/{rid}/availability?date={future_mon.isoformat()}")
        assert avail_res.status_code == 200
        slots = avail_res.json()["slots"]
        tue_0100_slot = next(s for s in slots if s["start_local"].startswith(f"{future_tue.isoformat()}T01:00:00"))

        # 1. Tuesday 01:00 local -> accepted via Monday overnight schedule
        ok_overnight = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": tue_0100_slot["start"],
                "end_time": tue_0100_slot["end"],
                "idempotency_key": f"key-ov-01-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert ok_overnight.status_code == 201

        # 2. Tuesday 03:00 local -> rejected (422)
        tue_0300_local = datetime(future_tue.year, future_tue.month, future_tue.day, 3, 0, 0, tzinfo=tz_ny)
        bad_0300 = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": tue_0300_local.isoformat(),
                "end_time": (tue_0300_local + timedelta(hours=1)).isoformat(),
                "idempotency_key": f"key-ov-03-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert bad_0300.status_code == 422

        # 3. Tuesday 19:00 local -> accepted via Tuesday schedule
        tue_1900_local = datetime(future_tue.year, future_tue.month, future_tue.day, 19, 0, 0, tzinfo=tz_ny)
        ok_tue_day = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": tue_1900_local.isoformat(),
                "end_time": (tue_1900_local + timedelta(hours=1)).isoformat(),
                "idempotency_key": f"key-tue-19-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert ok_tue_day.status_code == 201
    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_blackout_cross_midnight_interval_validation(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession
):
    """
    Defect 2.3 end-to-end verification in America/New_York:
    - future_d1 is a BlackoutDate.
    - Booking entirely on normal date future_d0 -> accepted (201).
    - Booking ending exactly at local midnight [d0 23:00, d1 00:00) -> accepted (201).
    - Booking crossing midnight into d1 [d0 23:00, d1 01:00) -> rejected (422).
    - Booking extending 1 second into d1 [d0 23:00, d1 00:00:01) -> rejected (422).
    - Multi-day booking spanning middle blackout d1 [d0 12:00, d2 12:00) -> rejected (422).
    - Rejected bookings create no booking or idempotency rows.
    """
    tz_ny = ZoneInfo("America/New_York")
    f_res = await client.post(
        "/api/v1/facilities",
        json={
            "name": "Blackout Midnight NY Club",
            "sport_categories": ["tennis"],
            "timezone": "America/New_York",
            "hold_duration_minutes": 15,
        },
        headers=owner_user["headers"],
    )
    assert f_res.status_code == 201
    fid = f_res.json()["id"]
    rid = None

    try:
        hours_payload = [
            {"day_of_week": d, "is_closed": False, "is_24_hours": True, "open_time": None, "close_time": None}
            for d in range(7)
        ]
        h_res = await client.put(f"/api/v1/facilities/{fid}/hours", json={"hours": hours_payload}, headers=owner_user["headers"])
        assert h_res.status_code == 200

        r_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Midnight Court", "sport_type": "tennis", "slot_duration_minutes": 60},
            headers=owner_user["headers"],
        )
        assert r_res.status_code == 201
        rid = r_res.json()["id"]

        p_res = await client.post(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules",
            json={"name": "Standard Rate", "price_per_hour": 40.00, "priority": 0},
            headers=owner_user["headers"],
        )
        assert p_res.status_code == 201

        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
        future_d0 = db_now.astimezone(tz_ny).date() + timedelta(days=14)
        future_d1 = future_d0 + timedelta(days=1)
        future_d2 = future_d0 + timedelta(days=2)

        db_session.add(BlackoutDate(facility_id=uuid.UUID(fid), date=future_d1, reason="NY Maintenance Day"))
        await db_session.commit()

        # 1. Normal non-blackout booking -> 201
        d0_1900 = datetime(future_d0.year, future_d0.month, future_d0.day, 19, 0, 0, tzinfo=tz_ny)
        ok_normal = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": d0_1900.isoformat(),
                "end_time": (d0_1900 + timedelta(hours=1)).isoformat(),
                "idempotency_key": f"key-bo-normal-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert ok_normal.status_code == 201

        # 2. Booking ending exactly at local midnight before blackout -> 201
        d0_2300 = datetime(future_d0.year, future_d0.month, future_d0.day, 23, 0, 0, tzinfo=tz_ny)
        d1_0000 = datetime(future_d1.year, future_d1.month, future_d1.day, 0, 0, 0, tzinfo=tz_ny)
        ok_midnight = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": d0_2300.isoformat(),
                "end_time": d1_0000.isoformat(),
                "idempotency_key": f"key-bo-exact-midnight-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert ok_midnight.status_code == 201

        # Capture scoped record counts before rejected requests
        resource_uuid = uuid.UUID(rid)
        customer_uuid = customer_user["id"]
        rejected_keys = [
            f"key-bo-cross-{uuid.uuid4().hex[:8]}",
            f"key-bo-1s-{uuid.uuid4().hex[:8]}",
            f"key-bo-multiday-{uuid.uuid4().hex[:8]}",
        ]
        booking_count_before = (
            await db_session.execute(text("SELECT count(*) FROM bookings WHERE resource_id = :rid"), {"rid": resource_uuid})
        ).scalar_one()
        idem_count_before = (
            await db_session.execute(
                text("SELECT count(*) FROM idempotency_registry WHERE customer_id = :cid"),
                {"cid": customer_uuid},
            )
        ).scalar_one()

        # 3. Booking crossing midnight into blackout (23:00 -> 01:00) -> 422
        bad_cross = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": d0_2300.isoformat(),
                "end_time": (d1_0000 + timedelta(hours=1)).isoformat(),
                "idempotency_key": rejected_keys[0],
            },
            headers=customer_user["headers"],
        )
        assert bad_cross.status_code == 422
        assert future_d1.isoformat() in bad_cross.json()["detail"]

        # 4. Booking extending 1 second into blackout (23:00:01 -> 00:00:01, exact 60m duration) -> 422
        bad_one_sec = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": (d0_2300 + timedelta(seconds=1)).isoformat(),
                "end_time": (d1_0000 + timedelta(seconds=1)).isoformat(),
                "idempotency_key": rejected_keys[1],
            },
            headers=customer_user["headers"],
        )
        assert bad_one_sec.status_code == 422
        assert future_d1.isoformat() in bad_one_sec.json()["detail"]

        # 5. Multi-day booking spanning middle blackout d1 (d0 12:00 -> d2 12:00) -> 422
        d0_1200 = datetime(future_d0.year, future_d0.month, future_d0.day, 12, 0, 0, tzinfo=tz_ny)
        d2_1200 = datetime(future_d2.year, future_d2.month, future_d2.day, 12, 0, 0, tzinfo=tz_ny)
        bad_multiday = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": d0_1200.isoformat(),
                "end_time": d2_1200.isoformat(),
                "idempotency_key": rejected_keys[2],
            },
            headers=customer_user["headers"],
        )
        assert bad_multiday.status_code == 422
        assert future_d1.isoformat() in bad_multiday.json()["detail"]

        booking_count_after = (
            await db_session.execute(text("SELECT count(*) FROM bookings WHERE resource_id = :rid"), {"rid": resource_uuid})
        ).scalar_one()
        idem_count_after = (
            await db_session.execute(
                text("SELECT count(*) FROM idempotency_registry WHERE customer_id = :cid"),
                {"cid": customer_uuid},
            )
        ).scalar_one()
        rejected_idem_rows = (
            await db_session.execute(
                text("SELECT count(*) FROM idempotency_registry WHERE customer_id = :cid AND idempotency_key = ANY(:keys)"),
                {"cid": customer_uuid, "keys": rejected_keys},
            )
        ).scalar_one()
        assert booking_count_after == booking_count_before
        assert idem_count_after == idem_count_before
        assert rejected_idem_rows == 0
    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        if rid:
            await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
            await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
            await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM blackout_dates WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_duration_precision_and_idempotency_microsecond_hashing(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession
):
    """
    Defect 2.4 end-to-end verification:
    - Durations with trailing seconds (60m + 1s) or microseconds (60m + 1us) are rejected (422) without creating rows.
    - Whole-minute duration (60m) succeeds (201) and replays cleanly across equivalent timezone offsets.
    - Reusing the same idempotency key with timestamps differing only by seconds or microseconds returns 422 conflict.
    """
    tz_ny = ZoneInfo("America/New_York")
    f_res = await client.post(
        "/api/v1/facilities",
        json={
            "name": "Precision Duration Arena",
            "sport_categories": ["tennis"],
            "timezone": "UTC",
            "hold_duration_minutes": 15,
        },
        headers=owner_user["headers"],
    )
    assert f_res.status_code == 201
    fid = f_res.json()["id"]
    rid = None

    try:
        hours_payload = [
            {"day_of_week": d, "is_closed": False, "is_24_hours": True, "open_time": None, "close_time": None}
            for d in range(7)
        ]
        h_res = await client.put(f"/api/v1/facilities/{fid}/hours", json={"hours": hours_payload}, headers=owner_user["headers"])
        assert h_res.status_code == 200

        r_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Precision Court", "sport_type": "tennis", "slot_duration_minutes": 60},
            headers=owner_user["headers"],
        )
        assert r_res.status_code == 201
        rid = r_res.json()["id"]

        p_res = await client.post(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules",
            json={"name": "Base Rate", "price_per_hour": 40.00, "priority": 0},
            headers=owner_user["headers"],
        )
        assert p_res.status_code == 201

        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
        slot_start = db_now.astimezone(timezone.utc).replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=20)
        slot_end = slot_start + timedelta(hours=1)

        resource_uuid = uuid.UUID(rid)
        customer_uuid = customer_user["id"]
        bad_keys = [
            f"key-prec-1s-{uuid.uuid4().hex[:8]}",
            f"key-prec-1us-{uuid.uuid4().hex[:8]}",
        ]
        booking_count_before = (
            await db_session.execute(text("SELECT count(*) FROM bookings WHERE resource_id = :rid"), {"rid": resource_uuid})
        ).scalar_one()
        idem_count_before = (
            await db_session.execute(text("SELECT count(*) FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_uuid})
        ).scalar_one()

        # 1. 60m + 1s rejected (422)
        bad_1s = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": slot_start.isoformat(),
                "end_time": (slot_end + timedelta(seconds=1)).isoformat(),
                "idempotency_key": bad_keys[0],
            },
            headers=customer_user["headers"],
        )
        assert bad_1s.status_code == 422

        # 2. 60m + 1us rejected (422)
        bad_1us = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": slot_start.isoformat(),
                "end_time": (slot_end + timedelta(microseconds=1)).isoformat(),
                "idempotency_key": bad_keys[1],
            },
            headers=customer_user["headers"],
        )
        assert bad_1us.status_code == 422

        booking_count_after_bad = (
            await db_session.execute(text("SELECT count(*) FROM bookings WHERE resource_id = :rid"), {"rid": resource_uuid})
        ).scalar_one()
        idem_count_after_bad = (
            await db_session.execute(text("SELECT count(*) FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_uuid})
        ).scalar_one()
        assert booking_count_after_bad == booking_count_before
        assert idem_count_after_bad == idem_count_before

        # 3. Valid 60m hold accepted and equivalent offset replays cleanly
        shared_key = f"key-prec-ok-{uuid.uuid4().hex[:8]}"
        ok_utc = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": slot_start.isoformat(),
                "end_time": slot_end.isoformat(),
                "idempotency_key": shared_key,
            },
            headers=customer_user["headers"],
        )
        assert ok_utc.status_code == 201

        replay_ny = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": slot_start.astimezone(tz_ny).isoformat(),
                "end_time": slot_end.astimezone(tz_ny).isoformat(),
                "idempotency_key": shared_key,
            },
            headers=customer_user["headers"],
        )
        assert replay_ny.status_code == 201
        assert replay_ny.json()["id"] == ok_utc.json()["id"]

        # 4. Same idempotency key with timestamps shifted by 1 second or 1 microsecond -> 422 conflict
        conflict_sec = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": (slot_start + timedelta(seconds=1)).isoformat(),
                "end_time": (slot_end + timedelta(seconds=1)).isoformat(),
                "idempotency_key": shared_key,
            },
            headers=customer_user["headers"],
        )
        assert conflict_sec.status_code == 422

        conflict_us = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid,
                "start_time": (slot_start + timedelta(microseconds=1)).isoformat(),
                "end_time": (slot_end + timedelta(microseconds=1)).isoformat(),
                "idempotency_key": shared_key,
            },
            headers=customer_user["headers"],
        )
        assert conflict_us.status_code == 422
    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        if rid:
            await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
            await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
            await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_slot_grid_alignment_validation(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession
):
    """
    Defect 2.5 end-to-end verification in America/New_York:
    - Monday 18:30-02:30 (overnight), Tuesday 09:30-17:30 (daytime), Wednesday 09:00-17:00.
    - Resource A (60m slots): aligned Tuesday 10:30, multi-slot 12:30-14:30, and post-midnight Tue 00:30 -> 201.
    - Resource A off-grid: Tue 10:00 (on clock hour, not 09:30 grid), Tue 10:45, Tue 01:00 overnight, Tue 00:45 -> 422.
    - Resource B (30m slots): Wed 09:30 -> 10:00 -> 201; Wed 09:15 -> 09:45 -> 422.
    - Rejected requests create zero booking or idempotency records.
    """
    tz_ny = ZoneInfo("America/New_York")
    f_res = await client.post(
        "/api/v1/facilities",
        json={
            "name": "Slot Grid Anchor Club",
            "sport_categories": ["tennis"],
            "timezone": "America/New_York",
            "hold_duration_minutes": 15,
        },
        headers=owner_user["headers"],
    )
    assert f_res.status_code == 201
    fid = f_res.json()["id"]
    rid_60 = None
    rid_30 = None

    try:
        hours_payload = []
        for d in range(7):
            if d == 0:
                hours_payload.append({"day_of_week": 0, "is_closed": False, "is_24_hours": False, "open_time": "18:30:00", "close_time": "02:30:00"})
            elif d == 1:
                hours_payload.append({"day_of_week": 1, "is_closed": False, "is_24_hours": False, "open_time": "09:30:00", "close_time": "17:30:00"})
            elif d == 2:
                hours_payload.append({"day_of_week": 2, "is_closed": False, "is_24_hours": False, "open_time": "09:00:00", "close_time": "17:00:00"})
            else:
                hours_payload.append({"day_of_week": d, "is_closed": True, "is_24_hours": False, "open_time": None, "close_time": None})
        h_res = await client.put(f"/api/v1/facilities/{fid}/hours", json={"hours": hours_payload}, headers=owner_user["headers"])
        assert h_res.status_code == 200

        r60_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Court 60m", "sport_type": "tennis", "slot_duration_minutes": 60},
            headers=owner_user["headers"],
        )
        assert r60_res.status_code == 201
        rid_60 = r60_res.json()["id"]
        assert (
            await client.post(
                f"/api/v1/facilities/{fid}/resources/{rid_60}/pricing-rules",
                json={"name": "Rate 60", "price_per_hour": 40.00, "priority": 0},
                headers=owner_user["headers"],
            )
        ).status_code == 201

        r30_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Court 30m", "sport_type": "tennis", "slot_duration_minutes": 30},
            headers=owner_user["headers"],
        )
        assert r30_res.status_code == 201
        rid_30 = r30_res.json()["id"]
        assert (
            await client.post(
                f"/api/v1/facilities/{fid}/resources/{rid_30}/pricing-rules",
                json={"name": "Rate 30", "price_per_hour": 40.00, "priority": 0},
                headers=owner_user["headers"],
            )
        ).status_code == 201

        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
        future_mon = db_now.astimezone(tz_ny).date() + timedelta(days=28)
        while future_mon.weekday() != 0:
            future_mon += timedelta(days=1)
        future_tue = future_mon + timedelta(days=1)
        future_wed = future_mon + timedelta(days=2)

        # 1. Aligned bookings succeed (201): post-midnight 00:30, daytime 10:30, multi-slot 12:30-14:30, 30m Wed 09:30
        tue_0030 = datetime(future_tue.year, future_tue.month, future_tue.day, 0, 30, 0, tzinfo=tz_ny)
        tue_1030 = datetime(future_tue.year, future_tue.month, future_tue.day, 10, 30, 0, tzinfo=tz_ny)
        tue_1230 = datetime(future_tue.year, future_tue.month, future_tue.day, 12, 30, 0, tzinfo=tz_ny)
        wed_0930 = datetime(future_wed.year, future_wed.month, future_wed.day, 9, 30, 0, tzinfo=tz_ny)

        for r_target, s_dt, e_dt, key_tag in (
            (rid_60, tue_0030, tue_0030 + timedelta(hours=1), "ov-0030"),
            (rid_60, tue_1030, tue_1030 + timedelta(hours=1), "day-1030"),
            (rid_60, tue_1230, tue_1230 + timedelta(hours=2), "multi-1230"),
            (rid_30, wed_0930, wed_0930 + timedelta(minutes=30), "30m-0930"),
        ):
            ok_res = await client.post(
                "/api/v1/bookings",
                json={
                    "resource_id": r_target,
                    "start_time": s_dt.isoformat(),
                    "end_time": e_dt.isoformat(),
                    "idempotency_key": f"key-grid-ok-{key_tag}-{uuid.uuid4().hex[:8]}",
                },
                headers=customer_user["headers"],
            )
            assert ok_res.status_code == 201

        # Capture scoped counts before off-grid requests
        customer_uuid = customer_user["id"]
        r60_uuid = uuid.UUID(rid_60)
        r30_uuid = uuid.UUID(rid_30)
        rejected_keys = [
            f"key-grid-tue-1000-{uuid.uuid4().hex[:8]}",
            f"key-grid-tue-1045-{uuid.uuid4().hex[:8]}",
            f"key-grid-ov-0100-{uuid.uuid4().hex[:8]}",
            f"key-grid-ov-0045-{uuid.uuid4().hex[:8]}",
            f"key-grid-wed-0915-{uuid.uuid4().hex[:8]}",
        ]
        r60_count_before = (
            await db_session.execute(text("SELECT count(*) FROM bookings WHERE resource_id = :rid"), {"rid": r60_uuid})
        ).scalar_one()
        r30_count_before = (
            await db_session.execute(text("SELECT count(*) FROM bookings WHERE resource_id = :rid"), {"rid": r30_uuid})
        ).scalar_one()
        idem_count_before = (
            await db_session.execute(
                text("SELECT count(*) FROM idempotency_registry WHERE customer_id = :cid"),
                {"cid": customer_uuid},
            )
        ).scalar_one()

        tue_1000 = datetime(future_tue.year, future_tue.month, future_tue.day, 10, 0, 0, tzinfo=tz_ny)
        tue_1045 = datetime(future_tue.year, future_tue.month, future_tue.day, 10, 45, 0, tzinfo=tz_ny)
        tue_0100 = datetime(future_tue.year, future_tue.month, future_tue.day, 1, 0, 0, tzinfo=tz_ny)
        tue_0045 = datetime(future_tue.year, future_tue.month, future_tue.day, 0, 45, 0, tzinfo=tz_ny)
        wed_0915 = datetime(future_wed.year, future_wed.month, future_wed.day, 9, 15, 0, tzinfo=tz_ny)

        off_grid_cases = (
            (rid_60, tue_1000, tue_1000 + timedelta(hours=1), rejected_keys[0]),
            (rid_60, tue_1045, tue_1045 + timedelta(hours=1), rejected_keys[1]),
            (rid_60, tue_0100, tue_0100 + timedelta(hours=1), rejected_keys[2]),
            (rid_60, tue_0045, tue_0045 + timedelta(hours=1), rejected_keys[3]),
            (rid_30, wed_0915, wed_0915 + timedelta(minutes=30), rejected_keys[4]),
        )
        for r_target, s_dt, e_dt, key_str in off_grid_cases:
            bad_res = await client.post(
                "/api/v1/bookings",
                json={
                    "resource_id": r_target,
                    "start_time": s_dt.isoformat(),
                    "end_time": e_dt.isoformat(),
                    "idempotency_key": key_str,
                },
                headers=customer_user["headers"],
            )
            assert bad_res.status_code == 422
            assert "slot grid" in bad_res.json()["detail"]

        r60_count_after = (
            await db_session.execute(text("SELECT count(*) FROM bookings WHERE resource_id = :rid"), {"rid": r60_uuid})
        ).scalar_one()
        r30_count_after = (
            await db_session.execute(text("SELECT count(*) FROM bookings WHERE resource_id = :rid"), {"rid": r30_uuid})
        ).scalar_one()
        idem_count_after = (
            await db_session.execute(
                text("SELECT count(*) FROM idempotency_registry WHERE customer_id = :cid"),
                {"cid": customer_uuid},
            )
        ).scalar_one()
        rejected_idem_rows = (
            await db_session.execute(
                text("SELECT count(*) FROM idempotency_registry WHERE customer_id = :cid AND idempotency_key = ANY(:keys)"),
                {"cid": customer_uuid, "keys": rejected_keys},
            )
        ).scalar_one()
        assert r60_count_after == r60_count_before
        assert r30_count_after == r30_count_before
        assert idem_count_after == idem_count_before
        assert rejected_idem_rows == 0
    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        for r_cleanup in (rid_60, rid_30):
            if r_cleanup:
                await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": r_cleanup})
                await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": r_cleanup})
                await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": r_cleanup})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_multi_slot_per_slot_pricing_validation(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession
):
    """
    Defect 2.6 end-to-end verification in America/New_York:
    - Resource A (60m): Monday 18:00-02:00 overnight, Monday rule $40/hr, Tuesday rule $75/hr, Evening 19:00-22:00 peak $90/hr.
      * Mon 18:00-19:00 (ends right before 19:00 peak) -> $40.00.
      * Mon 18:00-20:00 (18:00 $40 + 19:00 $90) -> $130.00.
      * Overnight Mon 23:00 -> Tue 01:00 (Mon $40 + Tue $75) -> $115.00.
    - Resource B (30m): Wednesday base $20/hr ($10/slot) and Peak 18:00-22:00 $60/hr ($30/slot).
      * Wed 17:30-18:30 -> $10.00 + $30.00 = $40.00.
    - Stored bookings.total_price matches API and sum of availability slot prices.
    """
    tz_ny = ZoneInfo("America/New_York")
    f_res = await client.post(
        "/api/v1/facilities",
        json={
            "name": "Multi-Slot Pricing Club",
            "sport_categories": ["tennis"],
            "timezone": "America/New_York",
            "hold_duration_minutes": 15,
        },
        headers=owner_user["headers"],
    )
    assert f_res.status_code == 201
    fid = f_res.json()["id"]
    rid_60 = None
    rid_30 = None

    try:
        hours_payload = []
        for d in range(7):
            if d == 0:
                hours_payload.append({"day_of_week": 0, "is_closed": False, "is_24_hours": False, "open_time": "18:00:00", "close_time": "02:00:00"})
            elif d == 2:
                hours_payload.append({"day_of_week": 2, "is_closed": False, "is_24_hours": False, "open_time": "12:00:00", "close_time": "22:00:00"})
            else:
                hours_payload.append({"day_of_week": d, "is_closed": True, "is_24_hours": False, "open_time": None, "close_time": None})
        h_res = await client.put(f"/api/v1/facilities/{fid}/hours", json={"hours": hours_payload}, headers=owner_user["headers"])
        assert h_res.status_code == 200

        r60_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Pricing Court 60m", "sport_type": "tennis", "slot_duration_minutes": 60},
            headers=owner_user["headers"],
        )
        assert r60_res.status_code == 201
        rid_60 = r60_res.json()["id"]

        for rule_payload in (
            {"name": "Mon Rate", "price_per_hour": 40.00, "applies_to_days": [0], "priority": 5},
            {"name": "Tue Rate", "price_per_hour": 75.00, "applies_to_days": [1], "priority": 5},
            {"name": "Mon Peak 19-22", "price_per_hour": 90.00, "applies_to_days": [0], "start_time": "19:00:00", "end_time": "22:00:00", "priority": 20},
        ):
            assert (
                await client.post(
                    f"/api/v1/facilities/{fid}/resources/{rid_60}/pricing-rules",
                    json=rule_payload,
                    headers=owner_user["headers"],
                )
            ).status_code == 201

        r30_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Pricing Court 30m", "sport_type": "tennis", "slot_duration_minutes": 30},
            headers=owner_user["headers"],
        )
        assert r30_res.status_code == 201
        rid_30 = r30_res.json()["id"]

        for rule_payload in (
            {"name": "Wed Base", "price_per_hour": 20.00, "priority": 0},
            {"name": "Wed Peak 18-22", "price_per_hour": 60.00, "start_time": "18:00:00", "end_time": "22:00:00", "priority": 10},
        ):
            assert (
                await client.post(
                    f"/api/v1/facilities/{fid}/resources/{rid_30}/pricing-rules",
                    json=rule_payload,
                    headers=owner_user["headers"],
                )
            ).status_code == 201

        db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
        future_mon = db_now.astimezone(tz_ny).date() + timedelta(days=35)
        while future_mon.weekday() != 0:
            future_mon += timedelta(days=1)
        future_tue = future_mon + timedelta(days=1)
        future_wed = future_mon + timedelta(days=2)

        # 1. Exact slot boundary ending at 19:00 ([18:00, 19:00)) -> $40.00 (excludes 19:00 peak), then cancelled to free 18:00
        mon_1800 = datetime(future_mon.year, future_mon.month, future_mon.day, 18, 0, 0, tzinfo=tz_ny)
        b1_res = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid_60,
                "start_time": mon_1800.isoformat(),
                "end_time": (mon_1800 + timedelta(hours=1)).isoformat(),
                "idempotency_key": f"key-pr-b1-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert b1_res.status_code == 201
        assert Decimal(str(b1_res.json()["total_price"])) == Decimal("40.00")
        await client.post(f"/api/v1/bookings/{b1_res.json()['id']}/cancel", headers=customer_user["headers"])

        # 2. Multi-slot across rate transition ([18:00, 20:00)) -> $40.00 + $90.00 = $130.00
        b2_res = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid_60,
                "start_time": mon_1800.isoformat(),
                "end_time": (mon_1800 + timedelta(hours=2)).isoformat(),
                "idempotency_key": f"key-pr-b2-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert b2_res.status_code == 201
        assert Decimal(str(b2_res.json()["total_price"])) == Decimal("130.00")

        # 3. Overnight cross-midnight weekday pricing (Mon 23:00 -> Tue 01:00) -> $40.00 + $75.00 = $115.00
        mon_2300 = datetime(future_mon.year, future_mon.month, future_mon.day, 23, 0, 0, tzinfo=tz_ny)
        tue_0100 = datetime(future_tue.year, future_tue.month, future_tue.day, 1, 0, 0, tzinfo=tz_ny)
        b3_res = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid_60,
                "start_time": mon_2300.isoformat(),
                "end_time": tue_0100.isoformat(),
                "idempotency_key": f"key-pr-b3-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert b3_res.status_code == 201
        assert Decimal(str(b3_res.json()["total_price"])) == Decimal("115.00")

        # 4. 30-minute resource spanning peak boundary (Wed 17:30 -> 18:30) -> $10.00 + $30.00 = $40.00
        wed_1730 = datetime(future_wed.year, future_wed.month, future_wed.day, 17, 30, 0, tzinfo=tz_ny)
        b4_res = await client.post(
            "/api/v1/bookings",
            json={
                "resource_id": rid_30,
                "start_time": wed_1730.isoformat(),
                "end_time": (wed_1730 + timedelta(hours=1)).isoformat(),
                "idempotency_key": f"key-pr-b4-{uuid.uuid4().hex[:8]}",
            },
            headers=customer_user["headers"],
        )
        assert b4_res.status_code == 201
        assert Decimal(str(b4_res.json()["total_price"])) == Decimal("40.00")

        # Verify persisted DB total_price values match calculated sums
        for b_json, expected_total in (
            (b2_res.json(), Decimal("130.00")),
            (b3_res.json(), Decimal("115.00")),
            (b4_res.json(), Decimal("40.00")),
        ):
            stored_price = (
                await db_session.execute(
                    text("SELECT total_price FROM bookings WHERE id = :bid"),
                    {"bid": uuid.UUID(b_json["id"])},
                )
            ).scalar_one()
            assert stored_price == expected_total
    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        for r_cleanup in (rid_60, rid_30):
            if r_cleanup:
                await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": r_cleanup})
                await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": r_cleanup})
                await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": r_cleanup})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_early_idempotency_replay_after_preflight_changes(
    client: AsyncClient, owner_user: Dict, customer_user: Dict, db_session: AsyncSession
):
    """
    Defect 2.8 end-to-end verification:
    - Create valid booking hold (201).
    - Deactivate resource/facility, add blackout, close hours, delete pricing rules.
    - Identical retry with same idempotency_key replays original booking (201).
    - Mismatched retry with same idempotency_key returns 422 IdempotencyConflictException.
    - Fresh idempotency_key against inactive resource still fails pre-flight (404).
    """
    fid, rid = await setup_facility_and_resource(client, owner_user)
    idem_key = f"key-early-replay-{uuid.uuid4().hex[:8]}"
    fresh_key = f"key-early-fresh-{uuid.uuid4().hex[:8]}"

    try:
        future_day = await get_future_utc_day(db_session)
        payload = {
            "resource_id": rid,
            "start_time": f"{future_day}T10:00:00Z",
            "end_time": f"{future_day}T11:00:00Z",
            "idempotency_key": idem_key,
            "notes": "Original Retry",
        }
        res1 = await client.post("/api/v1/bookings", json=payload, headers=customer_user["headers"])
        assert res1.status_code == 201
        bid = res1.json()["id"]

        # Mutate pre-flight conditions to make the slot completely invalid for new bookings
        await db_session.execute(text("UPDATE resources SET is_active = false WHERE id = :rid"), {"rid": uuid.UUID(rid)})
        await db_session.execute(text("UPDATE facilities SET is_active = false WHERE id = :fid"), {"fid": uuid.UUID(fid)})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": uuid.UUID(rid)})
        await db_session.execute(
            text(
                "UPDATE operating_hours "
                "SET is_closed = true, is_24_hours = false, open_time = NULL, close_time = NULL "
                "WHERE facility_id = :fid"
            ),
            {"fid": uuid.UUID(fid)},
        )
        db_session.add(BlackoutDate(facility_id=uuid.UUID(fid), date=date.fromisoformat(future_day), reason="Closed Later"))
        await db_session.commit()

        # 1. Identical retry succeeds via early replay (201)
        res_retry = await client.post("/api/v1/bookings", json=payload, headers=customer_user["headers"])
        assert res_retry.status_code == 201
        assert res_retry.json()["id"] == bid

        # 2. Mismatched retry with same key returns 422 conflict (not 404 from inactive resource)
        bad_payload = dict(payload, notes="Altered Notes")
        res_mismatch = await client.post("/api/v1/bookings", json=bad_payload, headers=customer_user["headers"])
        assert res_mismatch.status_code == 422

        # 3. Fresh key still executes pre-flight validation -> 404 inactive resource
        fresh_payload = dict(payload, idempotency_key=fresh_key)
        res_fresh = await client.post("/api/v1/bookings", json=fresh_payload, headers=customer_user["headers"])
        assert res_fresh.status_code == 404
    finally:
        if db_session.in_transaction():
            await db_session.rollback()
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = :cid"), {"cid": customer_user["id"]})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM blackout_dates WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


