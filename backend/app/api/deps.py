import uuid
from typing import AsyncGenerator, Optional

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFoundException, ForbiddenException
from app.core.security import decode_access_token
from app.db.session import async_session_factory
from app.models.enums import UserRole
from app.models.user import User
from app.models.facility import Facility

security = HTTPBearer(auto_error=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency that yields an async database session."""
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()


def _decode_user_id_from_credentials(
    credentials: Optional[HTTPAuthorizationCredentials],
) -> uuid.UUID:
    """Extracts and validates subject UUID from JWT Bearer credentials."""
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    try:
        payload = decode_access_token(token)
        user_id_str: str = payload.get("sub")
        if not user_id_str:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token payload missing subject identifier.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return uuid.UUID(user_id_str)
    except (JWTError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials or token expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Security(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    Validates JWT Bearer access token and returns authenticated active user
    with a shared row lock (FOR SHARE) held for the request transaction to serialize
    safely against concurrent deactivation or PII pseudonymization.
    """
    user_id = _decode_user_id_from_credentials(credentials)

    stmt = select(User).where(User.id == user_id).with_for_update(read=True)
    user = (await db.execute(stmt)).scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user


async def require_admin_actor(
    credentials: Optional[HTTPAuthorizationCredentials] = Security(security),
) -> User:
    """
    Authenticates an active ADMIN actor inside an isolated, immediately closed
    read session so zero User row locks are held before entering multi-user
    admin services that enforce canonical ascending UUID lock ordering.
    """
    user_id = _decode_user_id_from_credentials(credentials)

    async with async_session_factory() as auth_db:
        stmt = select(User).where(User.id == user_id)
        user = (await auth_db.execute(stmt)).scalar_one_or_none()

    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Operation requires {UserRole.ADMIN.value} privileges.",
        )

    return user


def require_role(required_role: UserRole):
    """
    Dependency factory enforcing single-role RBAC.
    """
    async def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role != required_role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Operation requires {required_role.value} privileges.",
            )
        return current_user

    return role_checker


def require_roles(*allowed_roles: UserRole):
    """
    Dependency factory allowing any of the specified roles.
    """
    async def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Operation requires one of {[r.value for r in allowed_roles]} privileges.",
            )
        return current_user

    return role_checker


async def get_facility_for_owner(
    id: uuid.UUID,
    current_user: User = Depends(require_roles(UserRole.OWNER, UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> Facility:
    """
    Validates that the target facility exists and that the authenticated user
    is its owner or an admin.
    """
    stmt = select(Facility).where(Facility.id == id)
    facility = (await db.execute(stmt)).scalar_one_or_none()
    if not facility:
        raise EntityNotFoundException("Facility", id)
    if current_user.role != UserRole.ADMIN and facility.owner_id != current_user.id:
        raise ForbiddenException("You are not authorized to manage this facility.")
    return facility

