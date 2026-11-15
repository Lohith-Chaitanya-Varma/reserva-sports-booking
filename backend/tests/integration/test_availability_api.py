"""
Live PostgreSQL Integration Tests for Availability & Pricing Engine (Milestone 3).
Adheres to RESERVA v2.11 Section 10 and 11.
"""
from datetime import date, datetime, time, timezone
from decimal import Decimal
from typing import AsyncGenerator, Dict
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.db.session import async_session_factory
from app.main import app
from app.models.enums import UserRole
from app.models.facility import Facility
from app.models.operating_hours import OperatingHours
from app.models.pricing_rule import PricingRule
from app.models.resource import Resource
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
        email=f"owner_avail_{suffix}@reserva-test.com",
        hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
        full_name=f"Owner Avail {suffix}",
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
        email=f"owner2_avail_{suffix}@reserva-test.com",
        hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
        full_name=f"Owner Two Avail {suffix}",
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


@pytest.mark.anyio
async def test_availability_api_success(client: AsyncClient, owner_user: Dict, db_session: AsyncSession):
    """Verifies public availability calculation with localized timezone and base pricing."""
    # 1. Create Facility in Asia/Kolkata
    f_res = await client.post(
        "/api/v1/facilities",
        json={
            "name": "Kolkata Smash Club",
            "sport_categories": ["badminton"],
            "city": "Kolkata",
            "timezone": "Asia/Kolkata",
        },
        headers=owner_user["headers"],
    )
    assert f_res.status_code == 201
    fid = f_res.json()["id"]

    try:
        # 2. Configure Operating Hours (08:00 to 12:00 for all days)
        hours_payload = {
            "hours": [
                {"day_of_week": d, "is_closed": False, "is_24_hours": False, "open_time": "08:00:00", "close_time": "12:00:00"}
                for d in range(7)
            ]
        }
        h_res = await client.put(f"/api/v1/facilities/{fid}/hours", json=hours_payload, headers=owner_user["headers"])
        assert h_res.status_code == 200

        # 3. Create Resource (60-minute duration)
        r_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Court Alpha", "sport_type": "badminton", "slot_duration_minutes": 60},
            headers=owner_user["headers"],
        )
        assert r_res.status_code == 201
        rid = r_res.json()["id"]

        # 4. Create Base Pricing Rule ($50.00/hr)
        p_res = await client.post(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules",
            json={"name": "Standard Rate", "price_per_hour": 50.00, "priority": 0},
            headers=owner_user["headers"],
        )
        assert p_res.status_code == 201

        # 5. Public query availability for 2025-06-16 (Monday)
        avail_res = await client.get(f"/api/v1/resources/{rid}/availability?date=2025-06-16")
        assert avail_res.status_code == 200
        data = avail_res.json()
        assert data["facility_timezone"] == "Asia/Kolkata"
        assert data["date"] == "2025-06-16"
        slots = data["slots"]
        # 08:00 to 12:00 yields 4 slots
        assert len(slots) == 4

        # First slot: 08:00 local IST is 02:30 UTC
        assert slots[0]["start"] == "2025-06-16T02:30:00Z"
        assert slots[0]["end"] == "2025-06-16T03:30:00Z"
        assert slots[0]["start_local"] == "2025-06-16T08:00:00+05:30"
        assert slots[0]["end_local"] == "2025-06-16T09:00:00+05:30"
        assert slots[0]["price"] == "50.00"
        assert slots[0]["currency"] == "USD"
    finally:
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id IN (SELECT id FROM resources WHERE facility_id = :fid)"), {"fid": fid})
        await db_session.execute(text("DELETE FROM resources WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_availability_api_dynamic_pricing_override(client: AsyncClient, owner_user: Dict, db_session: AsyncSession):
    """Verifies that higher-priority peak pricing rule overrides base pricing."""
    f_res = await client.post(
        "/api/v1/facilities",
        json={"name": "Peak Club", "sport_categories": ["tennis"], "timezone": "UTC"},
        headers=owner_user["headers"],
    )
    fid = f_res.json()["id"]

    try:
        # Operating hours 14:00 to 22:00
        await client.put(
            f"/api/v1/facilities/{fid}/hours",
            json={"hours": [{"day_of_week": d, "is_closed": False, "is_24_hours": False, "open_time": "14:00:00", "close_time": "22:00:00"} for d in range(7)]},
            headers=owner_user["headers"],
        )

        r_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Center Court", "sport_type": "tennis", "slot_duration_minutes": 60},
            headers=owner_user["headers"],
        )
        rid = r_res.json()["id"]

        # Base rule ($40/hr, priority 0)
        await client.post(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules",
            json={"name": "Base $40", "price_per_hour": 40.00, "priority": 0},
            headers=owner_user["headers"],
        )

        # Peak rule ($80/hr, priority 10, 18:00 to 22:00)
        await client.post(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules",
            json={"name": "Peak $80", "price_per_hour": 80.00, "priority": 10, "start_time": "18:00:00", "end_time": "22:00:00"},
            headers=owner_user["headers"],
        )

        avail_res = await client.get(f"/api/v1/resources/{rid}/availability?date=2025-06-16")
        assert avail_res.status_code == 200
        slots = avail_res.json()["slots"]
        assert len(slots) == 8  # 14:00 to 22:00 = 8 slots

        # First 4 slots (14, 15, 16, 17) -> $40.00
        for slot in slots[:4]:
            assert slot["price"] == "40.00"

        # Last 4 slots (18, 19, 20, 21) -> $80.00
        for slot in slots[4:]:
            assert slot["price"] == "80.00"
    finally:
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id IN (SELECT id FROM resources WHERE facility_id = :fid)"), {"fid": fid})
        await db_session.execute(text("DELETE FROM resources WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_availability_api_blackout_suppression(client: AsyncClient, owner_user: Dict, db_session: AsyncSession):
    """Verifies that a blackout date suppresses all slots for that day."""
    f_res = await client.post(
        "/api/v1/facilities",
        json={"name": "Blackout Check Facility", "sport_categories": ["cricket"], "timezone": "UTC"},
        headers=owner_user["headers"],
    )
    fid = f_res.json()["id"]

    try:
        await client.put(
            f"/api/v1/facilities/{fid}/hours",
            json={"hours": [{"day_of_week": d, "is_closed": False, "is_24_hours": False, "open_time": "09:00:00", "close_time": "18:00:00"} for d in range(7)]},
            headers=owner_user["headers"],
        )

        r_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Net 1", "sport_type": "cricket", "slot_duration_minutes": 60},
            headers=owner_user["headers"],
        )
        rid = r_res.json()["id"]

        await client.post(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules",
            json={"name": "Base $30", "price_per_hour": 30.00, "priority": 0},
            headers=owner_user["headers"],
        )

        # Declare blackout date on 2025-12-25
        await client.post(
            f"/api/v1/facilities/{fid}/blackouts",
            json={"date": "2025-12-25", "reason": "Christmas Day"},
            headers=owner_user["headers"],
        )

        # Availability on non-blackout date (2025-12-24) -> has slots
        res_open = await client.get(f"/api/v1/resources/{rid}/availability?date=2025-12-24")
        assert res_open.status_code == 200
        assert len(res_open.json()["slots"]) == 9

        # Availability on blackout date (2025-12-25) -> 0 slots
        res_blackout = await client.get(f"/api/v1/resources/{rid}/availability?date=2025-12-25")
        assert res_blackout.status_code == 200
        assert len(res_blackout.json()["slots"]) == 0
    finally:
        await db_session.execute(text("DELETE FROM blackout_dates WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id IN (SELECT id FROM resources WHERE facility_id = :fid)"), {"fid": fid})
        await db_session.execute(text("DELETE FROM resources WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_availability_api_inactive_facility_or_resource_returns_404(client: AsyncClient, owner_user: Dict, db_session: AsyncSession):
    """Verifies that querying availability on inactive entities returns 404."""
    f_res = await client.post(
        "/api/v1/facilities",
        json={"name": "Inactive Check Club", "sport_categories": ["badminton"], "timezone": "UTC"},
        headers=owner_user["headers"],
    )
    fid = f_res.json()["id"]

    try:
        r_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Court Inactive", "sport_type": "badminton", "slot_duration_minutes": 60},
            headers=owner_user["headers"],
        )
        rid = r_res.json()["id"]

        # Non-existent resource ID returns 404
        bad_id = uuid.uuid4()
        res_bad = await client.get(f"/api/v1/resources/{bad_id}/availability?date=2025-06-16")
        assert res_bad.status_code == 404

        # Deactivate facility
        await client.delete(f"/api/v1/facilities/{fid}", headers=owner_user["headers"])

        # Querying availability on resource of deactivated facility returns 404
        res_deactivated = await client.get(f"/api/v1/resources/{rid}/availability?date=2025-06-16")
        assert res_deactivated.status_code == 404
    finally:
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_availability_api_unpriced_resource_returns_422(client: AsyncClient, owner_user: Dict, db_session: AsyncSession):
    """Verifies that querying availability on a resource without pricing returns 422."""
    f_res = await client.post(
        "/api/v1/facilities",
        json={"name": "Unpriced Club", "sport_categories": ["football"], "timezone": "UTC"},
        headers=owner_user["headers"],
    )
    fid = f_res.json()["id"]

    try:
        await client.put(
            f"/api/v1/facilities/{fid}/hours",
            json={"hours": [{"day_of_week": d, "is_closed": False, "is_24_hours": False, "open_time": "10:00:00", "close_time": "12:00:00"} for d in range(7)]},
            headers=owner_user["headers"],
        )

        r_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Turf A", "sport_type": "football", "slot_duration_minutes": 60},
            headers=owner_user["headers"],
        )
        rid = r_res.json()["id"]

        # No pricing rules added -> returns 422
        avail_res = await client.get(f"/api/v1/resources/{rid}/availability?date=2025-06-16")
        assert avail_res.status_code == 422
        assert "no active pricing rule configured" in avail_res.json()["detail"].lower()
    finally:
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_pricing_rules_crud_and_tenant_isolation(
    client: AsyncClient, owner_user: Dict, second_owner_user: Dict, db_session: AsyncSession
):
    """Verifies owner pricing rules CRUD and tenant isolation against unauthorized modifications."""
    # Owner A creates facility & resource
    f_res = await client.post(
        "/api/v1/facilities",
        json={"name": "Owner A Pricing Club", "sport_categories": ["badminton"], "timezone": "UTC"},
        headers=owner_user["headers"],
    )
    fid = f_res.json()["id"]

    try:
        r_res = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Court Isolation", "sport_type": "badminton", "slot_duration_minutes": 60},
            headers=owner_user["headers"],
        )
        rid = r_res.json()["id"]

        # Owner A creates pricing rule
        p_res = await client.post(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules",
            json={"name": "Standard Rate", "price_per_hour": 45.00, "priority": 0},
            headers=owner_user["headers"],
        )
        assert p_res.status_code == 201
        pid = p_res.json()["id"]
        assert p_res.json()["price_per_hour"] == "45.00"

        # Owner B attempts to create pricing rule on Owner A's facility -> 403 Forbidden
        hack_post = await client.post(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules",
            json={"name": "Hacked Rate", "price_per_hour": 1.00, "priority": 99},
            headers=second_owner_user["headers"],
        )
        assert hack_post.status_code == 403

        # Owner B attempts to update Owner A's pricing rule -> 403 Forbidden
        hack_patch = await client.patch(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules/{pid}",
            json={"price_per_hour": 5.00},
            headers=second_owner_user["headers"],
        )
        assert hack_patch.status_code == 403

        # Owner B attempts to delete Owner A's pricing rule -> 403 Forbidden
        hack_del = await client.delete(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules/{pid}",
            headers=second_owner_user["headers"],
        )
        assert hack_del.status_code == 403

        # Owner A updates rule
        patch_res = await client.patch(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules/{pid}",
            json={"name": "Updated Standard Rate", "price_per_hour": 55.00},
            headers=owner_user["headers"],
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["name"] == "Updated Standard Rate"
        assert patch_res.json()["price_per_hour"] == "55.00"

        # Owner A lists rules
        list_res = await client.get(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules",
            headers=owner_user["headers"],
        )
        assert list_res.status_code == 200
        assert len(list_res.json()) == 1

        # Owner A deletes rule
        del_res = await client.delete(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules/{pid}",
            headers=owner_user["headers"],
        )
        assert del_res.status_code == 204

        # List is now empty
        list_after = await client.get(
            f"/api/v1/facilities/{fid}/resources/{rid}/pricing-rules",
            headers=owner_user["headers"],
        )
        assert len(list_after.json()) == 0
    finally:
        await db_session.execute(text("DELETE FROM pricing_rules WHERE resource_id IN (SELECT id FROM resources WHERE facility_id = :fid)"), {"fid": fid})
        await db_session.execute(text("DELETE FROM resources WHERE id = :rid"), {"rid": rid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()

