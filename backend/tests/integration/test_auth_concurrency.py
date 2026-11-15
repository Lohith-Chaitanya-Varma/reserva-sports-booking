"""
Refresh Token Concurrency, Grace Window & Replay Protection Test Suite
Phase 2 (Milestone 1, Part 2): Comprehensive Verification of Multi-Tab Concurrency

Test Requirements Covered:
  1. Simultaneous refresh requests from two independent browser sessions
  2. Five concurrent refresh requests using the exact same refresh token
  3. Exactly one standard token rotation among concurrent requests
  4. Other concurrent requests resolving through the 30-second grace window
  5. Grace responses returning a valid access token while omitting Set-Cookie for refresh_token
  6. Replay of an old token after 30 seconds triggers reuse detection
  7. Family-wide revocation after malicious reuse detection
  8. Verification that the legitimate active refresh token also fails after family revocation
  9. Expired refresh token rejection
  10. CSRF validation during concurrent refresh requests
  11. Deterministic grace window exact boundary tests (<= 30s vs > 30s)
  12. Stale worker / race rejection on revoked token outside grace window
"""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from typing import AsyncGenerator, Dict, List, Tuple

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from unittest.mock import patch

from app.core.config import settings
from app.core.security import decode_access_token, hash_token
from app.db.session import async_session_factory, engine
from app.main import app
from app.models.refresh_token import RefreshToken
from app.models.user import User


# ==============================================================================
# Fixtures & Data Isolation
# ==============================================================================

@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
async def cleanup_db_engine():
    """Ensure engine pool connections are cleanly disposed within each test's event loop."""
    yield
    await engine.dispose()


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provides a dedicated async SQLAlchemy session."""
    async with async_session_factory() as session:
        yield session


async def create_isolated_user(client: AsyncClient) -> Dict[str, str]:
    """Helper to create and register an isolated user."""
    suffix = uuid.uuid4().hex[:10]
    email = f"user_{suffix}@concurrency-test.internal"
    password = "ValidPassword123!"
    full_name = f"Concurrency User {suffix}"

    res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": full_name,
            "role": "customer",
        },
    )
    assert res.status_code == 201, f"User registration failed: {res.text}"
    user_id = res.json()["id"]

    return {
        "id": user_id,
        "email": email,
        "password": password,
        "full_name": full_name,
    }


async def cleanup_user_records(user_id: str, db: AsyncSession):
    """Strict data cleanup for an isolated user."""
    try:
        await db.execute(
            text("DELETE FROM refresh_tokens WHERE user_id = :uid"),
            {"uid": user_id},
        )
        await db.execute(
            text("DELETE FROM users WHERE id = :uid"),
            {"uid": user_id},
        )
        await db.commit()
    except Exception:
        await db.rollback()


def extract_cookie_from_response(res, name: str) -> str | None:
    """Extract cookie value directly from response Set-Cookie headers avoiding jar conflicts."""
    for h in res.headers.get_list("set-cookie"):
        if h.startswith(f"{name}="):
            return h.split(";")[0].split("=", 1)[1]
    return None


async def login_user(
    transport: ASGITransport, user: Dict[str, str]
) -> Tuple[str, str, str]:
    """Helper to login and extract (access_token, plain_refresh_token, plain_csrf_token)."""
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/auth/login",
            json={"email": user["email"], "password": user["password"]},
        )
        assert res.status_code == 200, f"Login failed: {res.text}"
        access_token = res.json()["access_token"]
        refresh_token = extract_cookie_from_response(res, "refresh_token")
        csrf_token = extract_cookie_from_response(res, "csrf_token")
        assert refresh_token and csrf_token, "Login did not return required cookies"
        return access_token, refresh_token, csrf_token


# ==============================================================================
# 1. Simultaneous Refresh From Two Independent Browser Sessions
# ==============================================================================

@pytest.mark.anyio
async def test_tc_conc_01_simultaneous_two_independent_sessions(db_session: AsyncSession):
    """
    Verify simultaneous refresh requests from two independent user sessions.
    Both requests execute concurrently against real PostgreSQL and both succeed
    independently without session cross-talk, deadlock, or interference.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        user_a = await create_isolated_user(client)
        user_b = await create_isolated_user(client)

    try:
        _, rt_a, csrf_a = await login_user(transport, user_a)
        _, rt_b, csrf_b = await login_user(transport, user_b)

        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            cookies={"refresh_token": rt_a, "csrf_token": csrf_a},
        ) as client_a, AsyncClient(
            transport=transport,
            base_url="http://test",
            cookies={"refresh_token": rt_b, "csrf_token": csrf_b},
        ) as client_b:

            # Execute simultaneous refresh for both independent sessions
            res_a, res_b = await asyncio.gather(
                client_a.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf_a}),
                client_b.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf_b}),
            )

            assert res_a.status_code == 200
            assert res_b.status_code == 200

            claims_a = decode_access_token(res_a.json()["access_token"])
            claims_b = decode_access_token(res_b.json()["access_token"])

            assert claims_a["sub"] == user_a["id"]
            assert claims_b["sub"] == user_b["id"]
            assert claims_a["sub"] != claims_b["sub"]

            # Both sessions must receive rotated cookies
            new_rt_a = extract_cookie_from_response(res_a, "refresh_token")
            new_rt_b = extract_cookie_from_response(res_b, "refresh_token")
            assert new_rt_a is not None and new_rt_a != rt_a
            assert new_rt_b is not None and new_rt_b != rt_b

    finally:
        await cleanup_user_records(user_a["id"], db_session)
        await cleanup_user_records(user_b["id"], db_session)


# ==============================================================================
# 2. Five Concurrent Refresh Requests Using the Same Refresh Token
# 3. Exactly One Standard Token Rotation
# 4. Other Requests Resolving Through 30s Grace Window
# 5. Grace Responses Omit Set-Cookie For Refresh Token
# ==============================================================================

@pytest.mark.anyio
async def test_tc_conc_02_five_concurrent_refreshes_single_rotation_and_grace_responses(
    db_session: AsyncSession,
):
    """
    Verify multi-tab race condition:
    Five concurrent requests send the exact same refresh token and CSRF token.
    Enforces:
      - All 5 requests return HTTP 200 with valid access tokens.
      - Exactly 1 request acquires the lock first and performs standard rotation (returns Set-Cookie).
      - Exactly 4 requests resolve via the 30s grace window (omit Set-Cookie for refresh_token).
      - Database records exactly 2 tokens in the family (1 revoked parent, 1 active child).
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        user = await create_isolated_user(client)

    try:
        _, original_rt, original_csrf = await login_user(transport, user)
        original_rt_hash = hash_token(original_rt)

        # Create 5 independent clients simulating 5 simultaneous browser tabs
        clients = [
            AsyncClient(
                transport=transport,
                base_url="http://test",
                cookies={"refresh_token": original_rt, "csrf_token": original_csrf},
            )
            for _ in range(5)
        ]

        # Dispatch 5 simultaneous refresh requests
        tasks = [
            c.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": original_csrf})
            for c in clients
        ]
        responses = await asyncio.gather(*tasks)

        # 1. All 5 must succeed with HTTP 200
        for i, resp in enumerate(responses):
            assert resp.status_code == 200, f"Request {i+1} failed: {resp.text}"
            body = resp.json()
            assert "access_token" in body
            claims = decode_access_token(body["access_token"])
            assert claims["sub"] == user["id"]

        # 2. Verify Set-Cookie distribution
        rotation_count = 0
        grace_count = 0

        for resp in responses:
            set_cookies = resp.headers.get_list("set-cookie")
            has_rt_set_cookie = any(h.startswith("refresh_token=") for h in set_cookies)
            if has_rt_set_cookie:
                rotation_count += 1
            else:
                grace_count += 1

        assert rotation_count == 1, (
            f"Expected exactly 1 standard rotation with Set-Cookie, got {rotation_count}"
        )
        assert grace_count == 4, (
            f"Expected exactly 4 grace responses omitting Set-Cookie, got {grace_count}"
        )

        # 3. Database State Verification
        stmt = (
            select(RefreshToken)
            .where(RefreshToken.user_id == user["id"])
            .order_by(RefreshToken.created_at.asc())
        )
        tokens = (await db_session.execute(stmt)).scalars().all()

        assert len(tokens) == 2, (
            f"Expected exactly 2 tokens in family (1 parent, 1 child), found {len(tokens)}"
        )

        parent_token = next((t for t in tokens if t.token_hash == original_rt_hash), None)
        assert parent_token is not None, "Original parent token not found in database"
        assert parent_token.revoked_at is not None, "Parent token must be marked revoked"
        assert parent_token.replaced_by_id is not None, "Parent token must link to child"

        child_token = next((t for t in tokens if t.id == parent_token.replaced_by_id), None)
        assert child_token is not None, "Child token linked by parent not found"
        assert child_token.family_id == parent_token.family_id, "Family ID must be preserved"
        assert child_token.revoked_at is None, "Child token must remain active"
        assert child_token.replaced_by_id is None, "Child token must not be replaced"

        for c in clients:
            await c.aclose()

    finally:
        await cleanup_user_records(user["id"], db_session)


# ==============================================================================
# 6. Replay of an Old Token After 30 Seconds
# 7. Family-Wide Revocation After Malicious Reuse Detection
# 8. Verification That Legitimate Active Token Also Fails
# ==============================================================================

@pytest.mark.anyio
async def test_tc_conc_03_replay_after_30s_triggers_family_revocation_and_locks_out(
    db_session: AsyncSession,
):
    """
    Verify reuse / theft detection:
    1. Token is rotated legitimately (Parent T1 -> Child T2).
    2. Deterministic clock: T1's revoked_at is adjusted to 31 seconds in the past (> 30s grace window).
    3. An attacker / replayer submits T1 after the grace window.
    4. Server detects replay, revokes the ENTIRE token family (including T2), and returns 401.
    5. The legitimate client attempting to use Child T2 also gets rejected with 401.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        user = await create_isolated_user(client)

    try:
        _, t1_refresh, t1_csrf = await login_user(transport, user)
        t1_hash = hash_token(t1_refresh)

        # Perform legitimate rotation: T1 -> T2
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            cookies={"refresh_token": t1_refresh, "csrf_token": t1_csrf},
        ) as legitimate_client:
            rot_res = await legitimate_client.post(
                "/api/v1/auth/refresh", headers={"X-CSRF-Token": t1_csrf}
            )
            assert rot_res.status_code == 200
            t2_refresh = extract_cookie_from_response(rot_res, "refresh_token")
            t2_csrf = extract_cookie_from_response(rot_res, "csrf_token")
            assert t2_refresh and t2_csrf
            assert t2_refresh != t1_refresh

        # Deterministic Time Adjustment:
        # Move T1's revoked_at to 31 seconds in the past (> 30s grace window)
        now = datetime.now(timezone.utc)
        past_revocation_time = now - timedelta(seconds=31)

        await db_session.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == t1_hash)
            .values(revoked_at=past_revocation_time)
        )
        await db_session.commit()

        # Step 3 & 4: Replay attack with T1 after 31s
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            cookies={"refresh_token": t1_refresh, "csrf_token": t1_csrf},
        ) as attacker_client:
            replay_res = await attacker_client.post(
                "/api/v1/auth/refresh", headers={"X-CSRF-Token": t1_csrf}
            )
            assert replay_res.status_code == 401
            body = replay_res.json()
            assert "reuse detection" in body["detail"].lower()

        # Step 4 verification: Confirm in DB that ALL tokens in the family are now revoked
        t1_record = (
            await db_session.execute(
                select(RefreshToken).where(RefreshToken.token_hash == t1_hash)
            )
        ).scalar_one()

        family_stmt = select(RefreshToken).where(
            RefreshToken.family_id == t1_record.family_id
        )
        family_tokens = (await db_session.execute(family_stmt)).scalars().all()
        assert len(family_tokens) >= 2

        for t in family_tokens:
            assert t.revoked_at is not None, (
                f"Token {t.id} was not revoked during family-wide invalidation!"
            )

        # Step 5: Verify legitimate user holding Child T2 is also blocked
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            cookies={"refresh_token": t2_refresh, "csrf_token": t2_csrf},
        ) as legitimate_client:
            victim_res = await legitimate_client.post(
                "/api/v1/auth/refresh", headers={"X-CSRF-Token": t2_csrf}
            )
            assert victim_res.status_code == 401, (
                "Legitimate token must fail after family-wide revocation!"
            )

    finally:
        await cleanup_user_records(user["id"], db_session)


# ==============================================================================
# 9. Expired Refresh Token Rejection
# ==============================================================================

@pytest.mark.anyio
async def test_tc_conc_04_expired_refresh_token_rejected(db_session: AsyncSession):
    """
    Verify that an expired refresh token is strictly rejected with HTTP 401
    and does not trigger rotation, grace window, or token creation.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        user = await create_isolated_user(client)

    try:
        _, rt, csrf = await login_user(transport, user)
        rt_hash = hash_token(rt)

        # Set expires_at in the past
        past_expiration = datetime.now(timezone.utc) - timedelta(minutes=5)
        await db_session.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == rt_hash)
            .values(expires_at=past_expiration)
        )
        await db_session.commit()

        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            cookies={"refresh_token": rt, "csrf_token": csrf},
        ) as client:
            res = await client.post(
                "/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf}
            )
            assert res.status_code == 401
            assert "expired" in res.json()["detail"].lower()

        # Verify DB: no child token created
        tokens_stmt = select(RefreshToken).where(RefreshToken.user_id == user["id"])
        tokens = (await db_session.execute(tokens_stmt)).scalars().all()
        assert len(tokens) == 1
        assert tokens[0].replaced_by_id is None

    finally:
        await cleanup_user_records(user["id"], db_session)


# ==============================================================================
# 10. CSRF Validation During Concurrent Refresh Requests
# ==============================================================================

@pytest.mark.anyio
async def test_tc_conc_05_csrf_validation_during_concurrent_refreshes(
    db_session: AsyncSession,
):
    """
    Verify CSRF validation under concurrency:
    Three simultaneous requests sent with the same valid refresh token:
      - Request A: sends correct X-CSRF-Token header -> succeeds (200)
      - Request B: sends wrong X-CSRF-Token header -> rejected (403)
      - Request C: sends missing X-CSRF-Token header -> rejected (403)
    Guarantees CSRF header integrity is strictly enforced even when competing for row lock.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        user = await create_isolated_user(client)

    try:
        _, rt, csrf = await login_user(transport, user)

        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            cookies={"refresh_token": rt, "csrf_token": csrf},
        ) as client_valid, AsyncClient(
            transport=transport,
            base_url="http://test",
            cookies={"refresh_token": rt, "csrf_token": csrf},
        ) as client_wrong_csrf, AsyncClient(
            transport=transport,
            base_url="http://test",
            cookies={"refresh_token": rt, "csrf_token": csrf},
        ) as client_missing_csrf:

            res_valid, res_wrong, res_missing = await asyncio.gather(
                client_valid.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf}),
                client_wrong_csrf.post(
                    "/api/v1/auth/refresh", headers={"X-CSRF-Token": "bad_csrf_token_value"}
                ),
                client_missing_csrf.post("/api/v1/auth/refresh"),
            )

            assert res_valid.status_code == 200, f"Valid request failed: {res_valid.text}"
            assert res_wrong.status_code == 403
            assert "csrf" in res_wrong.json()["detail"].lower()
            assert res_missing.status_code == 403
            assert "missing" in res_missing.json()["detail"].lower()

    finally:
        await cleanup_user_records(user["id"], db_session)


# ==============================================================================
# 11. Deterministic Grace Window Boundary Tests (<= 30s vs > 30s)
# ==============================================================================

@pytest.mark.anyio
@pytest.mark.parametrize(
    "elapsed_seconds,expected_status,should_succeed",
    [
        (15.0, 200, True),    # Well within 30s grace window
        (29.0, 200, True),    # Just under 30s boundary
        (30.0, 200, True),    # Exact 30.0s boundary
        (30.5, 401, False),   # 0.5s over 30s boundary -> theft detection
        (45.0, 401, False),   # Well past grace window -> theft detection
    ],
)
async def test_tc_conc_06_deterministic_grace_window_boundary(
    db_session: AsyncSession,
    elapsed_seconds: float,
    expected_status: int,
    should_succeed: bool,
):
    """
    Deterministic boundary verification around the 30-second window.
    Tests exact timestamps at:
      - 15.0s (pass)
      - 29.0s (pass)
      - 30.0s (exact boundary pass)
      - 30.5s (fail / theft detection)
      - 45.0s (fail / theft detection)
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        user = await create_isolated_user(client)

    try:
        _, parent_rt, csrf = await login_user(transport, user)
        parent_hash = hash_token(parent_rt)

        # Rotate once so parent is replaced by child
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            cookies={"refresh_token": parent_rt, "csrf_token": csrf},
        ) as rot_client:
            res_rot = await rot_client.post(
                "/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf}
            )
            assert res_rot.status_code == 200
            child_csrf = extract_cookie_from_response(res_rot, "csrf_token")

        # Deterministic Clock:
        # Use a fixed reference point so elapsed time is exactly elapsed_seconds without wall-clock drift
        fixed_now = datetime(2026, 11, 11, 12, 0, 0, tzinfo=timezone.utc)
        target_revoked_at = fixed_now - timedelta(seconds=elapsed_seconds)

        await db_session.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == parent_hash)
            .values(revoked_at=target_revoked_at)
        )
        await db_session.commit()

        class DeterministicDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return fixed_now

        # Now test refresh with parent token under deterministic clock
        with patch("app.services.auth_service.datetime", DeterministicDateTime):
            async with AsyncClient(
                transport=transport,
                base_url="http://test",
                cookies={"refresh_token": parent_rt, "csrf_token": csrf},
            ) as test_client:
                test_res = await test_client.post(
                    "/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf}
                )
                assert test_res.status_code == expected_status

                if should_succeed:
                    body = test_res.json()
                    assert "access_token" in body
                    # Grace hit: Set-Cookie must be omitted
                    set_cookies = test_res.headers.get_list("set-cookie")
                    assert not any("refresh_token=" in h for h in set_cookies)
                else:
                    body = test_res.json()
                    assert "reuse detection" in body["detail"].lower()

    finally:
        await cleanup_user_records(user["id"], db_session)


# ==============================================================================
# 12. Stale Worker Cannot Incorrectly Rotate a Revoked Token Outside Grace
# ==============================================================================

@pytest.mark.anyio
async def test_tc_conc_07_stale_worker_cannot_rotate_revoked_token(db_session: AsyncSession):
    """
    Verify that a delayed / stale worker arriving with a stale revoked token
    outside the grace window cannot cause an accidental re-rotation.
    PostgreSQL row lock ensures atomic inspection and immediate family revocation.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        user = await create_isolated_user(client)

    try:
        _, stale_rt, stale_csrf = await login_user(transport, user)
        stale_hash = hash_token(stale_rt)

        # Rotate legitimately
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            cookies={"refresh_token": stale_rt, "csrf_token": stale_csrf},
        ) as rot_client:
            await rot_client.post(
                "/api/v1/auth/refresh", headers={"X-CSRF-Token": stale_csrf}
            )

        # Simulate 120-second stale worker delay
        past_time = datetime.now(timezone.utc) - timedelta(seconds=120)
        await db_session.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == stale_hash)
            .values(revoked_at=past_time)
        )
        await db_session.commit()

        # Stale worker arrives
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            cookies={"refresh_token": stale_rt, "csrf_token": stale_csrf},
        ) as stale_client:
            stale_res = await stale_client.post(
                "/api/v1/auth/refresh", headers={"X-CSRF-Token": stale_csrf}
            )
            assert stale_res.status_code == 401
            assert "reuse detection" in stale_res.json()["detail"].lower()

        # Database check: no third token was created by the stale worker
        tokens = (
            await db_session.execute(
                select(RefreshToken).where(RefreshToken.user_id == user["id"])
            )
        ).scalars().all()
        assert len(tokens) == 2, "Stale worker erroneously created a new token!"

    finally:
        await cleanup_user_records(user["id"], db_session)
