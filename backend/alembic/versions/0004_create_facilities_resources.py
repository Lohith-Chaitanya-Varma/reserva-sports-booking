"""create facilities resources operating_hours blackout_dates pricing_rules

Revision ID: 0004_create_facilities_resources
Revises: 0003_create_refresh_tokens
Create Date: 2026-11-13
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0004_create_facilities_resources"
down_revision: Union[str, None] = "0003_create_refresh_tokens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create facilities table
    op.create_table(
        "facilities",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("slug", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "sport_categories",
            postgresql.ARRAY(sa.String(length=100)),
            nullable=False,
        ),
        sa.Column("address_line", sa.String(length=500), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("country", sa.String(length=100), nullable=True),
        sa.Column("phone", sa.String(length=30), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("timezone", sa.String(length=50), server_default="UTC", nullable=False),
        sa.Column(
            "hold_duration_minutes",
            sa.Integer(),
            server_default="10",
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "hold_duration_minutes >= 5 AND hold_duration_minutes <= 60",
            name="chk_facilities_hold_duration",
        ),
    )
    op.create_index("idx_facilities_owner_id", "facilities", ["owner_id"], unique=False)
    op.create_index(
        "idx_facilities_slug_per_owner", "facilities", ["owner_id", "slug"], unique=True
    )
    op.create_index("idx_facilities_city", "facilities", ["city"], unique=False)

    # 2. Create resources table
    op.create_table(
        "resources",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "facility_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("facilities.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("sport_type", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("capacity", sa.Integer(), nullable=True),
        sa.Column(
            "slot_duration_minutes",
            sa.Integer(),
            server_default="60",
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "capacity IS NULL OR capacity > 0",
            name="chk_resources_capacity",
        ),
        sa.CheckConstraint(
            "slot_duration_minutes > 0",
            name="chk_resources_slot_duration",
        ),
    )
    op.create_index("idx_resources_facility_id", "resources", ["facility_id"], unique=False)

    # 3. Create operating_hours table
    op.create_table(
        "operating_hours",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "facility_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("facilities.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("day_of_week", sa.SmallInteger(), nullable=False),
        sa.Column(
            "is_closed",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "is_24_hours",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("open_time", sa.Time(), nullable=True),
        sa.Column("close_time", sa.Time(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "day_of_week >= 0 AND day_of_week <= 6",
            name="chk_operating_hours_day",
        ),
        sa.CheckConstraint(
            "(is_closed = TRUE AND is_24_hours = FALSE AND open_time IS NULL AND close_time IS NULL) "
            "OR (is_closed = FALSE AND is_24_hours = TRUE AND open_time IS NULL AND close_time IS NULL) "
            "OR (is_closed = FALSE AND is_24_hours = FALSE AND open_time IS NOT NULL AND close_time IS NOT NULL AND open_time != close_time)",
            name="chk_operating_hours_mode",
        ),
    )
    op.create_index(
        "idx_operating_hours_facility_id", "operating_hours", ["facility_id"], unique=False
    )
    op.create_index(
        "idx_operating_hours_facility_day",
        "operating_hours",
        ["facility_id", "day_of_week"],
        unique=True,
    )

    # 4. Create blackout_dates table
    op.create_table(
        "blackout_dates",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "facility_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("facilities.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(length=255), nullable=True),
    )
    op.create_index(
        "idx_blackout_dates_facility_date",
        "blackout_dates",
        ["facility_id", "date"],
        unique=True,
    )

    # 5. Create pricing_rules table
    op.create_table(
        "pricing_rules",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "resource_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("resources.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=True),
        sa.Column("price_per_hour", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column(
            "applies_to_days",
            postgresql.ARRAY(sa.SmallInteger()),
            nullable=True,
        ),
        sa.Column("start_time", sa.Time(), nullable=True),
        sa.Column("end_time", sa.Time(), nullable=True),
        sa.Column("priority", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("price_per_hour > 0", name="chk_pricing_rules_price"),
    )
    op.create_index(
        "idx_pricing_rules_resource_id", "pricing_rules", ["resource_id"], unique=False
    )


def downgrade() -> None:
    # 5. Drop pricing_rules
    op.drop_index("idx_pricing_rules_resource_id", table_name="pricing_rules")
    op.drop_table("pricing_rules")

    # 4. Drop blackout_dates
    op.drop_index("idx_blackout_dates_facility_date", table_name="blackout_dates")
    op.drop_table("blackout_dates")

    # 3. Drop operating_hours
    op.drop_index("idx_operating_hours_facility_day", table_name="operating_hours")
    op.drop_index("idx_operating_hours_facility_id", table_name="operating_hours")
    op.drop_table("operating_hours")

    # 2. Drop resources
    op.drop_index("idx_resources_facility_id", table_name="resources")
    op.drop_table("resources")

    # 1. Drop facilities
    op.drop_index("idx_facilities_city", table_name="facilities")
    op.drop_index("idx_facilities_slug_per_owner", table_name="facilities")
    op.drop_index("idx_facilities_owner_id", table_name="facilities")
    op.drop_table("facilities")

