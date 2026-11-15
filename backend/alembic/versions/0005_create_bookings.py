"""create bookings, idempotency_registry, and exclusion constraint

Revision ID: 0005_create_bookings
Revises: 0004_create_facilities_resources
Create Date: 2026-11-14
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0005_create_bookings"
down_revision: Union[str, None] = "0004_create_facilities_resources"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create PostgreSQL ENUMs
    booking_status_enum = postgresql.ENUM(
        "pending_hold",
        "pending_payment",
        "confirmed",
        "expired",
        "payment_failed",
        "cancelled",
        name="booking_status",
        create_type=False,
    )
    booking_status_enum.create(op.get_bind(), checkfirst=True)

    idempotency_status_enum = postgresql.ENUM(
        "active",
        "archived",
        name="idempotency_status",
        create_type=False,
    )
    idempotency_status_enum.create(op.get_bind(), checkfirst=True)

    # 2. Create idempotency_registry table (booking_id foreign key added after bookings creation)
    op.create_table(
        "idempotency_registry",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("booking_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "status",
            idempotency_status_enum,
            server_default="active",
            nullable=False,
        ),
        sa.Column("response_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("customer_id", "idempotency_key", name="uq_idempotency_registry_customer_key"),
    )

    # 3. Create bookings table
    op.create_table(
        "bookings",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "resource_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("resources.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "time_range",
            postgresql.TSTZRANGE(),
            nullable=False,
        ),
        sa.Column(
            "status",
            booking_status_enum,
            server_default="pending_hold",
            nullable=False,
        ),
        sa.Column("total_price", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancellation_reason", sa.Text(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    # 4. Link Foreign Key from idempotency_registry.booking_id to bookings.id
    op.create_foreign_key(
        "fk_idempotency_registry_booking_id",
        "idempotency_registry",
        "bookings",
        ["booking_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    # 5. Create B-Tree & Partial Indexes
    op.create_index("idx_bookings_customer_id", "bookings", ["customer_id"], unique=False)
    op.create_index("idx_bookings_resource_id", "bookings", ["resource_id"], unique=False)
    op.create_index("idx_bookings_status", "bookings", ["status"], unique=False)
    op.create_index(
        "idx_bookings_expires_at",
        "bookings",
        ["expires_at"],
        unique=False,
        postgresql_where=sa.text("status = 'pending_hold'"),
    )
    op.create_index("idx_idempotency_registry_booking_id", "idempotency_registry", ["booking_id"], unique=False)

    # 6. Add PostgreSQL GiST Exclusion Constraint
    op.execute("""
    ALTER TABLE bookings ADD CONSTRAINT no_overlapping_active_bookings
      EXCLUDE USING GIST (
        resource_id WITH =,
        time_range  WITH &&
      )
      WHERE (status IN ('pending_hold', 'pending_payment', 'confirmed'));
    """)


def downgrade() -> None:
    # 1. Drop GiST Exclusion Constraint
    op.execute("ALTER TABLE bookings DROP CONSTRAINT IF EXISTS no_overlapping_active_bookings;")

    # 2. Drop Foreign Key on idempotency_registry.booking_id
    op.drop_constraint("fk_idempotency_registry_booking_id", "idempotency_registry", type_="foreignkey")

    # 3. Drop Indexes
    op.drop_index("idx_idempotency_registry_booking_id", table_name="idempotency_registry")
    op.drop_index("idx_bookings_expires_at", table_name="bookings")
    op.drop_index("idx_bookings_status", table_name="bookings")
    op.drop_index("idx_bookings_resource_id", table_name="bookings")
    op.drop_index("idx_bookings_customer_id", table_name="bookings")

    # 4. Drop bookings table
    op.drop_table("bookings")

    # 5. Drop idempotency_registry table
    op.drop_table("idempotency_registry")

    # 6. Drop ENUM types
    idempotency_status_enum = postgresql.ENUM(name="idempotency_status")
    idempotency_status_enum.drop(op.get_bind(), checkfirst=True)

    booking_status_enum = postgresql.ENUM(name="booking_status")
    booking_status_enum.drop(op.get_bind(), checkfirst=True)

