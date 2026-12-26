"""
Real PostgreSQL Concurrency Tests for Booking Engine (Milestone 4).
Verifies:
1. GiST exclusion constraint under high concurrent load (N simultaneous requests -> exactly 1 winner, N-1 409s).
2. Authoritative idempotency registry under concurrent identical requests (N simultaneous requests -> 1 booking created, all return same booking ID).
3. Zero double-bookings in database.
"""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from typing import AsyncGenerator, Dict, List
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.db.session import async_session_factory
from app.main import app
from app.models.enums import UserRole
from app.models.user import User


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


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
        email=f"owner_conc_{suffix}@reserva-test.com",
        hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
        full_name=f"Owner Conc {suffix}",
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
async def customer_pool(db_session: AsyncSession) -> AsyncGenerator[List[Dict], None]:
    """Creates a pool of 10 distinct customer users for concurrency testing."""
    users = []
    created_ids = []
    for i in range(10):
        uid = uuid.uuid4()
        suffix = uid.hex[:8]
        user = User(
            id=uid,
            email=f"conc_cust_{i}_{suffix}@reserva-test.com",
            hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
            full_name=f"Conc Cust {i}",
            role=UserRole.CUSTOMER,
            is_active=True,
        )
        db_session.add(user)
        created_ids.append(uid)
        token = create_access_token(user_id=uid, email=user.email, role=user.role.value)
        users.append({
            "id": uid,
            "email": user.email,
            "headers": {"Authorization": f"Bearer {token}"},
        })

    await db_session.commit()
    yield users

    try:
        await db_session.execute(text("DELETE FROM users WHERE id = ANY(:uids)"), {"uids": created_ids})
        await db_session.commit()
    except Exception:
        await db_session.rollback()


async def setup_facility_resource_pricing(owner: Dict) -> tuple[uuid.UUID, uuid.UUID]:
    """Creates a facility, operating hours, resource, and pricing rule."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Facility
        f_res = await client.post(
            "/api/v1/facilities",
            json={
                "name": "Concurrency Colosseum",
                "sport_categories": ["basketball"],
                "city": "Rome",
                "timezone": "UTC",
                "hold_duration_minutes": 15,
            },
            headers=owner["headers"],
        )
        assert f_res.status_code == 201
        fid = f_res.json()["id"]

        # 2. Operating Hours (00:00 to 24:00 continuous)
        hours_payload = {
            "hours": [
                {"day_of_week": d, "is_closed": False, "is_24_hours": True, "open_time": None, "close_time": None}
                for d in range(7)
            ]
        }
        await client.put(f"/api/v1/facilities/{fid}/hours", json=hours_payload, headers=owner["headers"])

        # 3. Resource
        r_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Court Alpha", "sport_type": "basketball", "slot_duration_minutes": 60},
            headers=owner["headers"],
        )
        assert r_res.status_code == 201
        rid = r_res.json()["id"]

        # 4. Pricing rule ($75.00/hr)
        p_res = await client.post(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules",
            json={"name": "Standard Rate", "price_per_hour": 75.00, "priority": 0},
            headers=owner["headers"],
        )
        assert p_res.status_code == 201

        return uuid.UUID(fid), uuid.UUID(rid)


@pytest.mark.anyio
async def test_concurrent_double_booking_race_condition(
    owner_user: Dict, customer_pool: List[Dict], db_session: AsyncSession
):
    """
    Simulates 10 concurrent customers attempting to hold the exact same resource slot simultaneously.
    Guarantees:
    - Exactly 1 customer succeeds with HTTP 201 Created.
    - Exactly 9 customers receive HTTP 409 Conflict.
    - PostgreSQL database contains strictly 1 booking row for that time slot.
    """
    fid, rid = await setup_facility_resource_pricing(owner_user)

    db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
    future_day = (db_now.astimezone(timezone.utc) + timedelta(days=7)).date().isoformat()
    target_start = f"{future_day}T14:00:00Z"
    target_end = f"{future_day}T15:00:00Z"

    async def attempt_booking(customer: Dict) -> int:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            idem_key = f"key-race-{customer['id']}-{uuid.uuid4().hex[:6]}"
            payload = {
                "resource_id": str(rid),
                "start_time": target_start,
                "end_time": target_end,
                "idempotency_key": idem_key,
                "notes": f"Attempt by {customer['email']}",
            }
            res = await client.post("/api/v1/bookings", json=payload, headers=customer["headers"])
            return res.status_code

    try:
        # Fire 10 simultaneous requests
        tasks = [attempt_booking(cust) for cust in customer_pool]
        status_codes = await asyncio.gather(*tasks)

        # Assertions on HTTP status codes
        success_count = status_codes.count(201)
        conflict_count = status_codes.count(409)

        assert success_count == 1, f"Expected exactly 1 winner, got {success_count} (all statuses: {status_codes})"
        assert conflict_count == 9, f"Expected 9 conflicts, got {conflict_count}"

        # Assertions on Database Engine State
        bookings_in_db = (await db_session.execute(
            text("SELECT count(*) FROM bookings WHERE resource_id = :rid AND status = 'pending_hold'"),
            {"rid": rid},
        )).scalar()
        assert bookings_in_db == 1, "GiST exclusion constraint failed to prevent duplicate booking in database!"

    finally:
        cust_ids = [c["id"] for c in customer_pool]
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE customer_id = ANY(:cids)"), {"cids": cust_ids})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_concurrent_identical_idempotency_requests(
    owner_user: Dict, customer_pool: List[Dict], db_session: AsyncSession
):
    """
    Simulates 10 concurrent requests from the SAME customer presenting identical payload and idempotency key.
    Guarantees:
    - All 10 requests succeed (HTTP 201 or 200).
    - All 10 requests return the exact same booking ID.
    - Database contains strictly 1 row in bookings and strictly 1 row in idempotency_registry.
    """
    fid, rid = await setup_facility_resource_pricing(owner_user)
    primary_customer = customer_pool[0]
    shared_idem_key = f"key-shared-{uuid.uuid4().hex[:8]}"

    db_now = (await db_session.execute(select(func.clock_timestamp()))).scalar_one()
    future_day = (db_now.astimezone(timezone.utc) + timedelta(days=7)).date().isoformat()
    target_start = f"{future_day}T16:00:00Z"
    target_end = f"{future_day}T17:00:00Z"

    async def send_identical_request() -> tuple[int, str]:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            payload = {
                "resource_id": str(rid),
                "start_time": target_start,
                "end_time": target_end,
                "idempotency_key": shared_idem_key,
                "notes": "Shared key concurrent attempt",
            }
            res = await client.post("/api/v1/bookings", json=payload, headers=primary_customer["headers"])
            b_id = res.json().get("id", "")
            return res.status_code, b_id

    try:
        tasks = [send_identical_request() for _ in range(10)]
        results = await asyncio.gather(*tasks)

        status_codes = [r[0] for r in results]
        booking_ids = [r[1] for r in results]

        # All requests must succeed
        assert all(code in (200, 201) for code in status_codes), f"Non-success status in: {status_codes}"

        # All requests must return the identical booking ID
        first_bid = booking_ids[0]
        assert all(bid == first_bid for bid in booking_ids), f"Divergent booking IDs returned: {set(booking_ids)}"

        # Direct database assertion
        b_count = (await db_session.execute(
            text("SELECT count(*) FROM bookings WHERE idempotency_key = :key"),
            {"key": shared_idem_key},
        )).scalar()
        assert b_count == 1

        reg_count = (await db_session.execute(
            text("SELECT count(*) FROM idempotency_registry WHERE idempotency_key = :key"),
            {"key": shared_idem_key},
        )).scalar()
        assert reg_count == 1

    finally:
        await db_session.execute(text("DELETE FROM idempotency_registry WHERE idempotency_key = :key"), {"key": shared_idem_key})
        await db_session.execute(text("DELETE FROM bookings WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()

