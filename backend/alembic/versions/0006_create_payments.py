"""create payments and payment_events tables, enums, and indexes

Revision ID: 0006_create_payments
Revises: 0005_create_bookings
Create Date: 2026-11-15
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0006_create_payments"
down_revision: Union[str, None] = "0005_create_bookings"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create baseline payment_status enum (pending, succeeded, failed)
    payment_status_enum = postgresql.ENUM(
        "pending",
        "succeeded",
        "failed",
        name="payment_status",
        create_type=False,
    )
    payment_status_enum.create(op.get_bind(), checkfirst=True)

    # 2. Create authoritative webhook_event_status enum (8 states)
    webhook_status_enum = postgresql.ENUM(
        "received",
        "claimed",
        "processing",
        "processed",
        "failed_retryable",
        "unresolved",
        "dead_letter",
        "invalid_payload",
        name="webhook_event_status",
        create_type=False,
    )
    webhook_status_enum.create(op.get_bind(), checkfirst=True)

    # 3. Create payments table (strict 1-to-1 cardinality with bookings)
    op.create_table(
        "payments",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "booking_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("bookings.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "amount",
            sa.Numeric(precision=10, scale=2),
            nullable=False,
        ),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default="USD",
            nullable=False,
        ),
        sa.Column(
            "status",
            payment_status_enum,
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "idempotency_key",
            sa.String(length=255),
            nullable=False,
        ),
        sa.Column(
            "mock_provider_ref",
            sa.String(length=255),
            nullable=True,
        ),
        sa.Column(
            "processed_at",
            sa.DateTime(timezone=True),
            nullable=True,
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
        sa.UniqueConstraint("booking_id", name="uq_payments_booking_id"),
        sa.UniqueConstraint("idempotency_key", name="uq_payments_idempotency_key"),
    )

    # 4. Create payment_events table with cryptographic lease fencing and collision detection
    op.create_table(
        "payment_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "payment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payments.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "provider_event_id",
            sa.String(length=255),
            nullable=False,
        ),
        sa.Column(
            "event_type",
            sa.String(length=100),
            nullable=False,
        ),
        sa.Column(
            "status",
            webhook_status_enum,
            server_default="received",
            nullable=False,
        ),
        sa.Column(
            "lease_token",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "dependency_reference",
            sa.String(length=255),
            nullable=True,
        ),
        sa.Column(
            "processing_lease_until",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "attempts",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "max_attempts",
            sa.Integer(),
            server_default="5",
            nullable=False,
        ),
        sa.Column(
            "next_retry_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "error_message",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "payload_hash",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "claimed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "processed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "last_attempt_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.UniqueConstraint("provider_event_id", name="uq_payment_events_provider_event_id"),
    )

    # 5. Create Indexes
    op.create_index("idx_payments_booking_id", "payments", ["booking_id"], unique=False)
    op.create_index("idx_payments_status", "payments", ["status"], unique=False)

    op.create_index("idx_payment_events_status", "payment_events", ["status"], unique=False)
    op.create_index(
        "idx_payment_events_reconciliation",
        "payment_events",
        ["status", "attempts", "processing_lease_until", "next_retry_at"],
        unique=False,
    )
    op.create_index("idx_payment_events_payment_id", "payment_events", ["payment_id"], unique=False)


def downgrade() -> None:
    # 1. Drop Indexes on payment_events
    op.drop_index("idx_payment_events_payment_id", table_name="payment_events")
    op.drop_index("idx_payment_events_reconciliation", table_name="payment_events")
    op.drop_index("idx_payment_events_status", table_name="payment_events")

    # 2. Drop payment_events table
    op.drop_table("payment_events")

    # 3. Drop Indexes on payments
    op.drop_index("idx_payments_status", table_name="payments")
    op.drop_index("idx_payments_booking_id", table_name="payments")

    # 4. Drop payments table
    op.drop_table("payments")

    # 5. Drop ENUM types
    webhook_status_enum = postgresql.ENUM(name="webhook_event_status")
    webhook_status_enum.drop(op.get_bind(), checkfirst=True)

    payment_status_enum = postgresql.ENUM(name="payment_status")
    payment_status_enum.drop(op.get_bind(), checkfirst=True)
