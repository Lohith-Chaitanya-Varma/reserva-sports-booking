"""
Platform Administration & User Pseudonymization API Router adhering to
RESERVA v2.11 Sections 7.1.1, 10 and M5 Phase 4 Plan v2.3.
Mounted under /api/v1/admin.
"""
import math
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, require_admin_actor, require_role
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.admin import (
    AdminFacilityListResponse,
    AdminFacilityResponse,
    AdminUserEraseResponse,
    AdminUserListResponse,
    AdminUserStatusUpdateRequest,
)
from app.schemas.auth import UserResponse
from app.services import admin_service

router = APIRouter(prefix="/admin", tags=["Platform Administration"])


@router.get(
    "/users",
    response_model=AdminUserListResponse,
    status_code=status.HTTP_200_OK,
    summary="List registered users globally with pagination and filtering",
)
async def list_users(
    role: Optional[UserRole] = Query(None, description="Filter by user role"),
    is_active: Optional[bool] = Query(None, description="Filter by account active status"),
    search: Optional[str] = Query(
        None,
        max_length=100,
        description="Case-insensitive substring search across email and full_name",
    ),
    page: int = Query(1, ge=1, description="1-based page number"),
    limit: int = Query(20, ge=1, le=100, description="Items per page (1 to 100)"),
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> AdminUserListResponse:
    """Admin endpoint listing users across the platform (excludes hashed_password)."""
    normalized_search = search.strip() if search and search.strip() else None
    users, total = await admin_service.list_users(
        db=db,
        page=page,
        limit=limit,
        role=role,
        is_active=is_active,
        search=normalized_search,
    )
    pages = math.ceil(total / limit) if total > 0 else 1
    return AdminUserListResponse(
        items=[UserResponse.model_validate(u) for u in users],
        total=total,
        page=page,
        limit=limit,
        pages=pages,
    )


@router.patch(
    "/users/{id}",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Activate or deactivate a user account",
)
async def update_user_status(
    id: uuid.UUID,
    data: AdminUserStatusUpdateRequest,
    current_admin: User = Depends(require_admin_actor),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """
    Admin endpoint toggling account active status (is_active only).
    Deactivation atomically revokes all active refresh tokens for the user.
    """
    user = await admin_service.update_user_status(
        db=db,
        user_id=id,
        is_active=data.is_active,
        admin_id=current_admin.id,
    )
    return UserResponse.model_validate(user)


@router.post(
    "/users/{id}/erase",
    response_model=AdminUserEraseResponse,
    status_code=status.HTTP_200_OK,
    summary="Pseudonymize user PII in place while preserving relational ledgers",
)
async def erase_user_account(
    id: uuid.UUID,
    current_admin: User = Depends(require_admin_actor),
    db: AsyncSession = Depends(get_db),
) -> AdminUserEraseResponse:
    """
    Dedicated admin endpoint executing v2.11 §7.1.1 in-place PII minimization and
    pseudonymization (preserves UUID primary key and historical bookings, payments,
    payment_events, and idempotency_registry records; does not claim complete anonymization).
    """
    return await admin_service.pseudonymize_user_account(
        user_id=id,
        db=db,
        admin_id=current_admin.id,
    )


@router.get(
    "/facilities",
    response_model=AdminFacilityListResponse,
    status_code=status.HTTP_200_OK,
    summary="List all facilities across all owners for platform governance",
)
async def list_all_facilities(
    is_active: Optional[bool] = Query(None, description="Filter by facility active status"),
    page: int = Query(1, ge=1, description="1-based page number"),
    limit: int = Query(20, ge=1, le=100, description="Items per page (1 to 100)"),
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> AdminFacilityListResponse:
    """Admin endpoint auditing all facilities across all owners with owner email."""
    rows, total = await admin_service.list_all_facilities(
        db=db,
        page=page,
        limit=limit,
        is_active=is_active,
    )
    pages = math.ceil(total / limit) if total > 0 else 1
    return AdminFacilityListResponse(
        items=[
            AdminFacilityResponse.from_orm_with_owner(fac, owner_email)
            for fac, owner_email in rows
        ],
        total=total,
        page=page,
        limit=limit,
        pages=pages,
    )
