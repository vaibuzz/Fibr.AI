"""
Step 8: Dashboard Route
========================
Read-only + retry endpoints that power the React dashboard frontend.

Endpoints:
  GET  /api/dashboard/stats                    → Homepage summary counts
  GET  /api/dashboard/events                   → Recent 50 events, newest first
  GET  /api/dashboard/events/{id}/attempts     → All attempts for one event (joined)
  GET  /api/dashboard/attempts?status=         → Attempts filtered by status (joined)
  POST /api/dashboard/attempts/{id}/retry      → Manual retry (reset + re-enqueue)

Join pattern: DeliveryAttemptResponse needs event_type + client_name which don't
exist on the ORM model — every attempt query does a 3-table join and constructs
the response via _build_attempt_response(), not model_validate() alone.
"""

import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import DeliveryAttempt, Event, Subscription
from app.schemas import DashboardStats, DeliveryAttemptResponse, EventResponse

router = APIRouter()


def _build_attempt_response(
    attempt: DeliveryAttempt,
    event_type: str,
    client_name: str,
) -> DeliveryAttemptResponse:
    """
    Builds DeliveryAttemptResponse from a joined query row.
    model_validate(attempt) alone returns event_type=None, client_name=None
    because those columns don't exist on DeliveryAttempt — they come from joins.
    """
    return DeliveryAttemptResponse(
        id=attempt.id,
        event_id=attempt.event_id,
        subscription_id=attempt.subscription_id,
        status=attempt.status,
        attempt_count=attempt.attempt_count,
        last_response_code=attempt.last_response_code,
        last_response_body=attempt.last_response_body,
        created_at=attempt.created_at,
        last_attempted_at=attempt.last_attempted_at,
        next_retry_at=attempt.next_retry_at,
        event_type=event_type,
        client_name=client_name,
    )


# ── Stats ──────────────────────────────────────────────────────────────────

@router.get("/stats", response_model=DashboardStats)
async def get_stats(
    session: AsyncSession = Depends(get_session),
) -> DashboardStats:
    """Homepage summary counts — 5 scalar DB queries."""
    start_of_day = datetime.utcnow().replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    total_subscriptions = await session.scalar(
        select(func.count(Subscription.id)).where(
            Subscription.is_active == True  # noqa: E712
        )
    )
    total_events_today = await session.scalar(
        select(func.count(Event.id)).where(Event.received_at >= start_of_day)
    )
    successful_deliveries = await session.scalar(
        select(func.count(DeliveryAttempt.id)).where(
            DeliveryAttempt.status == "success"
        )
    )
    failed_deliveries = await session.scalar(
        select(func.count(DeliveryAttempt.id)).where(
            DeliveryAttempt.status == "failed"
        )
    )
    dead_deliveries = await session.scalar(
        select(func.count(DeliveryAttempt.id)).where(
            DeliveryAttempt.status == "dead"
        )
    )

    return DashboardStats(
        total_subscriptions=total_subscriptions or 0,
        total_events_today=total_events_today or 0,
        successful_deliveries=successful_deliveries or 0,
        failed_deliveries=failed_deliveries or 0,
        dead_deliveries=dead_deliveries or 0,
    )


# ── Events ─────────────────────────────────────────────────────────────────

@router.get("/events", response_model=list[EventResponse])
async def list_events(
    session: AsyncSession = Depends(get_session),
) -> list[EventResponse]:
    """Recent 50 events, newest first."""
    result = await session.execute(
        select(Event).order_by(Event.received_at.desc()).limit(50)
    )
    return [EventResponse.model_validate(e) for e in result.scalars().all()]


@router.get("/events/{event_id}/attempts", response_model=list[DeliveryAttemptResponse])
async def get_event_attempts(
    event_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> list[DeliveryAttemptResponse]:
    """All delivery attempts for one event — 3-table join, newest first."""
    event = await session.get(Event, event_id)
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event {event_id} not found",
        )

    result = await session.execute(
        select(DeliveryAttempt, Event.event_type, Subscription.client_name)
        .join(Event, DeliveryAttempt.event_id == Event.id)
        .join(Subscription, DeliveryAttempt.subscription_id == Subscription.id)
        .where(DeliveryAttempt.event_id == event_id)
        .order_by(DeliveryAttempt.created_at.desc())
    )
    return [
        _build_attempt_response(attempt, event_type, client_name)
        for attempt, event_type, client_name in result.all()
    ]


# ── Delivery Attempts ──────────────────────────────────────────────────────

@router.get("/attempts", response_model=list[DeliveryAttemptResponse])
async def list_attempts(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    session: AsyncSession = Depends(get_session),
) -> list[DeliveryAttemptResponse]:
    """
    Recent 50 delivery attempts — 3-table join.
    Optional ?status=pending|success|failed|dead filter.
    """
    query = (
        select(DeliveryAttempt, Event.event_type, Subscription.client_name)
        .join(Event, DeliveryAttempt.event_id == Event.id)
        .join(Subscription, DeliveryAttempt.subscription_id == Subscription.id)
        .order_by(DeliveryAttempt.created_at.desc())
        .limit(50)
    )
    if status_filter:
        query = query.where(DeliveryAttempt.status == status_filter)

    result = await session.execute(query)
    return [
        _build_attempt_response(attempt, event_type, client_name)
        for attempt, event_type, client_name in result.all()
    ]


# ── Manual Retry ───────────────────────────────────────────────────────────

@router.post("/attempts/{attempt_id}/retry", status_code=status.HTTP_200_OK)
async def retry_attempt(
    attempt_id: uuid.UUID,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Manually retry a failed or dead delivery attempt.
    Resets attempt_count=0 (full 5-retry cycle restarts) and re-enqueues the job.
    Only accepted for status='failed' or status='dead'.
    """
    attempt = await session.get(DeliveryAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"DeliveryAttempt {attempt_id} not found",
        )
    if attempt.status not in ("failed", "dead"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Cannot retry attempt with status='{attempt.status}'. "
                "Only 'failed' or 'dead' attempts can be retried."
            ),
        )

    # Reset — full retry cycle starts fresh
    attempt.status = "pending"
    attempt.attempt_count = 0
    attempt.next_retry_at = None
    await session.flush()

    # Re-enqueue using the shared pool from app.state.redis (main.py lifespan)
    try:
        redis = request.app.state.redis
        await redis.enqueue_job("deliver_webhook", str(attempt_id))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Job queue unavailable — retry not scheduled: {exc}",
        )

    return {"status": "retrying", "attempt_id": str(attempt_id)}
