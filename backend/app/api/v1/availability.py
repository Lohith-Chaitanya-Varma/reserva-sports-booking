"""
Availability API endpoints adhering to RESERVA v2.11 Section 10 and 11.
Mounted under /api/v1.
"""
from datetime import date
import uuid
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.schemas.availability import AvailabilityResponse
from app.services import availability_service

router = APIRouter(tags=["Availability Engine"])


@router.get(
    "/resources/{id}/availability",
    response_model=AvailabilityResponse,
    status_code=status.HTTP_200_OK,
    summary="Get resource availability for a specific calendar date",
)
async def get_resource_availability(
    id: uuid.UUID,
    date: date = Query(..., description="Target facility-local calendar date (YYYY-MM-DD)"),
    db: AsyncSession = Depends(get_db),
) -> AvailabilityResponse:
    """
    Public endpoint retrieving available time slots for a bookable resource on a given date.
    Calculates slots using monotonic UTC stepping, universal DST gap/fold resolution,
    blackout date suppression, and multi-tier dynamic pricing resolution.
    """
    return await availability_service.get_resource_availability(
        db=db,
        resource_id=id,
        target_date=date,
    )

