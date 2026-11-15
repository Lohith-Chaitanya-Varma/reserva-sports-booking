"""
Facility ORM Model adhering to RESERVA v2.11 Section 7.2.
"""
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, List, Optional
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.resource import Resource
    from app.models.operating_hours import OperatingHours
    from app.models.blackout_date import BlackoutDate


class Facility(Base):
    __tablename__ = "facilities"

    __table_args__ = (
        CheckConstraint(
            "hold_duration_minutes >= 5 AND hold_duration_minutes <= 60",
            name="chk_facilities_hold_duration",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sport_categories: Mapped[List[str]] = mapped_column(
        ARRAY(String(100)),
        nullable=False,
    )
    address_line: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    country: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    timezone: Mapped[str] = mapped_column(String(50), nullable=False, default="UTC")
    hold_duration_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=10,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relational mappings (passive_deletes=True ensures SQLAlchemy never issues cascade deletes)
    owner: Mapped["User"] = relationship("User", back_populates="facilities")
    resources: Mapped[List["Resource"]] = relationship(
        "Resource",
        back_populates="facility",
        passive_deletes=True,
    )
    operating_hours: Mapped[List["OperatingHours"]] = relationship(
        "OperatingHours",
        back_populates="facility",
        passive_deletes=True,
    )
    blackout_dates: Mapped[List["BlackoutDate"]] = relationship(
        "BlackoutDate",
        back_populates="facility",
        passive_deletes=True,
    )

