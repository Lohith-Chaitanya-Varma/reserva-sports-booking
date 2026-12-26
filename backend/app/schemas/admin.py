"""
Admin Governance & User Pseudonymization Pydantic v2 schemas adhering to
RESERVA v2.11 Sections 7.1.1, 10 and M5 Phase 4 Plan v2.3.
"""
from datetime import datetime
from typing import List, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import UserRole
from app.schemas.auth import UserResponse
from app.schemas.facility import FacilityResponse


class AdminPaginationParams(BaseModel):
    """Reusable pagination parameters enforcing NFR-05 bounds."""

    model_config = ConfigDict(extra="forbid")

    page: int = Field(default=1, ge=1, description="1-based page number.")
    limit: int = Field(default=20, ge=1, le=100, description="Items per page (1 to 100).")

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.limit


class AdminUserFilterParams(AdminPaginationParams):
    """Query filter and pagination parameters for GET /api/v1/admin/users."""

    role: Optional[UserRole] = None
    is_active: Optional[bool] = None
    search: Optional[str] = Field(
        default=None,
        max_length=100,
        description="Case-insensitive substring search across email and full_name.",
    )

    @field_validator("search")
    @classmethod
    def normalize_search(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned if cleaned else None


class AdminFacilityFilterParams(AdminPaginationParams):
    """Query filter and pagination parameters for GET /api/v1/admin/facilities."""

    is_active: Optional[bool] = None


class AdminUserListResponse(BaseModel):
    """Paginated administrative list of registered users (excludes hashed_password)."""

    items: List[UserResponse]
    total: int = Field(..., ge=0)
    page: int = Field(..., ge=1)
    limit: int = Field(..., ge=1, le=100)
    pages: int = Field(..., ge=1)


class AdminUserStatusUpdateRequest(BaseModel):
    """Strict request schema for PATCH /api/v1/admin/users/{id} (is_active toggle only)."""

    model_config = ConfigDict(extra="forbid")

    is_active: bool


class AdminUserEraseResponse(BaseModel):
    """
    Response schema for dedicated POST /api/v1/admin/users/{id}/erase.
    Reflects in-place PII minimization and pseudonymization (not complete anonymization,
    as the immutable user UUID and relational business ledgers are preserved).
    """

    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    tokens_revoked_count: int = Field(..., ge=0)
    notes_scrubbed_count: int = Field(..., ge=0)
    cancellation_reasons_scrubbed_count: int = Field(..., ge=0)
    pseudonymized_at: datetime


class AdminFacilityResponse(FacilityResponse):
    """Facility governance response enriched with owner email for cross-tenant auditing."""

    owner_email: str

    @classmethod
    def from_orm_with_owner(cls, facility, owner_email: str) -> "AdminFacilityResponse":
        """Construct governance facility response from Facility ORM model and owner email."""
        base_data = FacilityResponse.model_validate(facility).model_dump()
        return cls(**base_data, owner_email=owner_email)


class AdminFacilityListResponse(BaseModel):
    """Paginated cross-tenant facility governance list."""

    items: List[AdminFacilityResponse]
    total: int = Field(..., ge=0)
    page: int = Field(..., ge=1)
    limit: int = Field(..., ge=1, le=100)
    pages: int = Field(..., ge=1)
