"""
Authentication & Authorization API Integration Test Suite
Phase 2 (Milestone 1, Part 2): Comprehensive Integration Tests for Auth Endpoints

Test Categories Covered:
  A. Registration (Customer, Owner, Admin rejected, Duplicate rejected, Invalid password, Bcrypt hash)
  B. Login (Valid credentials, Incorrect password, Nonexistent email, Error parity, Cookie attributes)
  C. Authenticated Endpoints (/me with valid, missing, invalid, and expired JWT)
  D. Refresh and Logout (Rotation, Missing cookie, CSRF header checks, Family revocation, Cookie deletion)
  E. Database Integrity (User persistence verification, Hash-only token storage)
"""
import uuid
from datetime import datetime, timedelta, timezone
from typing import AsyncGenerator, Dict

import pytest
from httpx import ASGITransport, AsyncClient
from jose import jwt
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decode_access_token, hash_token, verify_password
from app.db.session import async_session_factory
from app.main import app
from app.models.enums import UserRole
from app.models.refresh_token import RefreshToken
from app.models.user import User


# ==============================================================================
# Pytest Fixtures & Data Isolation
# ==============================================================================

@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    """Provides an isolated AsyncClient with its own cookie jar for each test."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provides a direct async SQLAlchemy session against the test database."""
    async with async_session_factory() as session:
        yield session


@pytest.fixture(autouse=True)
async def cleanup_db_engine():
    """Ensure engine pool connections are cleanly disposed within the test's event loop."""
    yield
    from app.db.session import engine
    await engine.dispose()


@pytest.fixture
async def registered_user(client: AsyncClient, db_session: AsyncSession) -> AsyncGenerator[Dict, None]:
    """
    Creates an isolated customer user through the API for tests requiring an existing account.
    Cleans up ONLY this test user's tokens and user row upon test completion.
    """
    unique_suffix = uuid.uuid4().hex[:10]
    email = f"user_{unique_suffix}@reserva-test.com"
    password = "ValidPassword123!"
    full_name = f"Test User {unique_suffix}"

    res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": full_name,
            "role": "customer",
        },
    )
    assert res.status_code == 201, f"Failed to register test fixture user: {res.text}"
    user_data = res.json()
    user_id = user_data["id"]

    yield {
        "id": user_id,
        "email": email,
        "password": password,
        "full_name": full_name,
        "role": "customer",
    }

    # Strict Data Isolation: clean up only this specific test user's data
    try:
        await db_session.execute(
            text("DELETE FROM refresh_tokens WHERE user_id = :uid"),
            {"uid": user_id},
        )
        await db_session.execute(
            text("DELETE FROM users WHERE id = :uid"),
            {"uid": user_id},
        )
        await db_session.commit()
    except Exception:
        await db_session.rollback()


# ==============================================================================
# CATEGORY A: Registration Tests
# ==============================================================================

@pytest.mark.anyio
async def test_registration_customer_success(client: AsyncClient, db_session: AsyncSession):
    """Verify standard customer registration succeeds with HTTP 201 and valid schema."""
    suffix = uuid.uuid4().hex[:10]
    email = f"cust_{suffix}@reserva-test.com"
    password = "CustomerPass123!"

    res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": "Test Customer",
            "role": "customer",
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["email"] == email
    assert body["full_name"] == "Test Customer"
    assert body["role"] == "customer"
    assert body["is_active"] is True
    assert "id" in body
    assert "created_at" in body
    assert "password" not in body
    assert "hashed_password" not in body

    # Cleanup
    await db_session.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": body["id"]})
    await db_session.commit()


@pytest.mark.anyio
async def test_registration_owner_success(client: AsyncClient, db_session: AsyncSession):
    """Verify facility owner registration succeeds with HTTP 201 and role='owner'."""
    suffix = uuid.uuid4().hex[:10]
    email = f"owner_{suffix}@reserva-test.com"
    password = "OwnerPass123!"

    res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": "Test Facility Owner",
            "role": "owner",
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["email"] == email
    assert body["role"] == "owner"

    # Cleanup
    await db_session.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": body["id"]})
    await db_session.commit()


@pytest.mark.anyio
async def test_registration_admin_self_registration_rejected(client: AsyncClient):
    """Verify attempting to self-register as 'admin' is rejected with HTTP 403 Forbidden."""
    suffix = uuid.uuid4().hex[:10]
    res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"hacker_{suffix}@reserva-test.com",
            "password": "AdminAttempt123!",
            "full_name": "Fake Admin",
            "role": "admin",
        },
    )
    assert res.status_code == 403
    body = res.json()
    assert "detail" in body
    assert "administrator accounts cannot be self-registered" in body["detail"].lower()


@pytest.mark.anyio
async def test_registration_duplicate_email_rejected(client: AsyncClient, registered_user: Dict):
    """Verify registering with an existing email returns HTTP 409 Conflict."""
    res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": registered_user["email"],
            "password": "AnotherPassword456!",
            "full_name": "Duplicate User",
            "role": "customer",
        },
    )
    assert res.status_code == 409
    body = res.json()
    assert body["detail"] == "Email already registered."


@pytest.mark.anyio
@pytest.mark.parametrize(
    "invalid_password,reason",
    [
        ("Short1!", "Under 8 characters (7 chars)"),
        ("1234567", "Under 8 characters (7 chars digits)"),
        ("A" * 73, "Over 72 ASCII characters (73 chars)"),
        ("€" * 25, "Over 72 UTF-8 bytes (25 * 3 = 75 bytes)"),
        ("   ", "Whitespace only"),
        ("", "Empty password"),
    ],
)
async def test_registration_invalid_password_rejected(
    client: AsyncClient, invalid_password: str, reason: str
):
    """Verify invalid passwords fail schema validation with HTTP 422 Unprocessable Entity."""
    suffix = uuid.uuid4().hex[:8]
    res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"invalid_pw_{suffix}@reserva-test.com",
            "password": invalid_password,
            "full_name": "Invalid PW Test",
            "role": "customer",
        },
    )
    assert res.status_code == 422, f"Failed to reject invalid password ({reason})"


@pytest.mark.anyio
async def test_registration_password_hash_stored_instead_of_plaintext(
    client: AsyncClient, db_session: AsyncSession
):
    """Verify the database stores a bcrypt work-factor-12 hash, never the plaintext password."""
    suffix = uuid.uuid4().hex[:10]
    email = f"hashcheck_{suffix}@reserva-test.com"
    plain_password = "PlaintextAuditPass123!"

    res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": plain_password,
            "full_name": "Hash Check",
            "role": "customer",
        },
    )
    assert res.status_code == 201
    user_id = res.json()["id"]

    stmt = select(User).where(User.id == user_id)
    db_user = (await db_session.execute(stmt)).scalar_one_or_none()
    assert db_user is not None
    assert db_user.hashed_password != plain_password
    assert db_user.hashed_password.startswith("$2b$12$")
    assert verify_password(plain_password, db_user.hashed_password) is True

    # Cleanup
    await db_session.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_id})
    await db_session.commit()


# ==============================================================================
# CATEGORY B: Login Tests
# ==============================================================================

@pytest.mark.anyio
async def test_login_correct_credentials(client: AsyncClient, registered_user: Dict):
    """Verify login with correct credentials returns HTTP 200 and a decodable access token."""
    res = await client.post(
        "/api/v1/auth/login",
        json={
            "email": registered_user["email"],
            "password": registered_user["password"],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert "access_token" in body
    assert body.get("token_type") == "bearer"

    # Decode and verify JWT claims
    claims = decode_access_token(body["access_token"])
    assert claims["sub"] == registered_user["id"]
    assert claims["email"] == registered_user["email"]
    assert claims["role"] == registered_user["role"]


@pytest.mark.anyio
async def test_login_incorrect_password(client: AsyncClient, registered_user: Dict):
    """Verify login with wrong password returns HTTP 401 Unauthorized with generic message."""
    res = await client.post(
        "/api/v1/auth/login",
        json={
            "email": registered_user["email"],
            "password": "WrongPassword999!",
        },
    )
    assert res.status_code == 401
    assert res.json() == {"detail": "Invalid credentials."}


@pytest.mark.anyio
async def test_login_nonexistent_email(client: AsyncClient):
    """Verify login with nonexistent email returns HTTP 401 Unauthorized with generic message."""
    res = await client.post(
        "/api/v1/auth/login",
        json={
            "email": f"ghost_{uuid.uuid4().hex[:10]}@reserva-test.com",
            "password": "AnyValidPass123!",
        },
    )
    assert res.status_code == 401
    assert res.json() == {"detail": "Invalid credentials."}


@pytest.mark.anyio
async def test_login_identical_error_responses_for_invalid_credentials(
    client: AsyncClient, registered_user: Dict
):
    """
    Verify wrong password and nonexistent email return identical HTTP status and JSON response.
    This guarantees protection against user enumeration attacks.
    """
    res_wrong_pw = await client.post(
        "/api/v1/auth/login",
        json={
            "email": registered_user["email"],
            "password": "IncorrectPass1!",
        },
    )
    res_no_user = await client.post(
        "/api/v1/auth/login",
        json={
            "email": f"unregistered_{uuid.uuid4().hex[:8]}@reserva-test.com",
            "password": "IncorrectPass1!",
        },
    )

    assert res_wrong_pw.status_code == res_no_user.status_code == 401
    assert res_wrong_pw.json() == res_no_user.json() == {"detail": "Invalid credentials."}


@pytest.mark.anyio
async def test_login_cookie_attributes(client: AsyncClient, registered_user: Dict):
    """
    Verify refresh_token and csrf_token cookie security attributes on successful login:
    - refresh_token: HttpOnly=True, Path=/api/v1/auth, SameSite=lax
    - csrf_token: HttpOnly=False (JS-readable for double-submit), Path=/, SameSite=lax
    """
    res = await client.post(
        "/api/v1/auth/login",
        json={
            "email": registered_user["email"],
            "password": registered_user["password"],
        },
    )
    assert res.status_code == 200

    set_cookies = res.headers.get_list("set-cookie")
    assert len(set_cookies) >= 2, f"Expected at least 2 Set-Cookie headers, got: {set_cookies}"

    rt_header = next((h for h in set_cookies if h.startswith("refresh_token=")), None)
    csrf_header = next((h for h in set_cookies if h.startswith("csrf_token=")), None)

    assert rt_header is not None, "Missing refresh_token Set-Cookie header"
    assert csrf_header is not None, "Missing csrf_token Set-Cookie header"

    # refresh_token must be HttpOnly and scoped to /api/v1/auth
    assert "httponly" in rt_header.lower(), "refresh_token must be HttpOnly"
    assert "path=/api/v1/auth" in rt_header.lower(), "refresh_token path must be /api/v1/auth"
    assert "samesite=lax" in rt_header.lower(), "refresh_token sameSite must be lax"
    assert "max-age=" in rt_header.lower(), "refresh_token must have Max-Age"

    # csrf_token must NOT be HttpOnly and must be scoped to /
    assert "httponly" not in csrf_header.lower(), "csrf_token must NOT be HttpOnly"
    assert "path=/" in csrf_header.lower(), "csrf_token path must be /"
    assert "samesite=lax" in csrf_header.lower(), "csrf_token sameSite must be lax"
    assert "max-age=" in csrf_header.lower(), "csrf_token must have Max-Age"


# ==============================================================================
# CATEGORY C: Authenticated Endpoints (/me)
# ==============================================================================

@pytest.mark.anyio
async def test_get_me_valid_jwt(client: AsyncClient, registered_user: Dict):
    """Verify GET /api/v1/auth/me returns the authenticated user's profile with valid Bearer token."""
    login_res = await client.post(
        "/api/v1/auth/login",
        json={
            "email": registered_user["email"],
            "password": registered_user["password"],
        },
    )
    token = login_res.json()["access_token"]

    res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["id"] == registered_user["id"]
    assert body["email"] == registered_user["email"]
    assert body["full_name"] == registered_user["full_name"]
    assert body["role"] == registered_user["role"]


@pytest.mark.anyio
async def test_get_me_missing_jwt_rejected(client: AsyncClient):
    """Verify GET /api/v1/auth/me without Authorization header returns HTTP 401."""
    res = await client.get("/api/v1/auth/me")
    assert res.status_code == 401
    assert "credentials were not provided" in res.json()["detail"].lower()


@pytest.mark.anyio
async def test_get_me_invalid_jwt_rejected(client: AsyncClient):
    """Verify GET /api/v1/auth/me with a malformed JWT returns HTTP 401."""
    res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not.a.valid.jwt.token"},
    )
    assert res.status_code == 401
    assert "could not validate credentials" in res.json()["detail"].lower()


@pytest.mark.anyio
async def test_get_me_expired_jwt_rejected(client: AsyncClient, registered_user: Dict):
    """Verify GET /api/v1/auth/me with an expired JWT returns HTTP 401."""
    now = datetime.now(timezone.utc)
    expired_payload = {
        "sub": registered_user["id"],
        "email": registered_user["email"],
        "role": registered_user["role"],
        "iat": int((now - timedelta(hours=2)).timestamp()),
        "exp": int((now - timedelta(hours=1)).timestamp()),
    }
    expired_token = jwt.encode(
        expired_payload,
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )

    res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert res.status_code == 401
    assert "could not validate credentials or token expired" in res.json()["detail"].lower()


# ==============================================================================
# CATEGORY D: Refresh and Logout Tests
# ==============================================================================

@pytest.mark.anyio
async def test_refresh_rotation_success(
    client: AsyncClient, registered_user: Dict, db_session: AsyncSession
):
    """
    Verify refresh rotation:
    1. Returns new access token and new rotated cookies.
    2. Marks original token as revoked_at in DB and sets replaced_by_id pointing to new token.
    """
    login_res = await client.post(
        "/api/v1/auth/login",
        json={
            "email": registered_user["email"],
            "password": registered_user["password"],
        },
    )
    old_access = login_res.json()["access_token"]
    old_refresh = client.cookies.get("refresh_token")
    old_csrf = client.cookies.get("csrf_token")
    assert old_refresh and old_csrf

    old_refresh_hash = hash_token(old_refresh)

    # Perform refresh rotation
    refresh_res = await client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": old_csrf},
    )
    assert refresh_res.status_code == 200
    new_access = refresh_res.json()["access_token"]
    new_claims = decode_access_token(new_access)
    assert new_claims["sub"] == registered_user["id"]

    new_refresh = client.cookies.get("refresh_token")
    new_csrf = client.cookies.get("csrf_token")
    assert new_refresh and new_csrf
    assert new_refresh != old_refresh

    # Query DB to verify rotation state
    stmt_old = select(RefreshToken).where(RefreshToken.token_hash == old_refresh_hash)
    db_old_token = (await db_session.execute(stmt_old)).scalar_one_or_none()
    assert db_old_token is not None
    assert db_old_token.revoked_at is not None
    assert db_old_token.replaced_by_id is not None

    stmt_new = select(RefreshToken).where(RefreshToken.id == db_old_token.replaced_by_id)
    db_new_token = (await db_session.execute(stmt_new)).scalar_one_or_none()
    assert db_new_token is not None
    assert db_new_token.family_id == db_old_token.family_id
    assert db_new_token.revoked_at is None
    assert db_new_token.token_hash == hash_token(new_refresh)


@pytest.mark.anyio
async def test_refresh_missing_cookie_rejected(client: AsyncClient):
    """Verify refresh request without refresh_token cookie returns HTTP 401."""
    res = await client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": "some_dummy_csrf_token"},
    )
    assert res.status_code == 401
    assert "missing refresh token cookie" in res.json()["detail"].lower()


@pytest.mark.anyio
async def test_refresh_missing_csrf_header_rejected(
    client: AsyncClient, registered_user: Dict
):
    """Verify refresh request with cookie but without X-CSRF-Token header returns HTTP 403."""
    await client.post(
        "/api/v1/auth/login",
        json={
            "email": registered_user["email"],
            "password": registered_user["password"],
        },
    )
    # Call refresh without X-CSRF-Token header
    res = await client.post("/api/v1/auth/refresh")
    assert res.status_code == 403
    assert "missing x-csrf-token header" in res.json()["detail"].lower()


@pytest.mark.anyio
async def test_refresh_incorrect_csrf_header_rejected(
    client: AsyncClient, registered_user: Dict
):
    """Verify refresh request with mismatched X-CSRF-Token header returns HTTP 403."""
    await client.post(
        "/api/v1/auth/login",
        json={
            "email": registered_user["email"],
            "password": registered_user["password"],
        },
    )
    res = await client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": "wrong_and_mismatched_csrf_value"},
    )
    assert res.status_code == 403
    assert "csrf token mismatch" in res.json()["detail"].lower()


@pytest.mark.anyio
async def test_logout_revokes_token_family_and_clears_cookies(
    client: AsyncClient, registered_user: Dict, db_session: AsyncSession
):
    """
    Verify logout:
    1. Revokes the refresh token family in the database.
    2. Sends Set-Cookie deletion directives (Max-Age=0) for both cookies.
    3. Subsequent refresh attempts using the logged-out token fail with HTTP 401.
    """
    await client.post(
        "/api/v1/auth/login",
        json={
            "email": registered_user["email"],
            "password": registered_user["password"],
        },
    )
    rt = client.cookies.get("refresh_token")
    csrf = client.cookies.get("csrf_token")
    assert rt and csrf

    logout_res = await client.post("/api/v1/auth/logout")
    assert logout_res.status_code == 200
    assert logout_res.json() == {"message": "Successfully logged out."}

    # Verify cookie deletion headers
    set_cookies = logout_res.headers.get_list("set-cookie")
    rt_del = next((h for h in set_cookies if "refresh_token=" in h), None)
    csrf_del = next((h for h in set_cookies if "csrf_token=" in h), None)
    assert rt_del is not None and "max-age=0" in rt_del.lower()
    assert csrf_del is not None and "max-age=0" in csrf_del.lower()

    # Verify in DB that the token family is revoked
    rt_hash = hash_token(rt)
    stmt = select(RefreshToken).where(RefreshToken.token_hash == rt_hash)
    db_token = (await db_session.execute(stmt)).scalar_one_or_none()
    assert db_token is not None
    assert db_token.revoked_at is not None

    # Subsequent refresh attempt with the revoked token must fail with 401
    # Create a fresh client simulating reuse of the old saved token
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"refresh_token": rt},
    ) as reuse_client:
        reuse_res = await reuse_client.post(
            "/api/v1/auth/refresh",
            headers={"X-CSRF-Token": csrf},
        )
        assert reuse_res.status_code == 401


# ==============================================================================
# CATEGORY E: Database Integrity Tests
# ==============================================================================

@pytest.mark.anyio
async def test_database_user_persistence_integrity(
    client: AsyncClient, registered_user: Dict, db_session: AsyncSession
):
    """Verify registered user persistence attributes match v2.11 schema specifications."""
    stmt = select(User).where(User.id == registered_user["id"])
    db_user = (await db_session.execute(stmt)).scalar_one_or_none()

    assert db_user is not None
    assert db_user.email == registered_user["email"]
    assert db_user.full_name == registered_user["full_name"]
    assert db_user.role == UserRole.CUSTOMER
    assert db_user.is_active is True
    assert db_user.created_at is not None
    assert db_user.updated_at is not None
    assert db_user.created_at.tzinfo is not None
    assert db_user.updated_at.tzinfo is not None


@pytest.mark.anyio
async def test_database_refresh_tokens_contain_hashes_not_plaintext(
    client: AsyncClient, registered_user: Dict, db_session: AsyncSession
):
    """
    Verify security requirement:
    - Plaintext refresh and CSRF tokens are never stored in the database.
    - Database contains SHA-256 hex hashes only.
    """
    await client.post(
        "/api/v1/auth/login",
        json={
            "email": registered_user["email"],
            "password": registered_user["password"],
        },
    )
    plain_rt = client.cookies.get("refresh_token")
    plain_csrf = client.cookies.get("csrf_token")
    assert plain_rt and plain_csrf

    stmt = select(RefreshToken).where(RefreshToken.user_id == registered_user["id"])
    records = (await db_session.execute(stmt)).scalars().all()
    assert len(records) > 0

    expected_rt_hash = hash_token(plain_rt)
    expected_csrf_hash = hash_token(plain_csrf)

    matching_record = next((r for r in records if r.token_hash == expected_rt_hash), None)
    assert matching_record is not None, "No record matched expected SHA-256 token hash"

    # Strict anti-plaintext assertions
    assert matching_record.token_hash != plain_rt
    assert matching_record.csrf_token_hash != plain_csrf
    assert matching_record.csrf_token_hash == expected_csrf_hash

    # Hashes must be 64-character lowercase hex strings (SHA-256)
    assert len(matching_record.token_hash) == 64
    assert len(matching_record.csrf_token_hash) == 64
    assert all(c in "0123456789abcdef" for c in matching_record.token_hash)
    assert all(c in "0123456789abcdef" for c in matching_record.csrf_token_hash)
