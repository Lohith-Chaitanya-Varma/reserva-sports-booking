"""
Analytics API Router adhering to RESERVA v2.11 Section 10 and M5 Phase 4 Plan v2.3.
Mounted under /api/v1/analytics.
"""
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_facility_for_owner, require_role
from app.models.enums import UserRole
from app.models.facility import Facility
from app.models.user import User
from app.schemas.analytics import (
    FacilityOverviewResponse,
    FacilityPeakHoursResponse,
    FacilityTrendsResponse,
    PlatformOverviewResponse,
)
from app.services import analytics_service

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get(
    "/facility/{id}/overview",
    response_model=FacilityOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Get lifetime booking/revenue totals and trailing-window utilisation overview for an owned facility",
)
async def get_facility_overview(
    period_days: int = Query(
        default=30,
        ge=1,
        le=365,
        description=(
            "Trailing facility-local calendar day window used for utilisation_rate (1 to 365, default 30). "
            "Lifetime booking totals, total_booking_hours, and total_revenue remain all-time."
        ),
    ),
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
) -> FacilityOverviewResponse:
    """
    Retrieves facility-level analytics computed directly from PostgreSQL records:
    - Lifetime summary totals (`totals_scope="all_time"`): `total_bookings`,
      `confirmed_bookings`, `cancelled_bookings`, `total_booking_hours`, and verified
      payment `total_revenue`.
    - Trailing-window utilisation (`utilisation_scope="trailing_period_days"`):
      `utilisation_rate` computed across the trailing `period_days` facility-local days
      bounded by `[utilisation_window_start_date, utilisation_window_end_date]`.
    Authorized for the facility's owner or platform admin.
    """
    return await analytics_service.get_facility_overview(
        db=db,
        facility=facility,
        period_days=period_days,
    )


@router.get(
    "/facility/{id}/trends",
    response_model=FacilityTrendsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get daily booking and payment-settled revenue trends in facility timezone",
)
async def get_facility_trends(
    period_days: int = Query(
        default=30,
        ge=1,
        le=365,
        description="Number of trailing facility-local calendar days (1 to 365, default 30).",
    ),
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
) -> FacilityTrendsResponse:
    """
    Retrieves continuous zero-filled daily booking counts (by booking local start date)
    and verified payment revenue (by Payment.processed_at in facility IANA timezone).
    Authorized for the facility's owner or platform admin.
    """
    return await analytics_service.get_facility_trends(
        db=db,
        facility=facility,
        period_days=period_days,
    )


@router.get(
    "/facility/{id}/peak-hours",
    response_model=FacilityPeakHoursResponse,
    status_code=status.HTTP_200_OK,
    summary="Get 24-hour confirmed booking distribution in facility timezone",
)
async def get_facility_peak_hours(
    period_days: int = Query(
        default=30,
        ge=1,
        le=365,
        description="Number of trailing facility-local calendar days (1 to 365, default 30).",
    ),
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
) -> FacilityPeakHoursResponse:
    """
    Retrieves a 24-bucket (hours 0..23) hourly distribution of confirmed bookings
    converted into the facility's configured IANA timezone across the trailing `period_days`.
    Pending, cancelled, expired, and failed bookings are excluded. Hours with no
    confirmed bookings are zero-filled.
    Authorized for the facility's owner or platform admin.
    """
    return await analytics_service.get_facility_peak_hours(
        db=db,
        facility=facility,
        period_days=period_days,
    )


@router.get(
    "/admin/overview",
    response_model=PlatformOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Get platform-wide user, active-account, tenant-growth, facility, booking, and GMV metrics",
)
async def get_platform_overview(
    period_days: int = Query(
        default=30,
        ge=1,
        le=365,
        description=(
            "Trailing UTC calendar day window (1 to 365, default 30) used for tenant and facility "
            "growth comparison against the immediately preceding equivalent period."
        ),
    ),
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> PlatformOverviewResponse:
    """
    Retrieves cross-tenant platform metrics including user & active-user counts,
    owner/tenant growth vs. the preceding equivalent `period_days` UTC window,
    facility counts, reservation volume, and verified platform GMV.
    Strictly restricted to platform admins.
    """
    return await analytics_service.get_platform_overview(db=db, period_days=period_days)
