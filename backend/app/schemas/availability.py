"""
Availability Pydantic v2 schemas adhering to RESERVA v2.11 Section 10 and 11.
"""
import datetime as _dt
from typing import List
from pydantic import BaseModel, ConfigDict, Field


class SlotResponse(BaseModel):
    start: str = Field(..., description="UTC slot start time in ISO 8601 format (e.g. 2025-01-15T04:30:00Z)")
    end: str = Field(..., description="UTC slot end time in ISO 8601 format")
    start_local: str = Field(..., description="Facility-local slot start time in ISO 8601 format with timezone offset")
    end_local: str = Field(..., description="Facility-local slot end time in ISO 8601 format with timezone offset")
    price: str = Field(..., description="Calculated slot price formatted as string decimal")
    currency: str = Field("USD", description="Currency code")

    model_config = ConfigDict(from_attributes=True)


class AvailabilityResponse(BaseModel):
    facility_timezone: str = Field(..., description="IANA timezone of the parent facility")
    date: _dt.date = Field(..., description="Target facility-local calendar date")
    slots: List[SlotResponse] = Field(default_factory=list, description="List of available bookable slots")

    model_config = ConfigDict(from_attributes=True)
