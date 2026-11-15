"""
OperatingHours Pydantic v2 schemas adhering to RESERVA v2.11 Section 7.4.
"""
import uuid
from datetime import datetime, time
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator


class OperatingHoursEntry(BaseModel):
    day_of_week: int = Field(..., ge=0, le=6)
    is_closed: bool = False
    is_24_hours: bool = False
    open_time: Optional[time] = None
    close_time: Optional[time] = None

    @model_validator(mode="after")
    def validate_mode_integrity(self) -> "OperatingHoursEntry":
        # Rule 1: Conflicting mode flags are strictly prohibited
        if self.is_closed and self.is_24_hours:
            raise ValueError("Operating hours cannot be both closed and 24 hours.")

        # Rule 2: Mode 1 - Closed all day requires times to be NULL
        if self.is_closed:
            if self.open_time is not None or self.close_time is not None:
                raise ValueError("open_time and close_time must be null when is_closed is true.")
            return self

        # Rule 3: Mode 2 - 24-Hour continuous operation requires times to be NULL
        if self.is_24_hours:
            if self.open_time is not None or self.close_time is not None:
                raise ValueError("open_time and close_time must be null when is_24_hours is true.")
            return self

        # Rule 4: Mode 3 & 4 - Open schedules require both open_time and close_time
        if self.open_time is None or self.close_time is None:
            raise ValueError("Both open_time and close_time must be provided when the facility is open.")

        # Rule 5: Zero-duration schedule prohibition
        if self.open_time == self.close_time:
            raise ValueError(
                "open_time and close_time cannot be equal (zero-duration window prohibited)."
            )

        return self


class OperatingHoursUpdate(BaseModel):
    hours: List[OperatingHoursEntry] = Field(..., min_length=7, max_length=7)

    @model_validator(mode="after")
    def validate_full_week(self) -> "OperatingHoursUpdate":
        days_present = [entry.day_of_week for entry in self.hours]
        if sorted(days_present) != list(range(7)):
            raise ValueError(
                "Operating hours update must contain exactly 7 distinct days (0 for Monday through 6 for Sunday)."
            )
        return self


class OperatingHoursResponse(BaseModel):
    id: uuid.UUID
    facility_id: uuid.UUID
    day_of_week: int
    is_closed: bool
    is_24_hours: bool
    open_time: Optional[time] = None
    close_time: Optional[time] = None
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

