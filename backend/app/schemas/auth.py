import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from app.models.enums import UserRole

MIN_PASSWORD_CHARS: int = 8
MAX_PASSWORD_CHARS: int = 72
MAX_PASSWORD_BYTES: int = 72


def validate_password_policy(password: str) -> str:
    """
    Validates password character length and UTF-8 byte boundary.
    Rejects under-length, over-length, and multibyte byte overflow.
    Never silently truncates.
    """
    char_len = len(password)
    if char_len < MIN_PASSWORD_CHARS:
        raise ValueError(
            f"Password must be at least {MIN_PASSWORD_CHARS} characters long."
        )
    if char_len > MAX_PASSWORD_CHARS:
        raise ValueError(
            f"Password cannot exceed {MAX_PASSWORD_CHARS} characters."
        )

    byte_len = len(password.encode("utf-8"))
    if byte_len > MAX_PASSWORD_BYTES:
        raise ValueError(
            f"Password cannot exceed {MAX_PASSWORD_BYTES} UTF-8 bytes (current byte length: {byte_len}). "
            "Note that non-ASCII and multibyte characters (e.g. accented letters, symbols, emojis) "
            "consume 2 to 4 bytes each."
        )

    return password


class UserRegister(BaseModel):
    """Registration schema with strict password validation and single-role RBAC."""
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(
        min_length=MIN_PASSWORD_CHARS,
        max_length=MAX_PASSWORD_CHARS,
        description="Plaintext password: 8-72 characters, max 72 UTF-8 bytes",
    )
    role: UserRole = UserRole.CUSTOMER

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return validate_password_policy(v)


class UserLogin(BaseModel):
    """Login schema with identical password validation."""
    email: EmailStr
    password: str = Field(
        min_length=MIN_PASSWORD_CHARS,
        max_length=MAX_PASSWORD_CHARS,
        description="Plaintext password matching registration constraints",
    )

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return validate_password_policy(v)


class TokenResponse(BaseModel):
    """Authentication response returning access token."""
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    """Public user profile response (PII minimized)."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime

