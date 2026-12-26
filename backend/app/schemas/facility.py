"""
Facility Pydantic v2 schemas adhering to RESERVA v2.11 Section 7.2.
"""
import os
import sys
import uuid
import zoneinfo
from datetime import datetime
from typing import List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

if sys.platform == "win32" and not zoneinfo.TZPATH:
    _pg_tz = r"C:\Program Files\PostgreSQL\18\share\timezone"
    if os.path.isdir(_pg_tz):
        zoneinfo.reset_tzpath([_pg_tz])


class FacilityBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    sport_categories: List[str] = Field(..., min_length=1)
    address_line: Optional[str] = Field(None, max_length=500)
    city: Optional[str] = Field(None, max_length=100)
    country: Optional[str] = Field(None, max_length=100)
    phone: Optional[str] = Field(None, max_length=30)
    email: Optional[EmailStr] = None
    timezone: str = Field("UTC", max_length=50)
    hold_duration_minutes: int = Field(10, ge=5, le=60)

    @field_validator("timezone")
    @classmethod
    def validate_iana_timezone(cls, v: str) -> str:
        try:
            ZoneInfo(v)
            return v
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"'{v}' is not a valid IANA timezone identifier.")

    @field_validator("sport_categories")
    @classmethod
    def normalize_sport_categories(cls, v: List[str]) -> List[str]:
        normalized = []
        for cat in v:
            clean = cat.strip().lower()
            if clean and clean not in normalized:
                normalized.append(clean)
        if not normalized:
            raise ValueError("At least one non-empty sport category is required.")
        return normalized


class FacilityCreate(FacilityBase):
    pass


class FacilityUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    sport_categories: Optional[List[str]] = Field(None, min_length=1)
    address_line: Optional[str] = Field(None, max_length=500)
    city: Optional[str] = Field(None, max_length=100)
    country: Optional[str] = Field(None, max_length=100)
    phone: Optional[str] = Field(None, max_length=30)
    email: Optional[EmailStr] = None
    timezone: Optional[str] = Field(None, max_length=50)
    hold_duration_minutes: Optional[int] = Field(None, ge=5, le=60)
    is_active: Optional[bool] = None

    @field_validator("is_active")
    @classmethod
    def validate_is_active_not_null(cls, v: Optional[bool]) -> Optional[bool]:
        if v is None:
            raise ValueError("is_active cannot be null.")
        return v

    @field_validator("timezone")
    @classmethod
    def validate_iana_timezone(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            try:
                ZoneInfo(v)
            except (ZoneInfoNotFoundError, ValueError):
                raise ValueError(f"'{v}' is not a valid IANA timezone identifier.")
        return v

    @field_validator("sport_categories")
    @classmethod
    def normalize_sport_categories(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return None
        normalized = []
        for cat in v:
            clean = cat.strip().lower()
            if clean and clean not in normalized:
                normalized.append(clean)
        if not normalized:
            raise ValueError("At least one non-empty sport category is required.")
        return normalized


class FacilityResponse(BaseModel):
    id: uuid.UUID
    owner_id: uuid.UUID
    name: str
    slug: str
    description: Optional[str] = None
    sport_categories: List[str]
    address_line: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    timezone: str
    hold_duration_minutes: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FacilityListResponse(BaseModel):
    items: List[FacilityResponse]
    total: int
    page: int
    limit: int
    pages: int
