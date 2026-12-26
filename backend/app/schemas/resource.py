"""
Resource Pydantic v2 schemas adhering to RESERVA v2.11 Section 7.3.
"""
import uuid
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ResourceBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    sport_type: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    capacity: Optional[int] = Field(None, gt=0)
    slot_duration_minutes: int = Field(60, gt=0)


class ResourceCreate(ResourceBase):
    pass


class ResourceUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    sport_type: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    capacity: Optional[int] = Field(None, gt=0)
    slot_duration_minutes: Optional[int] = Field(None, gt=0)
    is_active: Optional[bool] = None

    @field_validator("is_active")
    @classmethod
    def validate_is_active_not_null(cls, v: Optional[bool]) -> Optional[bool]:
        if v is None:
            raise ValueError("is_active cannot be null.")
        return v


class ResourceResponse(BaseModel):
    id: uuid.UUID
    facility_id: uuid.UUID
    name: str
    sport_type: str
    description: Optional[str] = None
    capacity: Optional[int] = None
    slot_duration_minutes: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

