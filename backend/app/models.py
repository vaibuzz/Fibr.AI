"""
Step 3: SQLAlchemy ORM Models
==============================
Defines all 3 database tables as Python classes.

Spec deviations (both intentional, both documented in DECISIONS.md):
  D1 — Event.idempotency_key added to prevent duplicate processing
  D2 — DeliveryAttempt uses single-row design with attempt_count
       (spec uses multi-row with attempt_number)
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import UUID
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Subscription(Base):
    """A client's registration to receive webhook events at a URL."""

    __tablename__ = "subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    client_name: Mapped[str] = mapped_column(String(255), nullable=False)
    target_url: Mapped[str] = mapped_column(Text, nullable=False)
    secret: Mapped[str | None] = mapped_column(String(255), nullable=True)
    event_filter: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    delivery_attempts: Mapped[list["DeliveryAttempt"]] = relationship(
        "DeliveryAttempt", back_populates="subscription"
    )


class Event(Base):
    """An inbound event from fibr.ai's personalization engine."""

    __tablename__ = "events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # D1: UNIQUE constraint enables ON CONFLICT dedup in ingest.py
    idempotency_key: Mapped[str | None] = mapped_column(
        String(255), unique=True, nullable=True, index=True
    )
    event_type: Mapped[str] = mapped_column(String(255), nullable=False)
    # JSONB: stored as binary in Postgres, supports indexing on nested fields
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    delivery_attempts: Mapped[list["DeliveryAttempt"]] = relationship(
        "DeliveryAttempt", back_populates="event"
    )


class DeliveryAttempt(Base):
    """
    Tracks the delivery state for one event → subscription pair.

    D2: Single row per (event_id, subscription_id).
    Worker increments attempt_count and updates last_response_* on each try.
    UNIQUE constraint on (event_id, subscription_id) enforces the single-row rule
    and provides natural dedup protection.
    """

    __tablename__ = "delivery_attempts"
    __table_args__ = (
        UniqueConstraint("event_id", "subscription_id", name="uq_event_subscription"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("events.id"), nullable=False
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subscriptions.id"), nullable=False
    )
    # pending → success / failed / dead
    status: Mapped[str] = mapped_column(
        String(50), default="pending", server_default="pending", nullable=False
    )
    # D2: running total of delivery attempts made; replaces spec's attempt_number
    attempt_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    last_response_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_response_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    last_attempted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    event: Mapped["Event"] = relationship("Event", back_populates="delivery_attempts")
    subscription: Mapped["Subscription"] = relationship(
        "Subscription", back_populates="delivery_attempts"
    )
