"""
Comprehensive PostgreSQL Integration Test Suite for Milestone 2:
Facility & Resource Management Subsystem (Phase 3).
"""
import uuid
from datetime import date, datetime, time, timezone
from typing import AsyncGenerator, Dict

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.db.session import async_session_factory
from app.main import app
from app.models.enums import UserRole
from app.models.facility import Facility
from app.models.operating_hours import OperatingHours
from app.models.resource import Resource
from app.models.user import User
from app.services.facility_service import create_facility
from app.schemas.facility import FacilityCreate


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
        email=f"owner_{suffix}@reserva-test.com",
        hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
        full_name=f"Owner {suffix}",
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
        email=f"owner2_{suffix}@reserva-test.com",
        hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
        full_name=f"Owner Two {suffix}",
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
        email=f"cust_{suffix}@reserva-test.com",
        hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
        full_name=f"Customer {suffix}",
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


# ==============================================================================
# 1. Database Schema & Constraints Tests
# ==============================================================================

@pytest.mark.anyio
async def test_migration_tables_exist(db_session: AsyncSession):
    """Verify that migration 0004 created all 5 required tables."""
    stmt = text(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_name IN "
        "('facilities', 'resources', 'operating_hours', 'blackout_dates', 'pricing_rules')"
    )
    result = (await db_session.execute(stmt)).scalars().all()
    assert set(result) == {"facilities", "resources", "operating_hours", "blackout_dates", "pricing_rules"}


@pytest.mark.anyio
async def test_db_check_constraint_operating_hours_zero_duration(db_session: AsyncSession, owner_user: Dict):
    """Verify PostgreSQL rejects zero-duration operating hours (open_time == close_time)."""
    fid = uuid.uuid4()
    # Create facility directly
    await db_session.execute(
        text(
            "INSERT INTO facilities (id, owner_id, name, slug, sport_categories, timezone) "
            "VALUES (:id, :owner_id, 'Test Facility', 'test-slug-1', '{\"badminton\"}', 'UTC')"
        ),
        {"id": fid, "owner_id": owner_user["id"]},
    )
    await db_session.commit()

    try:
        with pytest.raises(IntegrityError) as exc:
            await db_session.execute(
                text(
                    "INSERT INTO operating_hours (id, facility_id, day_of_week, is_closed, is_24_hours, open_time, close_time) "
                    "VALUES (gen_random_uuid(), :fid, 0, FALSE, FALSE, '08:00:00', '08:00:00')"
                ),
                {"fid": fid},
            )
            await db_session.commit()
        assert "chk_operating_hours_mode" in str(exc.value)
    finally:
        await db_session.rollback()
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_db_check_constraint_operating_hours_conflicting_flags(db_session: AsyncSession, owner_user: Dict):
    """Verify PostgreSQL rejects is_closed = TRUE AND is_24_hours = TRUE."""
    fid = uuid.uuid4()
    await db_session.execute(
        text(
            "INSERT INTO facilities (id, owner_id, name, slug, sport_categories, timezone) "
            "VALUES (:id, :owner_id, 'Test Facility 2', 'test-slug-2', '{\"tennis\"}', 'UTC')"
        ),
        {"id": fid, "owner_id": owner_user["id"]},
    )
    await db_session.commit()

    try:
        with pytest.raises(IntegrityError) as exc:
            await db_session.execute(
                text(
                    "INSERT INTO operating_hours (id, facility_id, day_of_week, is_closed, is_24_hours, open_time, close_time) "
                    "VALUES (gen_random_uuid(), :fid, 1, TRUE, TRUE, NULL, NULL)"
                ),
                {"fid": fid},
            )
            await db_session.commit()
        assert "chk_operating_hours_mode" in str(exc.value)
    finally:
        await db_session.rollback()
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_db_check_constraint_operating_hours_24h_accepted(db_session: AsyncSession, owner_user: Dict):
    """Verify PostgreSQL accepts a legitimate 24-hour continuous schedule."""
    fid = uuid.uuid4()
    await db_session.execute(
        text(
            "INSERT INTO facilities (id, owner_id, name, slug, sport_categories, timezone) "
            "VALUES (:id, :owner_id, 'Test Facility 3', 'test-slug-3', '{\"football\"}', 'UTC')"
        ),
        {"id": fid, "owner_id": owner_user["id"]},
    )
    await db_session.commit()

    try:
        await db_session.execute(
            text(
                "INSERT INTO operating_hours (id, facility_id, day_of_week, is_closed, is_24_hours, open_time, close_time) "
                "VALUES (gen_random_uuid(), :fid, 5, FALSE, TRUE, NULL, NULL)"
            ),
            {"fid": fid},
        )
        await db_session.commit()

        # Read back
        row = (
            await db_session.execute(
                text("SELECT is_24_hours, is_closed, open_time, close_time FROM operating_hours WHERE facility_id = :fid"),
                {"fid": fid},
            )
        ).fetchone()
        assert row is not None
        assert row[0] is True
        assert row[1] is False
        assert row[2] is None
        assert row[3] is None
    finally:
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


# ==============================================================================
# 2. Slug Collision & SAVEPOINT Retry Tests
# ==============================================================================

@pytest.mark.anyio
async def test_slug_collision_retry_with_savepoint(db_session: AsyncSession, owner_user: Dict):
    """Verify that slug collision is resolved through the SAVEPOINT retry loop without aborting the transaction."""
    from unittest.mock import patch

    attempts = 0

    def mock_slug(name):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return "collision-slug-a1b2c3"  # Will collide with existing
        return f"collision-slug-retry-{attempts}"

    # Pre-insert a facility with the colliding slug
    fid_existing = uuid.uuid4()
    await db_session.execute(
        text(
            "INSERT INTO facilities (id, owner_id, name, slug, sport_categories, timezone) "
            "VALUES (:id, :owner_id, 'Collision Test', 'collision-slug-a1b2c3', '{\"tennis\"}', 'UTC')"
        ),
        {"id": fid_existing, "owner_id": owner_user["id"]},
    )
    await db_session.commit()

    try:
        with patch("app.services.facility_service.generate_facility_slug", side_effect=mock_slug):
            facility_create_data = FacilityCreate(
                name="Collision Test",
                sport_categories=["tennis"],
                timezone="UTC",
            )
            facility = await create_facility(db_session, owner_user["id"], facility_create_data)
            assert facility is not None
            assert facility.slug == "collision-slug-retry-2"
            assert attempts == 2

            # Clean up created facility
            await db_session.execute(text("DELETE FROM facilities WHERE id = :id"), {"id": facility.id})
            await db_session.commit()
    finally:
        await db_session.execute(text("DELETE FROM facilities WHERE id = :id"), {"id": fid_existing})
        await db_session.commit()


# ==============================================================================
# 3. Facility CRUD & Tenant Isolation Tests
# ==============================================================================

@pytest.mark.anyio
async def test_facility_creation_owner_success(client: AsyncClient, owner_user: Dict, db_session: AsyncSession):
    """Owner creates facility with valid data and timezone."""
    payload = {
        "name": "Smash Badminton Arena",
        "description": "Premium 6-court indoor facility",
        "sport_categories": ["badminton", "pickleball"],
        "address_line": "100 Court Way",
        "city": "Bengaluru",
        "country": "India",
        "timezone": "Asia/Kolkata",
        "hold_duration_minutes": 15,
    }
    res = await client.post("/api/v1/facilities", json=payload, headers=owner_user["headers"])
    assert res.status_code == 201
    data = res.json()
    assert data["name"] == payload["name"]
    assert data["timezone"] == "Asia/Kolkata"
    assert data["hold_duration_minutes"] == 15
    assert data["is_active"] is True
    assert data["slug"].startswith("smash-badminton-arena-")

    # Cleanup
    await db_session.execute(text("DELETE FROM facilities WHERE id = :id"), {"id": data["id"]})
    await db_session.commit()


@pytest.mark.anyio
async def test_facility_creation_customer_rejected(client: AsyncClient, customer_user: Dict):
    """Customer attempting to create a facility is rejected with HTTP 403."""
    payload = {
        "name": "Customer Attempt Facility",
        "sport_categories": ["football"],
        "timezone": "UTC",
    }
    res = await client.post("/api/v1/facilities", json=payload, headers=customer_user["headers"])
    assert res.status_code == 403


@pytest.mark.anyio
async def test_public_facility_listing_and_filtering(client: AsyncClient, owner_user: Dict, db_session: AsyncSession):
    """Public can browse facilities and filter by sport category and city."""
    # Create two facilities
    f1 = await client.post(
        "/api/v1/facilities",
        json={"name": "Bengaluru Turf", "sport_categories": ["football"], "city": "Bengaluru"},
        headers=owner_user["headers"],
    )
    f2 = await client.post(
        "/api/v1/facilities",
        json={"name": "Mumbai Padel Club", "sport_categories": ["padel"], "city": "Mumbai"},
        headers=owner_user["headers"],
    )
    assert f1.status_code == 201
    assert f2.status_code == 201
    f1_id = f1.json()["id"]
    f2_id = f2.json()["id"]

    try:
        # 1. Unfiltered listing
        res = await client.get("/api/v1/facilities")
        assert res.status_code == 200
        items = res.json()["items"]
        ids = [item["id"] for item in items]
        assert f1_id in ids
        assert f2_id in ids

        # 2. Filter by sport = football
        res_football = await client.get("/api/v1/facilities?sport=football")
        assert res_football.status_code == 200
        football_ids = [item["id"] for item in res_football.json()["items"]]
        assert f1_id in football_ids
        assert f2_id not in football_ids

        # 3. Filter by city = mumbai
        res_city = await client.get("/api/v1/facilities?city=mumbai")
        assert res_city.status_code == 200
        city_ids = [item["id"] for item in res_city.json()["items"]]
        assert f2_id in city_ids
        assert f1_id not in city_ids
    finally:
        await db_session.execute(text("DELETE FROM facilities WHERE id IN (:f1, :f2)"), {"f1": f1_id, "f2": f2_id})
        await db_session.commit()


@pytest.mark.anyio
async def test_cross_tenant_isolation(client: AsyncClient, owner_user: Dict, second_owner_user: Dict, db_session: AsyncSession):
    """Owner B cannot edit, delete, or add resources to Owner A's facility."""
    # Owner A creates facility
    f_res = await client.post(
        "/api/v1/facilities",
        json={"name": "Owner A Facility", "sport_categories": ["tennis"]},
        headers=owner_user["headers"],
    )
    assert f_res.status_code == 201
    fid = f_res.json()["id"]

    try:
        # Owner B tries to update Owner A's facility
        patch_res = await client.patch(
            f"/api/v1/facilities/{fid}",
            json={"name": "Tampered Name"},
            headers=second_owner_user["headers"],
        )
        assert patch_res.status_code == 403

        # Owner B tries to add a resource to Owner A's facility
        res_add = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={"name": "Hacked Court", "sport_type": "tennis"},
            headers=second_owner_user["headers"],
        )
        assert res_add.status_code == 403

        # Owner B tries to delete Owner A's facility
        del_res = await client.delete(
            f"/api/v1/facilities/{fid}",
            headers=second_owner_user["headers"],
        )
        assert del_res.status_code == 403
    finally:
        await db_session.execute(text("DELETE FROM facilities WHERE id = :id"), {"id": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_soft_delete_cascades_to_resources(client: AsyncClient, owner_user: Dict, db_session: AsyncSession):
    """Soft deleting a facility deactivates the facility and its child resources."""
    # Create facility
    f_res = await client.post(
        "/api/v1/facilities",
        json={"name": "Soft Delete Facility", "sport_categories": ["badminton"]},
        headers=owner_user["headers"],
    )
    fid = f_res.json()["id"]

    # Add resource
    r_res = await client.post(
        f"/api/v1/facilities/{fid}/resources",
        json={"name": "Court 1", "sport_type": "badminton"},
        headers=owner_user["headers"],
    )
    rid = r_res.json()["id"]

    try:
        # Delete facility
        del_res = await client.delete(f"/api/v1/facilities/{fid}", headers=owner_user["headers"])
        assert del_res.status_code == 204

        # Verify facility is inactive in DB
        stmt_f = select(Facility.is_active).where(Facility.id == fid)
        assert (await db_session.execute(stmt_f)).scalar_one() is False

        # Verify child resource is also marked inactive in DB
        stmt_r = select(Resource.is_active).where(Resource.id == rid)
        assert (await db_session.execute(stmt_r)).scalar_one() is False

        # Public get facility should return 404
        get_res = await client.get(f"/api/v1/facilities/{fid}")
        assert get_res.status_code == 404

        # Public get resources should return 404 (parent facility inactive)
        get_res_list = await client.get(f"/api/v1/facilities/{fid}/resources")
        assert get_res_list.status_code == 404
    finally:
        await db_session.execute(text("DELETE FROM resources WHERE id = :id"), {"id": rid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :id"), {"id": fid})
        await db_session.commit()


# ==============================================================================
# 4. Resource CRUD Tests
# ==============================================================================

@pytest.mark.anyio
async def test_resource_crud_lifecycle(client: AsyncClient, owner_user: Dict, db_session: AsyncSession):
    """Owner manages resource under their facility."""
    f_res = await client.post(
        "/api/v1/facilities",
        json={"name": "Res Club", "sport_categories": ["badminton"]},
        headers=owner_user["headers"],
    )
    fid = f_res.json()["id"]

    try:
        # Create resource
        res_post = await client.post(
            f"/api/v1/facilities/{fid}/resources",
            json={
                "name": "Court Alpha",
                "sport_type": "badminton",
                "capacity": 4,
                "slot_duration_minutes": 60,
            },
            headers=owner_user["headers"],
        )
        assert res_post.status_code == 201
        rid = res_post.json()["id"]
        assert res_post.json()["capacity"] == 4

        # Update resource
        res_patch = await client.patch(
            f"/api/v1/facilities/{fid}/resources/{rid}",
            json={"name": "Court Alpha Cushioned"},
            headers=owner_user["headers"],
        )
        assert res_patch.status_code == 200
        assert res_patch.json()["name"] == "Court Alpha Cushioned"

        # List resources (public)
        list_res = await client.get(f"/api/v1/facilities/{fid}/resources")
        assert list_res.status_code == 200
        assert len(list_res.json()) == 1

        # Delete resource
        del_res = await client.delete(
            f"/api/v1/facilities/{fid}/resources/{rid}",
            headers=owner_user["headers"],
        )
        assert del_res.status_code == 204

        # List resources now returns 0 active
        list_res_after = await client.get(f"/api/v1/facilities/{fid}/resources")
        assert len(list_res_after.json()) == 0
    finally:
        await db_session.execute(text("DELETE FROM resources WHERE facility_id = :id"), {"id": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :id"), {"id": fid})
        await db_session.commit()


# ==============================================================================
# 5. Operating Hours API Tests
# ==============================================================================

@pytest.mark.anyio
async def test_operating_hours_full_week_replacement(client: AsyncClient, owner_user: Dict, db_session: AsyncSession):
    """Owner replaces 7-day schedule with mixed modes; verified by GET."""
    f_res = await client.post(
        "/api/v1/facilities",
        json={"name": "Hours Facility", "sport_categories": ["tennis"]},
        headers=owner_user["headers"],
    )
    fid = f_res.json()["id"]

    try:
        hours_payload = {
            "hours": [
                {"day_of_week": 0, "is_closed": False, "is_24_hours": False, "open_time": "08:00:00", "close_time": "22:00:00"},
                {"day_of_week": 1, "is_closed": False, "is_24_hours": False, "open_time": "08:00:00", "close_time": "22:00:00"},
                {"day_of_week": 2, "is_closed": False, "is_24_hours": False, "open_time": "08:00:00", "close_time": "22:00:00"},
                {"day_of_week": 3, "is_closed": False, "is_24_hours": False, "open_time": "08:00:00", "close_time": "22:00:00"},
                {"day_of_week": 4, "is_closed": False, "is_24_hours": False, "open_time": "18:00:00", "close_time": "02:00:00"}, # Overnight
                {"day_of_week": 5, "is_closed": False, "is_24_hours": True, "open_time": None, "close_time": None}, # 24h
                {"day_of_week": 6, "is_closed": True, "is_24_hours": False, "open_time": None, "close_time": None}, # Closed
            ]
        }
        put_res = await client.put(f"/api/v1/facilities/{fid}/hours", json=hours_payload, headers=owner_user["headers"])
        assert put_res.status_code == 200
        entries = put_res.json()
        assert len(entries) == 7

        # GET hours public
        get_res = await client.get(f"/api/v1/facilities/{fid}/hours")
        assert get_res.status_code == 200
        days = get_res.json()
        assert len(days) == 7
        assert days[4]["open_time"] == "18:00:00"
        assert days[4]["close_time"] == "02:00:00"
        assert days[5]["is_24_hours"] is True
        assert days[6]["is_closed"] is True

        # Test zero-duration rejection
        invalid_hours = {
            "hours": [
                {"day_of_week": 0, "is_closed": False, "open_time": "08:00:00", "close_time": "08:00:00"},
                *hours_payload["hours"][1:],
            ]
        }
        bad_put = await client.put(f"/api/v1/facilities/{fid}/hours", json=invalid_hours, headers=owner_user["headers"])
        assert bad_put.status_code == 422
    finally:
        await db_session.execute(text("DELETE FROM operating_hours WHERE facility_id = :id"), {"id": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :id"), {"id": fid})
        await db_session.commit()


# ==============================================================================
# 6. Blackout Dates API Tests
# ==============================================================================

@pytest.mark.anyio
async def test_blackout_dates_crud_and_duplicate_conflict(client: AsyncClient, owner_user: Dict, db_session: AsyncSession):
    """Owner manages blackout dates and duplicate dates raise 409 Conflict."""
    f_res = await client.post(
        "/api/v1/facilities",
        json={"name": "Blackout Facility", "sport_categories": ["cricket"]},
        headers=owner_user["headers"],
    )
    fid = f_res.json()["id"]

    try:
        # Create blackout date
        post_res = await client.post(
            f"/api/v1/facilities/{fid}/blackouts",
            json={"date": "2026-12-25", "reason": "Christmas Day"},
            headers=owner_user["headers"],
        )
        assert post_res.status_code == 201
        bid = post_res.json()["id"]
        assert post_res.json()["date"] == "2026-12-25"

        # Attempt duplicate date
        dup_res = await client.post(
            f"/api/v1/facilities/{fid}/blackouts",
            json={"date": "2026-12-25", "reason": "Duplicate Attempt"},
            headers=owner_user["headers"],
        )
        assert dup_res.status_code == 409

        # List blackouts
        list_res = await client.get(f"/api/v1/facilities/{fid}/blackouts")
        assert list_res.status_code == 200
        assert len(list_res.json()) == 1

        # Delete blackout
        del_res = await client.delete(
            f"/api/v1/facilities/{fid}/blackouts/{bid}",
            headers=owner_user["headers"],
        )
        assert del_res.status_code == 204

        # List now empty
        assert len((await client.get(f"/api/v1/facilities/{fid}/blackouts")).json()) == 0
    finally:
        await db_session.execute(text("DELETE FROM blackout_dates WHERE facility_id = :id"), {"id": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :id"), {"id": fid})
        await db_session.commit()


# ==============================================================================
# 7. Relational Integrity: Hard Delete Blocked via ON DELETE RESTRICT
# ==============================================================================

@pytest.mark.anyio
async def test_hard_delete_blocked_by_on_delete_restrict(client: AsyncClient, owner_user: Dict, db_session: AsyncSession):
    """Direct SQL DELETE FROM facilities is physically blocked when child resources exist."""
    f_res = await client.post(
        "/api/v1/facilities",
        json={"name": "Restrict Facility", "sport_categories": ["football"]},
        headers=owner_user["headers"],
    )
    fid = f_res.json()["id"]

    r_res = await client.post(
        f"/api/v1/facilities/{fid}/resources",
        json={"name": "Turf Alpha", "sport_type": "football"},
        headers=owner_user["headers"],
    )
    rid = r_res.json()["id"]

    try:
        with pytest.raises(IntegrityError) as exc:
            await db_session.execute(text("DELETE FROM facilities WHERE id = :id"), {"id": fid})
            await db_session.commit()
        # Verify foreign key restriction error
        assert "resources_facility_id_fkey" in str(exc.value) or "violates RESTRICT setting" in str(exc.value)
    finally:
        await db_session.rollback()
        await db_session.execute(text("DELETE FROM resources WHERE id = :id"), {"id": rid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :id"), {"id": fid})
        await db_session.commit()


# ==============================================================================
# 8. Owner Listing, Management Reads & Reactivation Tests (M7 Support)
# ==============================================================================

@pytest.mark.anyio
async def test_owner_facilities_mine_listing_pagination_and_isolation(
    client: AsyncClient,
    owner_user: Dict,
    second_owner_user: Dict,
    customer_user: Dict,
    db_session: AsyncSession,
):
    """Owner /facilities/mine lists active & inactive own facilities with pagination and strict tenant isolation."""
    created_ids = []
    try:
        # Unauthenticated & customer rejected
        assert (await client.get("/api/v1/facilities/mine")).status_code == 401
        assert (await client.get("/api/v1/facilities/mine", headers=customer_user["headers"])).status_code == 403

        # Owner A creates 2 facilities and deactivates one
        f1 = await client.post(
            "/api/v1/facilities",
            json={"name": "Owner A Active", "sport_categories": ["tennis"]},
            headers=owner_user["headers"],
        )
        f2 = await client.post(
            "/api/v1/facilities",
            json={"name": "Owner A Inactive", "sport_categories": ["badminton"]},
            headers=owner_user["headers"],
        )
        # Owner B creates 1 facility
        f3 = await client.post(
            "/api/v1/facilities",
            json={"name": "Owner B Facility", "sport_categories": ["padel"]},
            headers=second_owner_user["headers"],
        )
        assert f1.status_code == 201 and f2.status_code == 201 and f3.status_code == 201
        f1_id, f2_id, f3_id = f1.json()["id"], f2.json()["id"], f3.json()["id"]
        created_ids.extend([f1_id, f2_id, f3_id])

        del_f2 = await client.delete(f"/api/v1/facilities/{f2_id}", headers=owner_user["headers"])
        assert del_f2.status_code == 204

        # Owner A /mine returns both active and inactive own facilities, never Owner B's
        mine_all = await client.get("/api/v1/facilities/mine", headers=owner_user["headers"])
        assert mine_all.status_code == 200
        body_all = mine_all.json()
        assert body_all["total"] == 2
        returned_ids = {item["id"] for item in body_all["items"]}
        assert returned_ids == {f1_id, f2_id}
        assert f3_id not in returned_ids

        # Filter is_active=true / is_active=false
        mine_active = await client.get("/api/v1/facilities/mine?is_active=true", headers=owner_user["headers"])
        assert [i["id"] for i in mine_active.json()["items"]] == [f1_id]

        mine_inactive = await client.get("/api/v1/facilities/mine?is_active=false", headers=owner_user["headers"])
        assert [i["id"] for i in mine_inactive.json()["items"]] == [f2_id]

        # Pagination
        p1 = await client.get("/api/v1/facilities/mine?page=1&limit=1", headers=owner_user["headers"])
        p2 = await client.get("/api/v1/facilities/mine?page=2&limit=1", headers=owner_user["headers"])
        assert p1.status_code == 200 and p2.status_code == 200
        assert p1.json()["total"] == 2 and p1.json()["pages"] == 2
        assert len(p1.json()["items"]) == 1 and len(p2.json()["items"]) == 1
        assert p1.json()["items"][0]["id"] != p2.json()["items"][0]["id"]

        # Public listing still excludes inactive f2
        pub = await client.get("/api/v1/facilities?limit=100")
        pub_ids = {item["id"] for item in pub.json()["items"]}
        assert f1_id in pub_ids
        assert f2_id not in pub_ids
    finally:
        if created_ids:
            await db_session.execute(
                text("DELETE FROM facilities WHERE id = ANY(:ids)"),
                {"ids": created_ids},
            )
            await db_session.commit()


@pytest.mark.anyio
async def test_facility_reactivation_preserves_inactive_children_and_isolation(
    client: AsyncClient,
    owner_user: Dict,
    second_owner_user: Dict,
    customer_user: Dict,
    db_session: AsyncSession,
):
    """Deactivating a facility cascades to resources; reactivating facility leaves child resources inactive."""
    f_res = await client.post(
        "/api/v1/facilities",
        json={"name": "Reactivate Venue", "sport_categories": ["tennis"]},
        headers=owner_user["headers"],
    )
    fid = f_res.json()["id"]
    r1 = (await client.post(
        f"/api/v1/facilities/{fid}/resources",
        json={"name": "Court 1", "sport_type": "tennis"},
        headers=owner_user["headers"],
    )).json()["id"]
    r2 = (await client.post(
        f"/api/v1/facilities/{fid}/resources",
        json={"name": "Court 2", "sport_type": "tennis"},
        headers=owner_user["headers"],
    )).json()["id"]

    try:
        # Soft-delete facility -> cascades to r1, r2
        assert (await client.delete(f"/api/v1/facilities/{fid}", headers=owner_user["headers"])).status_code == 204

        # Public endpoints return 404 for inactive facility
        assert (await client.get(f"/api/v1/facilities/{fid}")).status_code == 404
        assert (await client.get(f"/api/v1/facilities/{fid}/resources")).status_code == 404
        assert (await client.get(f"/api/v1/facilities/{fid}/hours")).status_code == 404
        assert (await client.get(f"/api/v1/facilities/{fid}/blackouts")).status_code == 404

        # Owner management reads work on inactive facility & inspect inactive resources
        manage_fac = await client.get(f"/api/v1/facilities/{fid}/manage", headers=owner_user["headers"])
        assert manage_fac.status_code == 200
        assert manage_fac.json()["is_active"] is False

        manage_res = await client.get(f"/api/v1/facilities/{fid}/resources/manage", headers=owner_user["headers"])
        assert manage_res.status_code == 200
        assert len(manage_res.json()) == 2
        assert all(r["is_active"] is False for r in manage_res.json())

        assert (await client.get(f"/api/v1/facilities/{fid}/hours/manage", headers=owner_user["headers"])).status_code == 200
        assert (await client.get(f"/api/v1/facilities/{fid}/blackouts/manage", headers=owner_user["headers"])).status_code == 200

        # Cross-tenant & customer rejected on management/reactivation endpoints
        assert (await client.get(f"/api/v1/facilities/{fid}/manage", headers=second_owner_user["headers"])).status_code == 403
        assert (await client.get(f"/api/v1/facilities/{fid}/manage", headers=customer_user["headers"])).status_code == 403
        assert (await client.post(f"/api/v1/facilities/{fid}/activate", headers=second_owner_user["headers"])).status_code == 403
        assert (await client.post(f"/api/v1/facilities/{fid}/activate", headers=customer_user["headers"])).status_code == 403
        assert (await client.patch(f"/api/v1/facilities/{fid}", json={"is_active": True}, headers=second_owner_user["headers"])).status_code == 403

        # Reactivate facility via POST /activate
        act_res = await client.post(f"/api/v1/facilities/{fid}/activate", headers=owner_user["headers"])
        assert act_res.status_code == 200
        assert act_res.json()["is_active"] is True

        # Facility is public again, but child resources MUST still be inactive!
        assert (await client.get(f"/api/v1/facilities/{fid}")).status_code == 200
        pub_resources = await client.get(f"/api/v1/facilities/{fid}/resources")
        assert pub_resources.status_code == 200
        assert pub_resources.json() == []

        # Also test deactivation & reactivation via PATCH is_active
        patch_deact = await client.patch(
            f"/api/v1/facilities/{fid}",
            json={"is_active": False},
            headers=owner_user["headers"],
        )
        assert patch_deact.status_code == 200
        assert patch_deact.json()["is_active"] is False

        patch_react = await client.patch(
            f"/api/v1/facilities/{fid}",
            json={"is_active": True},
            headers=owner_user["headers"],
        )
        assert patch_react.status_code == 200
        assert patch_react.json()["is_active"] is True
        assert (await client.get(f"/api/v1/facilities/{fid}/resources")).json() == []
    finally:
        await db_session.execute(text("DELETE FROM resources WHERE facility_id = :fid"), {"fid": fid})
        await db_session.execute(text("DELETE FROM facilities WHERE id = :fid"), {"fid": fid})
        await db_session.commit()


@pytest.mark.anyio
async def test_resource_reactivation_management_reads_and_tenant_isolation(
    client: AsyncClient,
    owner_user: Dict,
    second_owner_user: Dict,
    customer_user: Dict,
    db_session: AsyncSession,
):
    """Owner can inspect inactive resources, reactivate them, and cross-facility/tenant attempts fail."""
    f1_id = (await client.post(
        "/api/v1/facilities",
        json={"name": "Owner A Fac 1", "sport_categories": ["badminton"]},
        headers=owner_user["headers"],
    )).json()["id"]
    f2_id = (await client.post(
        "/api/v1/facilities",
        json={"name": "Owner A Fac 2", "sport_categories": ["badminton"]},
        headers=owner_user["headers"],
    )).json()["id"]
    rid = (await client.post(
        f"/api/v1/facilities/{f1_id}/resources",
        json={"name": "Court Alpha", "sport_type": "badminton"},
        headers=owner_user["headers"],
    )).json()["id"]

    # Create admin user to verify existing admin governance rule remains intact
    admin_uid = uuid.uuid4()
    admin_user = User(
        id=admin_uid,
        email=f"admin_{admin_uid.hex[:8]}@reserva-test.com",
        hashed_password="$2b$12$e80yqXw4HlEwZq0qM5i3E.j5a4c6P.W3I2mK1i7N9o1q2w3e4r5t6",
        full_name="Admin Verifier",
        role=UserRole.ADMIN,
        is_active=True,
    )
    db_session.add(admin_user)
    await db_session.commit()
    admin_token = create_access_token(user_id=admin_uid, email=admin_user.email, role=UserRole.ADMIN.value)
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    try:
        # Deactivate resource
        assert (await client.delete(f"/api/v1/facilities/{f1_id}/resources/{rid}", headers=owner_user["headers"])).status_code == 204

        # Public listing excludes inactive resource
        assert (await client.get(f"/api/v1/facilities/{f1_id}/resources")).json() == []

        # Management listing exposes inactive resource and supports is_active filter
        mgmt_all = await client.get(f"/api/v1/facilities/{f1_id}/resources/manage", headers=owner_user["headers"])
        assert mgmt_all.status_code == 200
        assert len(mgmt_all.json()) == 1 and mgmt_all.json()[0]["is_active"] is False

        mgmt_active = await client.get(f"/api/v1/facilities/{f1_id}/resources/manage?is_active=true", headers=owner_user["headers"])
        assert mgmt_active.json() == []

        # Cross-tenant & customer rejected
        assert (await client.get(f"/api/v1/facilities/{f1_id}/resources/manage", headers=second_owner_user["headers"])).status_code == 403
        assert (await client.get(f"/api/v1/facilities/{f1_id}/resources/manage", headers=customer_user["headers"])).status_code == 403
        assert (await client.post(f"/api/v1/facilities/{f1_id}/resources/{rid}/activate", headers=second_owner_user["headers"])).status_code == 403
        assert (await client.post(f"/api/v1/facilities/{f1_id}/resources/{rid}/activate", headers=customer_user["headers"])).status_code == 403

        # Wrong parent facility rejected with 404 (ownership verified through parent facility)
        assert (await client.post(f"/api/v1/facilities/{f2_id}/resources/{rid}/activate", headers=owner_user["headers"])).status_code == 404

        # Reactivate via POST /activate
        act_res = await client.post(f"/api/v1/facilities/{f1_id}/resources/{rid}/activate", headers=owner_user["headers"])
        assert act_res.status_code == 200
        assert act_res.json()["is_active"] is True
        assert len((await client.get(f"/api/v1/facilities/{f1_id}/resources")).json()) == 1

        # Deactivate & reactivate via PATCH is_active
        assert (await client.patch(
            f"/api/v1/facilities/{f1_id}/resources/{rid}",
            json={"is_active": False},
            headers=owner_user["headers"],
        )).json()["is_active"] is False
        assert (await client.patch(
            f"/api/v1/facilities/{f1_id}/resources/{rid}",
            json={"is_active": True, "name": "Court Alpha Pro"},
            headers=owner_user["headers"],
        )).json()["name"] == "Court Alpha Pro"

        # Existing admin authorization preserved: admin can read /manage, cannot POST /facilities
        assert (await client.get(f"/api/v1/facilities/{f1_id}/resources/manage", headers=admin_headers)).status_code == 200
        assert (await client.post(
            "/api/v1/facilities",
            json={"name": "Admin Blocked", "sport_categories": ["tennis"]},
            headers=admin_headers,
        )).status_code == 403
    finally:
        await db_session.execute(text("DELETE FROM resources WHERE facility_id IN (:f1, :f2)"), {"f1": f1_id, "f2": f2_id})
        await db_session.execute(text("DELETE FROM facilities WHERE id IN (:f1, :f2)"), {"f1": f1_id, "f2": f2_id})
        await db_session.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": admin_uid})
        await db_session.commit()
