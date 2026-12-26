import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    create_access_token,
    generate_csrf_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.enums import UserRole
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.auth import UserLogin, UserRegister


async def register_user(user_in: UserRegister, db: AsyncSession) -> User:
    """
    Registers a new user with single-role RBAC.
    Enforces uniqueness of email and prevents self-registering as ADMIN.
    """
    # 1. Enforce RBAC boundary: cannot self-register as admin
    if user_in.role == UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator accounts cannot be self-registered.",
        )

    # 2. Check email uniqueness
    existing_stmt = select(User).where(User.email == user_in.email)
    existing_user = (await db.execute(existing_stmt)).scalar_one_or_none()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered.",
        )

    # 3. Hash password using direct bcrypt work factor 12
    hashed_pw = hash_password(user_in.password)

    # 4. Create and persist user
    user = User(
        email=user_in.email,
        full_name=user_in.full_name,
        hashed_password=hashed_pw,
        role=user_in.role,
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def authenticate_user(login_in: UserLogin, db: AsyncSession) -> User:
    """
    Validates user credentials against stored bcrypt hash while holding a shared
    row lock (FOR SHARE) on the user row across login session creation.
    """
    stmt = (
        select(User)
        .where(User.email == login_in.email)
        .with_for_update(read=True)
    )
    user = (await db.execute(stmt)).scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
        )

    if not verify_password(login_in.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
        )

    return user


async def create_user_session(
    user: User, db: AsyncSession
) -> Tuple[str, str, str]:
    """
    Creates an access token, refresh token, and paired CSRF token for a user.
    Returns: (access_token, plain_refresh_token, plain_csrf_token)
    """
    now = datetime.now(timezone.utc)
    access_token = create_access_token(user.id, user.email, user.role.value)

    refresh_plain = generate_refresh_token()
    csrf_plain = generate_csrf_token()

    token_hash = hash_token(refresh_plain)
    csrf_hash = hash_token(csrf_plain)

    family_id = uuid.uuid4()
    expires_at = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    token_record = RefreshToken(
        user_id=user.id,
        token_hash=token_hash,
        csrf_token_hash=csrf_hash,
        family_id=family_id,
        replaced_by_id=None,
        expires_at=expires_at,
        revoked_at=None,
    )
    db.add(token_record)
    await db.commit()

    return access_token, refresh_plain, csrf_plain


async def rotate_refresh_token(
    refresh_plain: str,
    csrf_plain: str,
    db: AsyncSession,
) -> Tuple[str, Optional[str], Optional[str]]:
    """
    Executes atomic refresh token rotation with:
    1. Row-level locking (SELECT ... FOR UPDATE)
    2. CSRF double-submit protection
    3. 30-second multi-tab concurrency grace window
    4. Immediate family-wide revocation on genuine theft/reuse after 30s
    Returns:
      - (new_access_token, new_refresh_plain, new_csrf_plain) on normal rotation
      - (new_access_token, None, None) on grace-window hit (omits Set-Cookie)
    """
    now = datetime.now(timezone.utc)
    token_hash = hash_token(refresh_plain)
    csrf_hash = hash_token(csrf_plain)

    # 1. Resolve user_id without locking RefreshToken first, then acquire User FOR SHARE
    #    before RefreshToken FOR UPDATE (strict global lock order: users -> refresh_tokens).
    token_user_id = (
        await db.execute(
            select(RefreshToken.user_id).where(RefreshToken.token_hash == token_hash)
        )
    ).scalar_one_or_none()
    if not token_user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token.",
        )

    user_stmt = (
        select(User)
        .where(User.id == token_user_id)
        .with_for_update(read=True)
    )
    user = (await db.execute(user_stmt)).scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User inactive.",
        )

    # 2. Acquire exclusive row lock on RefreshToken (multi-tab concurrency serializes here)
    stmt = (
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update()
    )
    result = await db.execute(stmt)
    token_record = result.scalar_one_or_none()

    if not token_record:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token.",
        )

    # 3. CSRF double-submit verification
    if token_record.csrf_token_hash != csrf_hash:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token mismatch.",
        )

    # 4. Expiration check
    # Ensure expires_at is timezone-aware
    expires_at = token_record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if expires_at < now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token expired.",
        )

    # 5. Revocation & Concurrency Grace Period Check
    if token_record.revoked_at is not None:
        revoked_at = token_record.revoked_at
        if revoked_at.tzinfo is None:
            revoked_at = revoked_at.replace(tzinfo=timezone.utc)

        elapsed = (now - revoked_at).total_seconds()
        if elapsed <= settings.REFRESH_TOKEN_GRACE_WINDOW_SECONDS:
            # Multi-tab concurrency grace window hit!
            # Lookup active head of the family
            head_stmt = (
                select(RefreshToken)
                .where(
                    RefreshToken.family_id == token_record.family_id,
                    RefreshToken.revoked_at.is_(None),
                )
                .order_by(RefreshToken.created_at.desc())
            )
            active_head = (await db.execute(head_stmt)).scalar_one_or_none()
            if not active_head:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Session terminated.",
                )

            # Return fresh access token using active user already verified under FOR SHARE
            new_access_token = create_access_token(
                user.id, user.email, user.role.value
            )
            return new_access_token, None, None
        else:
            # Genuine theft / replay after 30s! Revoke entire token family
            revoke_stmt = (
                update(RefreshToken)
                .where(
                    RefreshToken.family_id == token_record.family_id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
            await db.execute(revoke_stmt)
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token family revoked due to reuse detection.",
            )

    # 6. Normal rotation path (user already verified active under FOR SHARE)
    new_refresh_plain = generate_refresh_token()
    new_csrf_plain = generate_csrf_token()

    new_token_hash = hash_token(new_refresh_plain)
    new_csrf_hash = hash_token(new_csrf_plain)
    new_expires_at = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    new_record = RefreshToken(
        user_id=token_record.user_id,
        token_hash=new_token_hash,
        csrf_token_hash=new_csrf_hash,
        family_id=token_record.family_id,
        replaced_by_id=None,
        expires_at=new_expires_at,
        revoked_at=None,
    )
    db.add(new_record)
    await db.flush()

    token_record.revoked_at = now
    token_record.replaced_by_id = new_record.id
    await db.commit()

    new_access_token = create_access_token(user.id, user.email, user.role.value)
    return new_access_token, new_refresh_plain, new_csrf_plain


async def revoke_refresh_token_session(
    refresh_plain: Optional[str],
    user_id: Optional[uuid.UUID],
    db: AsyncSession,
) -> None:
    """
    Revokes refresh token family on explicit logout.
    """
    now = datetime.now(timezone.utc)
    if refresh_plain:
        token_hash = hash_token(refresh_plain)
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        token_record = (await db.execute(stmt)).scalar_one_or_none()
        if token_record:
            revoke_stmt = (
                update(RefreshToken)
                .where(
                    RefreshToken.family_id == token_record.family_id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
            await db.execute(revoke_stmt)
            await db.commit()
            return

    if user_id:
        revoke_user_stmt = (
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        await db.execute(revoke_user_stmt)
        await db.commit()

