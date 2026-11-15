"""
Unit Tests for Security & Cryptographic Subsystem
Covers:
- Password validation policy (boundaries, multi-byte UTF-8, anti-truncation)
- Direct bcrypt hashing with work factor 12 ($2b$12$)
- Schema validation parity across UserRegister and UserLogin
- Ephemeral secret invalidation procedure
- JWT access token creation, claims, and verification
- Refresh token and CSRF token hashing
"""
import secrets
import pytest
from pydantic import ValidationError

from app.core.security import (
    BCRYPT_WORK_FACTOR,
    create_access_token,
    decode_access_token,
    generate_csrf_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.enums import UserRole
from app.schemas.auth import UserLogin, UserRegister, validate_password_policy
import uuid


# ==============================================================================
# Password Validation Unit Tests (TC-SEC-01 through TC-SEC-12)
# ==============================================================================

def test_tc_sec_01_password_under_min_length():
    """TC-SEC-01: 'Pass12!' (7 chars, 7 bytes) -> REJECT (422 / ValueError)."""
    with pytest.raises(ValueError, match="at least 8 characters"):
        validate_password_policy("Pass12!")


def test_tc_sec_02_password_exact_min_length():
    """TC-SEC-02: 'Pass1234' (8 chars, 8 bytes) -> PASS."""
    assert validate_password_policy("Pass1234") == "Pass1234"


def test_tc_sec_03_password_exact_max_ascii():
    """TC-SEC-03: 'A' * 72 (72 chars, 72 bytes) -> PASS."""
    pwd = "A" * 72
    assert validate_password_policy(pwd) == pwd


def test_tc_sec_04_password_over_max_ascii():
    """TC-SEC-04: 'A' * 73 (73 chars, 73 bytes) -> REJECT (422 / ValueError)."""
    with pytest.raises(ValueError, match="cannot exceed 72 characters"):
        validate_password_policy("A" * 73)


def test_tc_sec_05_password_multibyte_2byte_pass():
    """TC-SEC-05: 'é' * 36 (36 chars, 72 bytes) -> PASS."""
    pwd = "é" * 36
    assert len(pwd) == 36
    assert len(pwd.encode("utf-8")) == 72
    assert validate_password_policy(pwd) == pwd


def test_tc_sec_06_password_multibyte_2byte_fail():
    """TC-SEC-06: 'é' * 37 (37 chars, 74 bytes) -> REJECT (byte overflow 74 > 72)."""
    pwd = "é" * 37
    assert len(pwd) == 37  # Under 72 chars, but over 72 bytes!
    assert len(pwd.encode("utf-8")) == 74
    with pytest.raises(ValueError, match="cannot exceed 72 UTF-8 bytes"):
        validate_password_policy(pwd)


def test_tc_sec_07_password_multibyte_3byte_pass():
    """TC-SEC-07: '€' * 24 (24 chars, 72 bytes) -> PASS."""
    pwd = "€" * 24
    assert len(pwd) == 24
    assert len(pwd.encode("utf-8")) == 72
    assert validate_password_policy(pwd) == pwd


def test_tc_sec_08_password_multibyte_3byte_fail():
    """TC-SEC-08: '€' * 25 (25 chars, 75 bytes) -> REJECT (byte overflow 75 > 72)."""
    pwd = "€" * 25
    assert len(pwd) == 25
    assert len(pwd.encode("utf-8")) == 75
    with pytest.raises(ValueError, match="cannot exceed 72 UTF-8 bytes"):
        validate_password_policy(pwd)


def test_tc_sec_09_password_multibyte_4byte_pass():
    """TC-SEC-09: '🔒' * 18 (18 chars, 72 bytes) -> PASS."""
    pwd = "🔒" * 18
    assert len(pwd) == 18
    assert len(pwd.encode("utf-8")) == 72
    assert validate_password_policy(pwd) == pwd


def test_tc_sec_10_password_multibyte_4byte_fail():
    """TC-SEC-10: '🔒' * 19 (19 chars, 76 bytes) -> REJECT (byte overflow 76 > 72)."""
    pwd = "🔒" * 19
    assert len(pwd) == 19
    assert len(pwd.encode("utf-8")) == 76
    with pytest.raises(ValueError, match="cannot exceed 72 UTF-8 bytes"):
        validate_password_policy(pwd)


def test_tc_sec_11_password_passphrase_allowed():
    """TC-SEC-11: Multi-word passphrases with spaces allowed; no arbitrary complexity rules."""
    pwd = "correct horse battery staple"
    assert validate_password_policy(pwd) == pwd


def test_tc_sec_12_password_never_truncated():
    """TC-SEC-12: Anti-truncation verification. Inputs > 72 bytes are rejected, never sliced."""
    pwd1 = ("A" * 72) + "1"
    pwd2 = ("A" * 72) + "2"
    with pytest.raises(ValueError):
        validate_password_policy(pwd1)
    with pytest.raises(ValueError):
        validate_password_policy(pwd2)


# ==============================================================================
# Schema Parity Tests (Registration & Login)
# ==============================================================================

def test_user_register_schema_validation():
    """Verify UserRegister schema enforces password validation policy."""
    # Valid
    reg = UserRegister(
        email="customer@example.com",
        full_name="Alice Tennis",
        password="ValidPassword123",
        role=UserRole.CUSTOMER,
    )
    assert reg.password == "ValidPassword123"

    # Invalid: over 72 bytes
    with pytest.raises(ValidationError):
        UserRegister(
            email="customer@example.com",
            full_name="Alice Tennis",
            password="🔒" * 20,
            role=UserRole.CUSTOMER,
        )


def test_user_login_schema_parity():
    """Verify UserLogin schema enforces identical password validation policy."""
    # Valid
    login = UserLogin(
        email="customer@example.com",
        password="ValidPassword123",
    )
    assert login.password == "ValidPassword123"

    # Invalid: under min length
    with pytest.raises(ValidationError):
        UserLogin(
            email="customer@example.com",
            password="short",
        )

    # Invalid: over 72 bytes
    with pytest.raises(ValidationError):
        UserLogin(
            email="customer@example.com",
            password="A" * 73,
        )


# ==============================================================================
# Cryptographic Operations (Bcrypt & JWT)
# ==============================================================================

def test_tc_sec_13_direct_bcrypt_work_factor_12():
    """TC-SEC-13: Direct bcrypt hashing produces $2b$12$ hash and verifies."""
    password = "MySecurePassword123"
    hashed = hash_password(password)

    # Verify modular crypt format specifies algorithm 2b and cost 12
    assert hashed.startswith("$2b$12$")
    assert verify_password(password, hashed) is True
    assert verify_password("WrongPassword123", hashed) is False


def test_ephemeral_secret_invalidation_procedure():
    """Verify Tier 2 GDPR user erasure bcrypt invalidation procedure."""
    ephemeral_secret = secrets.token_urlsafe(32)
    assert len(ephemeral_secret.encode("utf-8")) <= 72

    hashed = hash_password(ephemeral_secret)
    del ephemeral_secret

    assert hashed.startswith("$2b$12$")
    # Verify common candidate passwords fail against the invalidation hash
    for candidate in ["password", "secret", "deleted", "", "12345678"]:
        assert verify_password(candidate, hashed) is False


def test_jwt_access_token_creation_and_decoding():
    """Verify JWT access token contains sub, email, role, exp, and iat."""
    user_id = uuid.uuid4()
    email = "player@reserva.internal"
    role = "customer"

    token = create_access_token(user_id=user_id, email=email, role=role)
    assert isinstance(token, str)

    payload = decode_access_token(token)
    assert payload["sub"] == str(user_id)
    assert payload["email"] == email
    assert payload["role"] == role
    assert "exp" in payload
    assert "iat" in payload


def test_refresh_token_and_csrf_generation():
    """Verify refresh token (64 hex chars) and CSRF token (32 hex chars)."""
    rt = generate_refresh_token()
    assert len(rt) == 64
    rt_hash = hash_token(rt)
    assert len(rt_hash) == 64

    csrf = generate_csrf_token()
    assert len(csrf) == 32
    csrf_hash = hash_token(csrf)
    assert len(csrf_hash) == 64

