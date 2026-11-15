"""
PricingRule ORM Model adhering to RESERVA v2.11 Section 7.6.
"""
import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import TYPE_CHECKING, List, Optional
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Time,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base

if TYPE_CHECKING:
    from app.models.resource import Resource


class PricingRule(Base):
    __tablename__ = "pricing_rules"

    __table_args__ = (
        CheckConstraint(
            "price_per_hour > 0",
            name="chk_pricing_rules_price",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("resources.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    price_per_hour: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )
    valid_from: Mapped[Optional[date]] = mapped_column(nullable=True)
    valid_until: Mapped[Optional[date]] = mapped_column(nullable=True)
    applies_to_days: Mapped[Optional[List[int]]] = mapped_column(
        ARRAY(SmallInteger),
        nullable=True,
    )
    start_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    end_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    priority: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relational mappings
    resource: Mapped["Resource"] = relationship("Resource", back_populates="pricing_rules")

