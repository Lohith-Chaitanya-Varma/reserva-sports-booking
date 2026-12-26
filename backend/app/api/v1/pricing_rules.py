"""
Pricing Rules API endpoints adhering to RESERVA v2.11 Section 7.6 and 10.
Mounted under /api/v1/facilities/{id}/resources/{rid}/pricing-rules.
"""
from typing import List
import uuid
from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_facility_for_owner
from app.models.facility import Facility
from app.schemas.pricing_rule import (
    PricingRuleCreate,
    PricingRuleResponse,
    PricingRuleUpdate,
)
from app.services import facility_service, pricing_service

router = APIRouter(
    prefix="/facilities/{id}/resources/{rid}/pricing-rules",
    tags=["Pricing Rules Management"],
)


@router.post("", response_model=PricingRuleResponse, status_code=status.HTTP_201_CREATED)
async def create_resource_pricing_rule(
    rid: uuid.UUID,
    data: PricingRuleCreate,
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
) -> PricingRuleResponse:
    """Owner endpoint creating a pricing rule for a resource under their facility."""
    resource = await facility_service.get_resource(db, facility.id, rid, include_inactive=True)
    return await pricing_service.create_pricing_rule(db, resource.id, data)


@router.get("", response_model=List[PricingRuleResponse], status_code=status.HTTP_200_OK)
async def list_resource_pricing_rules(
    rid: uuid.UUID,
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
) -> List[PricingRuleResponse]:
    """Owner endpoint listing all pricing rules configured for a resource."""
    resource = await facility_service.get_resource(db, facility.id, rid, include_inactive=True)
    return await pricing_service.list_pricing_rules(db, resource.id)


@router.patch("/{pid}", response_model=PricingRuleResponse, status_code=status.HTTP_200_OK)
async def update_resource_pricing_rule(
    rid: uuid.UUID,
    pid: uuid.UUID,
    data: PricingRuleUpdate,
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
) -> PricingRuleResponse:
    """Owner endpoint updating an existing pricing rule."""
    resource = await facility_service.get_resource(db, facility.id, rid, include_inactive=True)
    rule = await pricing_service.get_pricing_rule(db, resource.id, pid)
    return await pricing_service.update_pricing_rule(db, rule, data)


@router.delete("/{pid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_resource_pricing_rule(
    rid: uuid.UUID,
    pid: uuid.UUID,
    facility: Facility = Depends(get_facility_for_owner),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Owner endpoint deleting a pricing rule."""
    resource = await facility_service.get_resource(db, facility.id, rid, include_inactive=True)
    rule = await pricing_service.get_pricing_rule(db, resource.id, pid)
    await pricing_service.delete_pricing_rule(db, rule)

