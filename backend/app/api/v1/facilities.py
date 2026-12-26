"""
Facility, Resource, Operating Hours, and Blackout Date API endpoints.
Mounted under /api/v1/facilities.
Adheres to RESERVA v2.11 Section 10.
"""
import math
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import (
    get_current_user,
    get_db,
    get_facility_for_owner,
    require_role,
    require_roles,
)
from app.models.enums import UserRole
from app.models.facility import Facility
from app.models.user import User
from app.schemas.blackout_date import BlackoutDateCreate, BlackoutDateResponse
from app.schemas.facility import (
    FacilityCreate,
    FacilityListResponse,
    FacilityResponse,
    FacilityUpdate,
)
from app.schemas.operating_hours import OperatingHoursResponse, OperatingHoursUpdate
from app.schemas.resource import ResourceCreate, ResourceResponse, ResourceUpdate
from app.services import facility_service

router = APIRouter(prefix="/facilities", tags=["Facilities & Resources"])


# ==============================================================================
# Facility Endpoints
# ==============================================================================

@router.get("", response_model=FacilityListResponse, status_code=status.HTTP_200_OK)
async def list_facilities(
    sport: Optional[str] = Query(None, description="Filter by sport category (case-insensitive)"),
    city: Optional[str] = Query(None, description="Filter by city name (case-insensitive substring)"),
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(20, ge=1, le=100, description="Items per page"),
    db: AsyncSession = Depends(get_db),
):
    """Public catalog endpoint listing active facilities with filtering and pagination."""
    items, total = await facility_service.list_facilities(
        db, sport=sport, city=city, page=page, limit=limit
    )
    pages = math.ceil(total / limit) if total > 0 else 1
    return FacilityListResponse(
        items=items,
        total=total,
        page=page,
        limit=limit,
        pages=pages,
    )


@router.get("/mine", response_model=FacilityListResponse, status_code=status.HTTP_200_OK)
async def list_my_facilities(
    is_active: Optional[bool] = Query(None, description="Filter by facility active status"),
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(20, ge=1, le=100, description="Items per page"),
    current_user: User = Depends(require_roles(UserRole.OWNER, UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    """Owner endpoint listing all facilities owned by the authenticated user (including inactive)."""
    items, total = await facility_service.list_owner_facilities(
        db, current_user.id, is_active=is_active, page=page, limit=limit
    )
    pages = math.ceil(total / limit) if total > 0 else 1
    return FacilityListResponse(
        items=items,
        total=total,
        page=page,
        limit=limit,
        pages=pages,
    )


@router.get("/{id}", response_model=FacilityResponse, status_code=status.HTTP_200_OK)
async def get_facility_details(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Public endpoint retrieving full facility details."""
    return await facility_service.get_facility(db, id)


@router.get("/{id}/manage", response_model=FacilityResponse, status_code=status.HTTP_200_OK)
async def get_facility_for_management(
    facility: Facility = Depends(get_facility_for_owner),
):
    """Owner/Admin endpoint retrieving facility details regardless of active status."""
    return facility


@router.post("", response_model=FacilityResponse, status_code=status.HTTP_201_CREATED)
async def create_facility(
    data: FacilityCreate,
    current_user: User = Depends(require_role(UserRole.OWNER)),
    db: AsyncSession = Depends(get_db),
):
    """Owner endpoint creating a facility with auto-generated slug and collision retries."""
    return await facility_service.create_facility(db, current_user.id, data)


@router.patch("/{id}", response_model=FacilityResponse, status_code=status.HTTP_200_OK)
async def update_facility(
    data: FacilityUpdate,
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
):
    """Owner/Admin endpoint updating facility profile details or active status."""
    return await facility_service.update_facility(db, facility, data)


@router.post("/{id}/activate", response_model=FacilityResponse, status_code=status.HTTP_200_OK)
async def activate_facility(
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
):
    """Owner/Admin endpoint reactivating an inactive facility without reactivating child resources."""
    return await facility_service.reactivate_facility(db, facility)


@router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_facility(
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
):
    """Owner/Admin endpoint soft-deleting a facility and deactivating child resources."""
    await facility_service.soft_delete_facility(db, facility)


# ==============================================================================
# Resource Endpoints
# ==============================================================================

@router.get("/{id}/resources", response_model=List[ResourceResponse], status_code=status.HTTP_200_OK)
async def list_facility_resources(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Public endpoint listing active bookable resources under a facility."""
    return await facility_service.list_resources(db, id)


@router.get("/{id}/resources/manage", response_model=List[ResourceResponse], status_code=status.HTTP_200_OK)
async def list_facility_resources_for_management(
    is_active: Optional[bool] = Query(None, description="Filter by resource active status"),
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
):
    """Owner/Admin endpoint listing resources under an owned facility, including inactive resources."""
    return await facility_service.list_resources_for_owner(db, facility.id, is_active=is_active)


@router.post("/{id}/resources", response_model=ResourceResponse, status_code=status.HTTP_201_CREATED)
async def create_facility_resource(
    data: ResourceCreate,
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
):
    """Owner endpoint creating a resource under their facility."""
    return await facility_service.create_resource(db, facility, data)


@router.patch("/{id}/resources/{rid}", response_model=ResourceResponse, status_code=status.HTTP_200_OK)
async def update_facility_resource(
    rid: uuid.UUID,
    data: ResourceUpdate,
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
):
    """Owner endpoint updating a resource (including reactivation)."""
    resource = await facility_service.get_resource(db, facility.id, rid, include_inactive=True)
    return await facility_service.update_resource(db, resource, data)


@router.post("/{id}/resources/{rid}/activate", response_model=ResourceResponse, status_code=status.HTTP_200_OK)
async def activate_facility_resource(
    rid: uuid.UUID,
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
):
    """Owner/Admin endpoint reactivating an inactive resource under an owned facility."""
    resource = await facility_service.get_resource(db, facility.id, rid, include_inactive=True)
    return await facility_service.reactivate_resource(db, resource)


@router.delete("/{id}/resources/{rid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_facility_resource(
    rid: uuid.UUID,
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
):
    """Owner endpoint soft-deleting a resource."""
    resource = await facility_service.get_resource(db, facility.id, rid)
    await facility_service.soft_delete_resource(db, resource)


# ==============================================================================
# Operating Hours Endpoints
# ==============================================================================

@router.get("/{id}/hours", response_model=List[OperatingHoursResponse], status_code=status.HTTP_200_OK)
async def get_operating_hours(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Public endpoint retrieving the 7-day operating schedule for a facility."""
    return await facility_service.get_operating_hours(db, id)


@router.get("/{id}/hours/manage", response_model=List[OperatingHoursResponse], status_code=status.HTTP_200_OK)
async def get_operating_hours_for_management(
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
):
    """Owner/Admin endpoint retrieving operating hours even when a facility is inactive."""
    return await facility_service.get_operating_hours_for_owner(db, facility.id)


@router.put("/{id}/hours", response_model=List[OperatingHoursResponse], status_code=status.HTTP_200_OK)
async def set_operating_hours(
    data: OperatingHoursUpdate,
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
):
    """Owner endpoint replacing the entire weekly schedule (Days 0-6) atomically."""
    return await facility_service.set_operating_hours(db, facility.id, data)


# ==============================================================================
# Blackout Dates Endpoints
# ==============================================================================

@router.get("/{id}/blackouts", response_model=List[BlackoutDateResponse], status_code=status.HTTP_200_OK)
async def list_blackout_dates(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Public endpoint listing scheduled blackout dates for a facility."""
    return await facility_service.list_blackout_dates(db, id)


@router.get("/{id}/blackouts/manage", response_model=List[BlackoutDateResponse], status_code=status.HTTP_200_OK)
async def list_blackout_dates_for_management(
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
):
    """Owner/Admin endpoint listing blackout dates even when a facility is inactive."""
    return await facility_service.list_blackout_dates_for_owner(db, facility.id)


@router.post("/{id}/blackouts", response_model=BlackoutDateResponse, status_code=status.HTTP_201_CREATED)
async def create_blackout_date(
    data: BlackoutDateCreate,
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
):
    """Owner endpoint declaring a blackout date."""
    return await facility_service.create_blackout_date(db, facility.id, data)


@router.delete("/{id}/blackouts/{bid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_blackout_date(
    bid: uuid.UUID,
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
):
    """Owner endpoint removing a blackout date."""
    await facility_service.delete_blackout_date(db, facility.id, bid)

