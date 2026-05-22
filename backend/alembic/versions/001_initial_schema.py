"""initial schema — creates all 3 tables

Revision ID: a1b2c3d4e5f6
Revises:
Create Date: 2026-05-22

Tables created:
  subscriptions      — webhook subscriber registrations
  events             — inbound events from fibr.ai, with idempotency_key (D1)
  delivery_attempts  — single-row per (event, subscription) delivery state (D2)
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

# Alembic revision identifiers
revision = "a1b2c3d4e5f6"
down_revision = None          # first migration — no parent
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Table 1: subscriptions ────────────────────────────────────────────
    op.create_table(
        "subscriptions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("client_name", sa.String(255), nullable=False),
        sa.Column("target_url", sa.Text(), nullable=False),
        sa.Column("secret", sa.String(255), nullable=True),
        sa.Column("event_filter", sa.String(255), nullable=False),
        sa.Column(
            "is_active", sa.Boolean(),
            server_default=sa.text("true"), nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(),
            server_default=sa.text("now()"), nullable=False,
        ),
    )

    # ── Table 2: events ───────────────────────────────────────────────────
    # idempotency_key: UNIQUE + indexed — enables ON CONFLICT dedup (D1)
    # payload: JSONB — binary JSON, supports indexing on nested fields
    op.create_table(
        "events",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("idempotency_key", sa.String(255), nullable=True, unique=True),
        sa.Column("event_type", sa.String(255), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column(
            "received_at", sa.DateTime(),
            server_default=sa.text("now()"), nullable=False,
        ),
    )
    op.create_index(
        "ix_events_idempotency_key",
        "events",
        ["idempotency_key"],
        unique=True,
    )

    # ── Table 3: delivery_attempts ────────────────────────────────────────
    # D2: single row per (event_id, subscription_id) — uq_event_subscription
    # attempt_count: incremented by worker on each delivery attempt
    op.create_table(
        "delivery_attempts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "event_id", UUID(as_uuid=True),
            sa.ForeignKey("events.id"), nullable=False,
        ),
        sa.Column(
            "subscription_id", UUID(as_uuid=True),
            sa.ForeignKey("subscriptions.id"), nullable=False,
        ),
        sa.Column(
            "status", sa.String(50),
            server_default=sa.text("'pending'"), nullable=False,
        ),
        sa.Column(
            "attempt_count", sa.Integer(),
            server_default=sa.text("0"), nullable=False,
        ),
        sa.Column("last_response_code", sa.Integer(), nullable=True),
        sa.Column("last_response_body", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column("last_attempted_at", sa.DateTime(), nullable=True),
        sa.Column("next_retry_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint(
            "event_id", "subscription_id",
            name="uq_event_subscription",
        ),
    )


def downgrade() -> None:
    # Drop in reverse dependency order
    op.drop_table("delivery_attempts")
    op.drop_index("ix_events_idempotency_key", table_name="events")
    op.drop_table("events")
    op.drop_table("subscriptions")
