"""
Bookings API Router adhering to RESERVA v2.11 Sections 7.7, 11, and 14.
Provides slot hold creation, listing, details, cancellation, and owner facility booking inspection.
"""
from typing import Any, Dict, List, Optional
import uuid
from fastapi import APIRouter, Depends, Query, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_current_user,
    get_db,
    get_facility_for_owner,
    require_role,
    require_roles,
)
from app.core.exceptions import ConflictException
from app.models.enums import BookingStatus, UserRole
from app.models.facility import Facility
from app.models.user import User
from app.schemas.booking import (
    BookingCancelRequest,
    BookingCreateRequest,
    BookingResponse,
)
from app.services import booking_service

router = APIRouter(tags=["Bookings"])


@router.post(
    "/bookings",
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_booking_hold(
    data: BookingCreateRequest,
    current_user: User = Depends(require_role(UserRole.CUSTOMER)),
    db: AsyncSession = Depends(get_db),
) -> BookingResponse:
    """
    Creates a temporary booking hold for a customer.
    Enforces authoritative idempotency registry and PostgreSQL GiST exclusion constraint.
    """
    booking_or_replay = await booking_service.create_booking_hold(db, current_user.id, data)
    if isinstance(booking_or_replay, booking_service.ArchivedBookingReplay):
        try:
            return BookingResponse.model_validate(booking_or_replay.payload)
        except ValidationError as exc:
            raise ConflictException("Archived idempotency replay payload is invalid.") from exc
    return BookingResponse.from_orm_booking(booking_or_replay)


@router.get(
    "/bookings",
    response_model=Dict[str, Any],
    status_code=status.HTTP_200_OK,
)
async def list_customer_bookings(
    status_filter: Optional[BookingStatus] = Query(default=None, alias="status"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(require_role(UserRole.CUSTOMER)),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Lists bookings created by the authenticated customer."""
    bookings, total = await booking_service.list_customer_bookings(
        db, current_user.id, status=status_filter, skip=skip, limit=limit
    )
    return {
        "items": [BookingResponse.from_orm_booking(b) for b in bookings],
        "total": total,
        "skip": skip,
        "limit": limit,
    }


@router.get(
    "/bookings/{booking_id}",
    response_model=BookingResponse,
    status_code=status.HTTP_200_OK,
)
async def get_booking_details(
    booking_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> BookingResponse:
    """
    Retrieves details for a booking.
    Authorized for the customer who created it or the facility owner.
    """
    booking = await booking_service.get_booking_by_id(
        db, booking_id, current_user.id, current_user.role
    )
    return BookingResponse.from_orm_booking(booking)


@router.post(
    "/bookings/{booking_id}/cancel",
    response_model=BookingResponse,
    status_code=status.HTTP_200_OK,
)
async def cancel_booking(
    booking_id: uuid.UUID,
    body: Optional[BookingCancelRequest] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> BookingResponse:
    """
    Cancels an active booking, freeing the reserved slot.
    Authorized for the owning customer or facility owner.
    """
    reason = body.cancellation_reason if body else None
    booking = await booking_service.cancel_booking(
        db, booking_id, current_user.id, current_user.role, cancellation_reason=reason
    )
    return BookingResponse.from_orm_booking(booking)


@router.get(
    "/facilities/{id}/bookings",
    response_model=Dict[str, Any],
    status_code=status.HTTP_200_OK,
)
async def list_facility_bookings(
    id: uuid.UUID,
    facility: Facility = Depends(get_facility_for_owner),
    status_filter: Optional[BookingStatus] = Query(default=None, alias="status"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(require_roles(UserRole.OWNER, UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    """Lists all bookings across a facility for an authorized owner."""
    bookings, total = await booking_service.list_facility_bookings(
        db, facility.id, current_user.id, current_user.role, status=status_filter, skip=skip, limit=limit
    )
    return {
        "items": [BookingResponse.from_orm_booking(b) for b in bookings],
        "total": total,
        "skip": skip,
        "limit": limit,
    }

