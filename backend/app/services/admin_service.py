"""
Admin Governance & PII Pseudonymization Service adhering to
RESERVA v2.11 Sections 7.1.1, 10 and M5 Phase 4 Plan v2.3.

Concurrency & Privacy Invariants:
- Account erasure performs in-place PII minimization & pseudonymization (NOT complete
  anonymization, because immutable UUID primary keys and relational bookings, payments,
  payment_events, and idempotency_registry records are preserved).
- Multi-user admin mutations acquire User locks in canonical ascending UUID order
  (actor admin with FOR SHARE; target user with FOR UPDATE) to prevent deadlocks
  during concurrent peer-admin governance operations.
"""
from datetime import datetime, timezone
import logging
import secrets
from typing import List, Optional, Tuple
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, EntityNotFoundException
from app.core.security import hash_password
from app.models.booking import Booking
from app.models.enums import UserRole
from app.models.facility import Facility
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.admin import AdminUserEraseResponse

logger = logging.getLogger(__name__)

DELETED_EMAIL_DOMAIN = "anonymized.reserva.internal"
DELETED_FULL_NAME = "[Deleted User]"
SCRUBBED_NOTES_MARKER = "[Contact Info Scrubbed]"
SCRUBBED_CANCELLATION_REASON_MARKER = "[Cancellation Reason Scrubbed]"


def _escape_like(term: str) -> str:
    """Escapes SQL LIKE wildcards so literal user search terms match safely."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def _lock_admin_and_target_users(
    db: AsyncSession,
    target_user_id: uuid.UUID,
    admin_id: Optional[uuid.UUID] = None,
) -> User:
    """
    Acquires User row locks in canonical ascending UUID order to eliminate
    deadlocks under concurrent peer-admin governance requests.

    - If admin_id is provided and distinct from target_user_id:
      locks min(admin_id, target_user_id) first, then max(...), using FOR SHARE
      on the acting admin (re-verifying active ADMIN privileges) and FOR UPDATE
      on the target user.
    - If admin_id == target_user_id:
      acquires a single FOR UPDATE lock and verifies active ADMIN privileges.
    - If admin_id is None (system/service call):
      acquires FOR UPDATE on target_user_id directly.
    """
    if admin_id is None:
        target_user = (
            await db.execute(
                select(User).where(User.id == target_user_id).with_for_update()
            )
        ).scalar_one_or_none()
        if not target_user:
            raise EntityNotFoundException("User", target_user_id)
        return target_user

    if admin_id == target_user_id:
        target_user = (
            await db.execute(
                select(User).where(User.id == target_user_id).with_for_update()
            )
        ).scalar_one_or_none()
        if (
            not target_user
            or not target_user.is_active
            or target_user.role != UserRole.ADMIN
        ):
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User not found or inactive.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return target_user

    admin_user: Optional[User] = None
    target_user: Optional[User] = None

    for uid in sorted((admin_id, target_user_id)):
        if uid == admin_id:
            admin_user = (
                await db.execute(
                    select(User).where(User.id == admin_id).with_for_update(read=True)
                )
            ).scalar_one_or_none()
            if (
                not admin_user
                or not admin_user.is_active
                or admin_user.role != UserRole.ADMIN
            ):
                await db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="User not found or inactive.",
                    headers={"WWW-Authenticate": "Bearer"},
                )
        else:
            target_user = (
                await db.execute(
                    select(User).where(User.id == target_user_id).with_for_update()
                )
            ).scalar_one_or_none()

    if not target_user:
        await db.rollback()
        raise EntityNotFoundException("User", target_user_id)

    return target_user


async def list_users(
    db: AsyncSession,
    page: int = 1,
    limit: int = 20,
    role: Optional[UserRole] = None,
    is_active: Optional[bool] = None,
    search: Optional[str] = None,
) -> Tuple[List[User], int]:
    """Lists registered users globally with optional role, status, and search filters."""
    query = select(User)
    count_query = select(func.count(User.id))

    if role is not None:
        query = query.where(User.role == role)
        count_query = count_query.where(User.role == role)

    if is_active is not None:
        query = query.where(User.is_active == is_active)
        count_query = count_query.where(User.is_active == is_active)

    if search:
        clean_search = search.strip()
        if clean_search:
            pattern = f"%{_escape_like(clean_search)}%"
            search_clause = or_(
                User.email.ilike(pattern, escape="\\"),
                User.full_name.ilike(pattern, escape="\\"),
            )
            query = query.where(search_clause)
            count_query = count_query.where(search_clause)

    total = int((await db.execute(count_query)).scalar_one() or 0)
    offset = (page - 1) * limit
    items = list(
        (
            await db.execute(
                query.order_by(User.created_at.desc(), User.id.asc())
                .offset(offset)
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return items, total


async def list_all_facilities(
    db: AsyncSession,
    page: int = 1,
    limit: int = 20,
    is_active: Optional[bool] = None,
) -> Tuple[List[Tuple[Facility, str]], int]:
    """Lists all facilities across all owners (no tenant filtering) with owner email."""
    query = select(Facility, User.email).join(User, Facility.owner_id == User.id)
    count_query = select(func.count(Facility.id))

    if is_active is not None:
        query = query.where(Facility.is_active == is_active)
        count_query = count_query.where(Facility.is_active == is_active)

    total = int((await db.execute(count_query)).scalar_one() or 0)
    offset = (page - 1) * limit
    rows = (
        await db.execute(
            query.order_by(Facility.created_at.desc(), Facility.id.asc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return [(fac, owner_email) for fac, owner_email in rows], total


async def update_user_status(
    db: AsyncSession,
    user_id: uuid.UUID,
    is_active: bool,
    admin_id: Optional[uuid.UUID] = None,
) -> User:
    """
    Activates or deactivates a user account.
    On deactivation, revokes all active refresh tokens atomically in the same transaction.
    """
    if admin_id is not None and user_id == admin_id and is_active is False:
        raise ConflictException("Administrators cannot deactivate their own active account.")

    try:
        target_user = await _lock_admin_and_target_users(
            db, target_user_id=user_id, admin_id=admin_id
        )

        previous_is_active = target_user.is_active
        now_utc = datetime.now(timezone.utc)

        target_user.is_active = is_active
        target_user.updated_at = now_utc

        tokens_revoked_count = 0
        if is_active is False:
            revoke_res = await db.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.user_id == user_id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=now_utc)
            )
            tokens_revoked_count = revoke_res.rowcount or 0

        await db.commit()
        await db.refresh(target_user)

        logger.info(
            "Admin user status updated: target=%s active=%s->%s revoked_tokens=%d.",
            str(user_id),
            previous_is_active,
            is_active,
            tokens_revoked_count,
            extra={
                "event": "admin_user_status_updated",
                "actor_admin_id": str(admin_id) if admin_id else "system",
                "target_user_id": str(user_id),
                "previous_is_active": previous_is_active,
                "new_is_active": is_active,
                "tokens_revoked_count": tokens_revoked_count,
            },
        )
        return target_user
    except Exception:
        if db.in_transaction():
            await db.rollback()
        raise


async def pseudonymize_user_account(
    user_id: uuid.UUID,
    db: AsyncSession,
    admin_id: Optional[uuid.UUID] = None,
) -> AdminUserEraseResponse:
    """
    Executes canonical in-place PII minimization & pseudonymization per v2.11 §7.1.1.

    Note: This implements pseudonymization (NOT guaranteed complete anonymization) because
    the immutable user UUID primary key and linked historical bookings, payments, payment_events,
    and idempotency_registry records are permanently preserved for financial and audit integrity.
    """
    if admin_id is not None and user_id == admin_id:
        raise ConflictException("Administrators cannot erase their own account.")

    try:
        target_user = await _lock_admin_and_target_users(
            db, target_user_id=user_id, admin_id=admin_id
        )

        now_utc = datetime.now(timezone.utc)

        # 1. PII minimization on users row (preserving immutable UUID primary key)
        target_user.email = f"deleted_{target_user.id}@{DELETED_EMAIL_DOMAIN}"
        target_user.full_name = DELETED_FULL_NAME

        # 2. Cryptographically valid bcrypt invalidation via discarded ephemeral secret
        ephemeral_secret = secrets.token_urlsafe(32)
        target_user.hashed_password = hash_password(ephemeral_secret)
        del ephemeral_secret

        target_user.is_active = False
        target_user.updated_at = now_utc

        # 3. Revoke all active refresh tokens
        revoke_res = await db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now_utc)
        )
        tokens_revoked_count = revoke_res.rowcount or 0

        # 4. Scrub free-text reservation PII (notes & unconstrained cancellation_reason)
        notes_res = await db.execute(
            update(Booking)
            .where(
                Booking.customer_id == user_id,
                Booking.notes.is_not(None),
                Booking.notes != SCRUBBED_NOTES_MARKER,
            )
            .values(notes=SCRUBBED_NOTES_MARKER, updated_at=now_utc)
        )
        notes_scrubbed_count = notes_res.rowcount or 0

        cancel_res = await db.execute(
            update(Booking)
            .where(
                Booking.customer_id == user_id,
                Booking.cancellation_reason.is_not(None),
                Booking.cancellation_reason != SCRUBBED_CANCELLATION_REASON_MARKER,
            )
            .values(
                cancellation_reason=SCRUBBED_CANCELLATION_REASON_MARKER,
                updated_at=now_utc,
            )
        )
        cancellation_reasons_scrubbed_count = cancel_res.rowcount or 0

        await db.commit()

        logger.warning(
            "User account pseudonymized: target=%s tokens_revoked=%d notes_scrubbed=%d cancellation_reasons_scrubbed=%d.",
            str(user_id),
            tokens_revoked_count,
            notes_scrubbed_count,
            cancellation_reasons_scrubbed_count,
            extra={
                "event": "user_account_pseudonymized",
                "actor_admin_id": str(admin_id) if admin_id else "system",
                "target_user_id": str(user_id),
                "tokens_revoked_count": tokens_revoked_count,
                "notes_scrubbed_count": notes_scrubbed_count,
                "cancellation_reasons_scrubbed_count": cancellation_reasons_scrubbed_count,
                "timestamp": now_utc.isoformat(),
            },
        )

        return AdminUserEraseResponse(
            user_id=target_user.id,
            email=target_user.email,
            full_name=target_user.full_name,
            is_active=target_user.is_active,
            tokens_revoked_count=tokens_revoked_count,
            notes_scrubbed_count=notes_scrubbed_count,
            cancellation_reasons_scrubbed_count=cancellation_reasons_scrubbed_count,
            pseudonymized_at=now_utc,
        )
    except Exception:
        if db.in_transaction():
            await db.rollback()
        raise
