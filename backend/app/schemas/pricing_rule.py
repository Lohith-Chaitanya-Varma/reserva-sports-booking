"""
PricingRule Pydantic v2 schemas adhering to RESERVA v2.11 Section 7.6.
"""
import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator


class PricingRuleBase(BaseModel):
    name: Optional[str] = Field(None, max_length=100)
    price_per_hour: Decimal = Field(..., gt=0, decimal_places=2)
    valid_from: Optional[date] = None
    valid_until: Optional[date] = None
    applies_to_days: Optional[List[int]] = None
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    priority: int = Field(0, ge=0)

    @model_validator(mode="after")
    def validate_pricing_rule(self) -> "PricingRuleBase":
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            raise ValueError("valid_until cannot be earlier than valid_from.")

        if self.applies_to_days is not None:
            if not self.applies_to_days:
                raise ValueError("applies_to_days cannot be empty if specified.")
            for day in self.applies_to_days:
                if day < 0 or day > 6:
                    raise ValueError(f"Invalid day_of_week '{day}'. Must be between 0 (Monday) and 6 (Sunday).")

        # Either both times are provided or neither
        if (self.start_time is None) != (self.end_time is None):
            raise ValueError("Both start_time and end_time must be provided together, or both omitted.")

        return self


class PricingRuleCreate(PricingRuleBase):
    pass


class PricingRuleUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=100)
    price_per_hour: Optional[Decimal] = Field(None, gt=0, decimal_places=2)
    valid_from: Optional[date] = None
    valid_until: Optional[date] = None
    applies_to_days: Optional[List[int]] = None
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    priority: Optional[int] = Field(None, ge=0)

    @model_validator(mode="after")
    def validate_pricing_rule_update(self) -> "PricingRuleUpdate":
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            raise ValueError("valid_until cannot be earlier than valid_from.")

        if self.applies_to_days is not None:
            if not self.applies_to_days:
                raise ValueError("applies_to_days cannot be empty if specified.")
            for day in self.applies_to_days:
                if day < 0 or day > 6:
                    raise ValueError(f"Invalid day_of_week '{day}'. Must be between 0 and 6.")

        return self


class PricingRuleResponse(BaseModel):
    id: uuid.UUID
    resource_id: uuid.UUID
    name: Optional[str] = None
    price_per_hour: Decimal
    valid_from: Optional[date] = None
    valid_until: Optional[date] = None
    applies_to_days: Optional[List[int]] = None
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    priority: int
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

