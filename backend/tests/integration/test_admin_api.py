"""
Live PostgreSQL Integration Tests for Admin Governance Endpoints (M5 Phase 4 Plan v2.3).
Covers:
- GET /api/v1/admin/users (pagination, role/is_active/escaped-search filters, no hashed_password)
- PATCH /api/v1/admin/users/{id} (activation/deactivation, token revocation, self-deactivation, strict validation)
- GET /api/v1/admin/facilities (cross-tenant listing with owner_email, is_active filter, pagination)
"""
from datetime import datetime, timedelta, timezone
from typing import AsyncGenerator, Dict, List
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password, hash_token
from app.main import app
from app.models.enums import UserRole
from app.models.facility import Facility
from app.models.refresh_token import RefreshToken
from app.models.user import User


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
    role: UserRole,
    email: str,
    full_name: str,
    password: str = "AdminPass123!",
    is_active: bool = True,
) -> Dict:
    uid = uuid.uuid4()
    user = User(
        id=uid,
        email=email,
        hashed_password=hash_password(password),
        full_name=full_name,
        role=role,
        is_active=is_active,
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


async def _cleanup(
    db: AsyncSession,
    *,
    facility_ids: List[uuid.UUID],
    user_ids: List[uuid.UUID],
) -> None:
    if facility_ids:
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


@pytest.mark.anyio
async def test_admin_endpoints_reject_unauthenticated_and_non_admin_roles(
    client: AsyncClient, db_session: AsyncSession
):
    tag = uuid.uuid4().hex[:8]
    customer = await _create_user(
        db_session, role=UserRole.CUSTOMER, email=f"rbac_c_{tag}@ex.com", full_name="Cust RBAC"
    )
    owner = await _create_user(
        db_session, role=UserRole.OWNER, email=f"rbac_o_{tag}@ex.com", full_name="Owner RBAC"
    )
    target = await _create_user(
        db_session, role=UserRole.CUSTOMER, email=f"rbac_t_{tag}@ex.com", full_name="Target RBAC"
    )

    try:
        calls = [
            ("GET", "/api/v1/admin/users", None),
            ("PATCH", f"/api/v1/admin/users/{target['id']}", {"is_active": False}),
            ("POST", f"/api/v1/admin/users/{target['id']}/erase", None),
            ("GET", "/api/v1/admin/facilities", None),
        ]
        for method, path, json_body in calls:
            unauth = await client.request(method, path, json=json_body)
            assert unauth.status_code == 401
            for caller in (customer, owner):
                res = await client.request(method, path, json=json_body, headers=caller["headers"])
                assert res.status_code == 403
    finally:
        await _cleanup(
            db_session,
            facility_ids=[],
            user_ids=[customer["id"], owner["id"], target["id"]],
        )


@pytest.mark.anyio
async def test_admin_list_users_pagination_filters_and_escaped_wildcards(
    client: AsyncClient, db_session: AsyncSession
):
    tag = uuid.uuid4().hex[:8]
    admin = await _create_user(
        db_session, role=UserRole.ADMIN, email=f"adm_{tag}@ex.com", full_name=f"Adm {tag}"
    )
    c1 = await _create_user(
        db_session, role=UserRole.CUSTOMER, email=f"u1_{tag}@ex.com", full_name=f"Search_{tag}_A", is_active=True
    )
    c2 = await _create_user(
        db_session, role=UserRole.CUSTOMER, email=f"u2_{tag}@ex.com", full_name=f"Search_{tag}_B", is_active=False
    )
    c_wild = await _create_user(
        db_session, role=UserRole.CUSTOMER, email=f"wild_{tag}@ex.com", full_name=f"Literal%_{tag}", is_active=True
    )
    o1 = await _create_user(
        db_session, role=UserRole.OWNER, email=f"own1_{tag}@ex.com", full_name=f"Search_{tag}_O1", is_active=True
    )

    try:
        # 1. Search by unique tag + pagination
        res_p1 = await client.get(
            f"/api/v1/admin/users?search=Search_{tag}&page=1&limit=2",
            headers=admin["headers"],
        )
        assert res_p1.status_code == 200
        body_p1 = res_p1.json()
        assert body_p1["total"] == 3
        assert body_p1["page"] == 1
        assert body_p1["limit"] == 2
        assert body_p1["pages"] == 2
        assert len(body_p1["items"]) == 2
        for item in body_p1["items"]:
            assert "hashed_password" not in item
            assert {"id", "email", "full_name", "role", "is_active", "created_at"}.issubset(item.keys())

        res_p2 = await client.get(
            f"/api/v1/admin/users?search=Search_{tag}&page=2&limit=2",
            headers=admin["headers"],
        )
        assert res_p2.status_code == 200
        assert len(res_p2.json()["items"]) == 1

        # 2. Combined role & is_active filters
        res_cust_inactive = await client.get(
            f"/api/v1/admin/users?search=Search_{tag}&role=customer&is_active=false",
            headers=admin["headers"],
        )
        assert res_cust_inactive.status_code == 200
        assert [u["id"] for u in res_cust_inactive.json()["items"]] == [str(c2["id"])]

        # 3. Literal wildcard characters ('%_') must be escaped and match ONLY c_wild
        res_wild = await client.get(
            f"/api/v1/admin/users?search={tag}",
            headers=admin["headers"],
        )
        assert res_wild.json()["total"] == 5

        from urllib.parse import quote
        encoded_term = quote(f"Literal%_{tag}", safe="")
        res_escaped = await client.get(
            f"/api/v1/admin/users?search={encoded_term}",
            headers=admin["headers"],
        )
        assert res_escaped.status_code == 200
        escaped_items = res_escaped.json()["items"]
        assert len(escaped_items) == 1
        assert escaped_items[0]["id"] == str(c_wild["id"])

        # 4. Pagination bounds (limit > 100 or page < 1 -> 422)
        assert (
            await client.get("/api/v1/admin/users?limit=101", headers=admin["headers"])
        ).status_code == 422
        assert (
            await client.get("/api/v1/admin/users?page=0", headers=admin["headers"])
        ).status_code == 422
    finally:
        await _cleanup(
            db_session,
            facility_ids=[],
            user_ids=[admin["id"], c1["id"], c2["id"], c_wild["id"], o1["id"]],
        )


@pytest.mark.anyio
async def test_admin_list_facilities_cross_tenant_with_owner_email_and_filter(
    client: AsyncClient, db_session: AsyncSession
):
    tag = uuid.uuid4().hex[:8]
    admin = await _create_user(
        db_session, role=UserRole.ADMIN, email=f"fac_adm_{tag}@ex.com", full_name="Fac Admin"
    )
    owner_a = await _create_user(
        db_session, role=UserRole.OWNER, email=f"fac_oa_{tag}@ex.com", full_name="Owner A"
    )
    owner_b = await _create_user(
        db_session, role=UserRole.OWNER, email=f"fac_ob_{tag}@ex.com", full_name="Owner B"
    )

    fac_a = Facility(
        id=uuid.uuid4(),
        owner_id=owner_a["id"],
        name=f"CrossA {tag}",
        slug=f"cross-a-{tag}",
        sport_categories=["tennis"],
        timezone="UTC",
        is_active=True,
    )
    fac_b = Facility(
        id=uuid.uuid4(),
        owner_id=owner_b["id"],
        name=f"CrossB {tag}",
        slug=f"cross-b-{tag}",
        sport_categories=["squash"],
        timezone="Asia/Kolkata",
        is_active=False,
    )
    db_session.add_all([fac_a, fac_b])
    await db_session.commit()

    try:
        res_all = await client.get(
            "/api/v1/admin/facilities?page=1&limit=100",
            headers=admin["headers"],
        )
        assert res_all.status_code == 200
        body = res_all.json()
        assert body["page"] == 1
        assert body["limit"] == 100
        by_id = {f["id"]: f for f in body["items"]}
        assert str(fac_a.id) in by_id
        assert str(fac_b.id) in by_id
        assert by_id[str(fac_a.id)]["owner_email"] == owner_a["email"]
        assert by_id[str(fac_b.id)]["owner_email"] == owner_b["email"]

        res_inactive = await client.get(
            "/api/v1/admin/facilities?is_active=false&limit=100",
            headers=admin["headers"],
        )
        assert res_inactive.status_code == 200
        inactive_ids = {f["id"] for f in res_inactive.json()["items"]}
        assert str(fac_b.id) in inactive_ids
        assert str(fac_a.id) not in inactive_ids

        assert (
            await client.get("/api/v1/admin/facilities?limit=101", headers=admin["headers"])
        ).status_code == 422
    finally:
        await _cleanup(
            db_session,
            facility_ids=[fac_a.id, fac_b.id],
            user_ids=[admin["id"], owner_a["id"], owner_b["id"]],
        )


@pytest.mark.anyio
async def test_admin_patch_user_validation_self_guard_and_token_revocation(
    client: AsyncClient, db_session: AsyncSession
):
    tag = uuid.uuid4().hex[:8]
    admin = await _create_user(
        db_session, role=UserRole.ADMIN, email=f"patch_adm_{tag}@ex.com", full_name="Patch Admin"
    )
    customer = await _create_user(
        db_session,
        role=UserRole.CUSTOMER,
        email=f"patch_cust_{tag}@ex.com",
        full_name="Patch Customer",
        password="TargetPassword123!",
    )

    try:
        # 1. Unexpected fields strictly rejected (422) & unknown user -> 404
        assert (
            await client.patch(
                f"/api/v1/admin/users/{customer['id']}",
                json={"is_active": False, "role": "admin"},
                headers=admin["headers"],
            )
        ).status_code == 422
        assert (
            await client.patch(
                f"/api/v1/admin/users/{customer['id']}",
                json={"is_active": False, "request_erasure": True},
                headers=admin["headers"],
            )
        ).status_code == 422
        assert (
            await client.patch(
                f"/api/v1/admin/users/{uuid.uuid4()}",
                json={"is_active": False},
                headers=admin["headers"],
            )
        ).status_code == 404

        # 2. Self-deactivation rejected with 409; DB stays is_active=True
        res_self = await client.patch(
            f"/api/v1/admin/users/{admin['id']}",
            json={"is_active": False},
            headers=admin["headers"],
        )
        assert res_self.status_code == 409
        admin_active = (
            await db_session.execute(
                text("SELECT is_active FROM users WHERE id = :uid"), {"uid": admin["id"]}
            )
        ).scalar_one()
        assert admin_active is True

        # 3. Customer logs in -> creates active refresh token in DB
        login_res = await client.post(
            "/api/v1/auth/login",
            json={"email": customer["email"], "password": customer["password"]},
        )
        assert login_res.status_code == 200
        cust_access = login_res.json()["access_token"]
        rt_cookie = login_res.cookies.get("refresh_token")
        csrf_cookie = login_res.cookies.get("csrf_token")
        assert rt_cookie and csrf_cookie

        # Also add a second active token row to verify batch revocation
        db_session.add(
            RefreshToken(
                id=uuid.uuid4(),
                user_id=customer["id"],
                token_hash=hash_token(f"second-rt-{tag}"),
                csrf_token_hash=hash_token(f"second-csrf-{tag}"),
                family_id=uuid.uuid4(),
                expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            )
        )
        await db_session.commit()

        # 4. Deactivate customer -> 200 OK, PII kept, ALL refresh tokens revoked in DB
        deact_res = await client.patch(
            f"/api/v1/admin/users/{customer['id']}",
            json={"is_active": False},
            headers=admin["headers"],
        )
        assert deact_res.status_code == 200
        assert deact_res.json()["is_active"] is False
        assert deact_res.json()["email"] == customer["email"]
        assert "hashed_password" not in deact_res.json()

        db_session.expire_all()
        user_row = (
            await db_session.execute(
                text("SELECT is_active, email, full_name FROM users WHERE id = :uid"),
                {"uid": customer["id"]},
            )
        ).mappings().one()
        assert user_row["is_active"] is False
        assert user_row["email"] == customer["email"]
        assert user_row["full_name"] == "Patch Customer"

        unrevoked = (
            await db_session.execute(
                text(
                    "SELECT count(*) FROM refresh_tokens WHERE user_id = :uid AND revoked_at IS NULL"
                ),
                {"uid": customer["id"]},
            )
        ).scalar_one()
        assert unrevoked == 0

        # Active JWT and refresh cookie both rejected
        assert (
            await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {cust_access}"})
        ).status_code == 401
        assert (
            await client.post(
                "/api/v1/auth/refresh",
                cookies={"refresh_token": rt_cookie, "csrf_token": csrf_cookie},
                headers={"X-CSRF-Token": csrf_cookie},
            )
        ).status_code == 401

        # 5. Reactivate customer -> 200 OK, login works again
        react_res = await client.patch(
            f"/api/v1/admin/users/{customer['id']}",
            json={"is_active": True},
            headers=admin["headers"],
        )
        assert react_res.status_code == 200
        assert react_res.json()["is_active"] is True
        relogin_res = await client.post(
            "/api/v1/auth/login",
            json={"email": customer["email"], "password": customer["password"]},
        )
        assert relogin_res.status_code == 200
    finally:
        await _cleanup(
            db_session,
            facility_ids=[],
            user_ids=[admin["id"], customer["id"]],
        )
