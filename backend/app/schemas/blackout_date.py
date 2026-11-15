"""
BlackoutDate Pydantic v2 schemas adhering to RESERVA v2.11 Section 7.5.
"""
import uuid
from datetime import date
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class BlackoutDateCreate(BaseModel):
    date: date
    reason: Optional[str] = Field(None, max_length=255)


class BlackoutDateResponse(BaseModel):
    id: uuid.UUID
    facility_id: uuid.UUID
    date: date
    reason: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

