"""
RESERVA Security & Cryptographic Subsystem
Implements direct bcrypt hashing (work factor 12), JWT access tokens (15m),
SHA-256 token hashing, and CSRF token generation.
"""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import bcrypt
from jose import JWTError, jwt

from app.core.config import settings

BCRYPT_WORK_FACTOR: int = 12


def hash_password(password: str) -> str:
    """
    Hashes a UTF-8 password string using bcrypt with work factor 12.
    Pre-condition: password has passed schema validation (<= 72 chars and <= 72 UTF-8 bytes).
    Returns standard modular crypt format string (e.g. $2b$12$...).
    """
    password_bytes: bytes = password.encode("utf-8")
    salt: bytes = bcrypt.gensalt(rounds=BCRYPT_WORK_FACTOR)
    hashed_bytes: bytes = bcrypt.hashpw(password_bytes, salt)
    return hashed_bytes.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verifies a candidate password against a stored bcrypt hash string.
    Pre-condition: plain_password has passed schema validation (<= 72 chars and <= 72 UTF-8 bytes).
    """
    plain_bytes: bytes = plain_password.encode("utf-8")
    hashed_bytes: bytes = hashed_password.encode("utf-8")
    try:
        return bcrypt.checkpw(plain_bytes, hashed_bytes)
    except ValueError:
        # Defense-in-depth: handles any unexpected byte length or format anomaly safely
        return False


def create_access_token(
    user_id: uuid.UUID,
    email: str,
    role: str,
    expires_delta: timedelta | None = None,
) -> str:
    """
    Creates a short-lived HS256 JWT access token (15 minutes).
    Claims: sub (user_id as string), email, role, exp, iat.
    """
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    to_encode: Dict[str, Any] = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "exp": expire,
        "iat": now,
    }
    encoded_jwt = jwt.encode(
        to_encode, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM
    )
    return encoded_jwt


def decode_access_token(token: str) -> Dict[str, Any]:
    """
    Decodes and validates a JWT access token.
    Raises JWTError if expired, signature invalid, or malformed.
    """
    payload = jwt.decode(
        token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM]
    )
    return payload


def generate_refresh_token() -> str:
    """
    Generates a cryptographically secure random refresh token.
    32 random bytes -> 64 hex characters.
    """
    return secrets.token_hex(32)


def generate_csrf_token() -> str:
    """
    Generates a cryptographically secure random CSRF token.
    16 random bytes -> 32 hex characters.
    """
    return secrets.token_hex(16)


def hash_token(token: str) -> str:
    """
    Generates SHA-256 hash of a plain token string for database storage.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()

