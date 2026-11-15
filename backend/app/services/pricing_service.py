"""
Dynamic Pricing Service adhering to RESERVA v2.11 Section 7.6.
Resolves multi-tier pricing rules with deterministic priority and specificity tie-breaking.
"""
import uuid
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional, Tuple
from zoneinfo import ZoneInfo
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFoundException, ValidationException
from app.models.pricing_rule import PricingRule
from app.schemas.pricing_rule import PricingRuleCreate, PricingRuleUpdate


def calculate_specificity_score(rule: PricingRule) -> int:
    """
    Computes specificity score based on constraint dimensions:
    - Time Specificity (weight 4): 1 if time window is specified else 0.
    - Day Specificity (weight 2): 1 if applies_to_days is specified else 0.
    - Date Specificity (weight 1): 1 if date bounds are specified else 0.
    Range: 0 (unconstrained base rate) to 7 (fully constrained promotional rate).
    """
    has_time = 1 if rule.start_time is not None else 0
    has_day = 1 if rule.applies_to_days is not None else 0
    has_date = 1 if (rule.valid_from is not None or rule.valid_until is not None) else 0
    return (has_time * 4) + (has_day * 2) + has_date


def matches_rule(rule: PricingRule, slot_local_dt: datetime) -> bool:
    """
    Evaluates whether a pricing rule is temporally applicable to a slot's local datetime.
    """
    local_date = slot_local_dt.date()
    local_time = slot_local_dt.time()
    local_weekday = local_date.weekday()  # 0=Monday, 6=Sunday

    # 1. Calendar Date Bounds
    if rule.valid_from is not None and local_date < rule.valid_from:
        return False
    if rule.valid_until is not None and local_date > rule.valid_until:
        return False

    # 2. Day of Week
    if rule.applies_to_days is not None and local_weekday not in rule.applies_to_days:
        return False

    # 3. Time Window
    if rule.start_time is not None and rule.end_time is not None:
        if rule.start_time <= rule.end_time:
            # Daytime window: start_time <= local_time < end_time
            if not (rule.start_time <= local_time < rule.end_time):
                return False
        else:
            # Overnight window spanning midnight (e.g. 22:00:00 to 04:00:00)
            if not (local_time >= rule.start_time or local_time < rule.end_time):
                return False

    return True


def rule_sort_key(rule: PricingRule) -> tuple:
    """
    Deterministic tuple key for pricing rule resolution:
    1. priority (Highest integer wins)
    2. specificity_score (More specific rule wins)
    3. updated_at (More recently modified rule wins)
    4. id (Deterministic UUID tie-breaker)
    """
    return (
        rule.priority,
        calculate_specificity_score(rule),
        rule.updated_at,
        rule.id,
    )


def calculate_slot_price(
    rules: List[PricingRule],
    slot_start_utc: datetime,
    tz: ZoneInfo,
    slot_duration_minutes: int,
) -> Tuple[Decimal, PricingRule]:
    """
    Calculates the price for a discrete slot based on physical start time localized to tz.
    Selects the winning rule via deterministic tie-breaking and computes slot price:
        (price_per_hour * slot_duration_minutes) / 60
    quantized to 2 decimal places with ROUND_HALF_UP.
    """
    slot_local_dt = slot_start_utc.astimezone(tz)
    matching_rules = [r for r in rules if matches_rule(r, slot_local_dt)]

    if not matching_rules:
        raise ValidationException("Resource has no active pricing rule configured for the requested date and time.")

    winning_rule = max(matching_rules, key=rule_sort_key)
    raw_price = (winning_rule.price_per_hour * Decimal(slot_duration_minutes)) / Decimal(60)
    slot_price = raw_price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return slot_price, winning_rule


# ==============================================================================
# Pricing Rule CRUD Operations (Owner/Admin)
# ==============================================================================

async def create_pricing_rule(
    db: AsyncSession,
    resource_id: uuid.UUID,
    data: PricingRuleCreate,
) -> PricingRule:
    """Creates a new pricing rule under a resource."""
    rule = PricingRule(
        resource_id=resource_id,
        **data.model_dump(),
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return rule


async def list_pricing_rules(
    db: AsyncSession,
    resource_id: uuid.UUID,
) -> List[PricingRule]:
    """Lists all pricing rules configured for a resource."""
    stmt = (
        select(PricingRule)
        .where(PricingRule.resource_id == resource_id)
        .order_by(PricingRule.priority.desc(), PricingRule.updated_at.desc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def get_pricing_rule(
    db: AsyncSession,
    resource_id: uuid.UUID,
    rule_id: uuid.UUID,
) -> PricingRule:
    """Fetches a specific pricing rule by its ID and resource ID."""
    stmt = select(PricingRule).where(
        PricingRule.id == rule_id,
        PricingRule.resource_id == resource_id,
    )
    rule = (await db.execute(stmt)).scalar_one_or_none()
    if not rule:
        raise EntityNotFoundException("PricingRule", rule_id)
    return rule


async def update_pricing_rule(
    db: AsyncSession,
    rule: PricingRule,
    data: PricingRuleUpdate,
) -> PricingRule:
    """Updates an existing pricing rule."""
    update_data = data.model_dump(exclude_unset=True)
    for field, val in update_data.items():
        setattr(rule, field, val)

    await db.commit()
    await db.refresh(rule)
    return rule


async def delete_pricing_rule(
    db: AsyncSession,
    rule: PricingRule,
) -> None:
    """Deletes a pricing rule."""
    await db.delete(rule)
    await db.commit()

