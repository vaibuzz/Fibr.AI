"""
Step 4: Pydantic v2 Request / Response Schemas
===============================================
All API input validation and output shapes live here.
Route functions type-hint with these → FastAPI auto-generates /docs.

Key patterns:
  ConfigDict(from_attributes=True) — lets Pydantic read from ORM model attributes
  Field(...) — marks a field as required (no default)
  Field(default=None) — optional field
"""

import uuid
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


# ── Subscriptions ──────────────────────────────────────────────────────────


class SubscriptionCreate(BaseModel):
    """POST /api/subscriptions — request body."""

    client_name: str = Field(..., min_length=1, max_length=255)
    target_url: str = Field(..., min_length=1)
    secret: Optional[str] = Field(default=None, max_length=255)
    event_filter: str = Field(..., min_length=1, max_length=255)


class SubscriptionResponse(BaseModel):
    """
    Response for all subscription endpoints.
    secret is deliberately absent — never returned to callers.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    client_name: str
    target_url: str
    event_filter: str
    is_active: bool
    created_at: datetime


# ── Events ────────────────────────────────────────────────────────────────


class EventIngest(BaseModel):
    """POST /api/ingest — request body."""

    event_type: str = Field(..., min_length=1, max_length=255)
    payload: dict[str, Any]
    # D1: optional — ingest.py auto-generates a hash key when this is absent
    idempotency_key: Optional[str] = Field(default=None, max_length=255)


class EventIngestResponse(BaseModel):
    """POST /api/ingest — immediate acknowledgement (delivery is async)."""

    status: str           # "queued" | "duplicate"
    event_id: uuid.UUID
    matched_subscriptions: int


class EventResponse(BaseModel):
    """Single event row — used in GET /api/dashboard/events."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_type: str
    payload: dict[str, Any]
    received_at: datetime


# ── Delivery Attempts ─────────────────────────────────────────────────────


class DeliveryAttemptResponse(BaseModel):
    """
    Delivery attempt row for dashboard views.

    event_type and client_name are NOT columns on the delivery_attempts table —
    they come from SQL joins with events and subscriptions tables.
    The dashboard route populates them manually after the joined query.
    They default to None so the schema still works when joins are skipped.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_id: uuid.UUID
    subscription_id: uuid.UUID
    status: str
    attempt_count: int
    last_response_code: Optional[int] = None
    last_response_body: Optional[str] = None
    created_at: datetime
    last_attempted_at: Optional[datetime] = None
    next_retry_at: Optional[datetime] = None
    # Joined from events.event_type and subscriptions.client_name
    event_type: Optional[str] = None
    client_name: Optional[str] = None


# ── Dashboard ─────────────────────────────────────────────────────────────


class DashboardStats(BaseModel):
    """GET /api/dashboard/stats — homepage summary counts."""

    total_subscriptions: int
    total_events_today: int
    successful_deliveries: int
    failed_deliveries: int
    dead_deliveries: int
