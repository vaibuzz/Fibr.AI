"""
Step 7: Event Ingestion Route (updated in Step 10)
===================================================
POST /api/ingest — the critical-path endpoint.

Internal 6-step flow per request:
  1. Resolve / auto-generate idempotency_key (D1)
  2. Duplicate check — return immediately if key already seen
  3. Save Event to DB, flush to get event.id
  4. Query active subscriptions, filter by matches_filter()
  5. Create one DeliveryAttempt per matched subscription, flush for attempt IDs
  6. Enqueue one ARQ job per attempt → worker calls deliver_webhook(attempt_id)
  7. Return {status, event_id, matched_subscriptions}

Step 10 update: uses request.app.state.redis (shared lifespan pool) instead of
creating a new pool per request.
"""

import hashlib
import json

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import DeliveryAttempt, Event, Subscription
from app.schemas import EventIngest, EventIngestResponse
from app.utils import matches_filter

router = APIRouter()


@router.post(
    "/ingest",
    response_model=EventIngestResponse,
    status_code=status.HTTP_200_OK,
)
async def ingest_event(
    body: EventIngest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> EventIngestResponse:
    """
    Receive an event, fan-out to matched active subscriptions, queue delivery jobs.
    Returns immediately — actual HTTP delivery happens async in the ARQ worker.
    """

    # ── 1. Resolve idempotency key ───────────────────────────────────────
    # D1: if caller didn't supply one, auto-generate from event_type + payload hash.
    # Protects against accidental duplicate POSTs even without explicit keys.
    idempotency_key = body.idempotency_key
    if not idempotency_key:
        raw = f"{body.event_type}:{json.dumps(body.payload, sort_keys=True)}"
        idempotency_key = hashlib.sha256(raw.encode()).hexdigest()

    # ── 2. Duplicate check ───────────────────────────────────────────────
    existing_result = await session.execute(
        select(Event).where(Event.idempotency_key == idempotency_key)
    )
    existing_event = existing_result.scalar_one_or_none()
    if existing_event is not None:
        return EventIngestResponse(
            status="duplicate",
            event_id=existing_event.id,
            matched_subscriptions=0,
        )

    # ── 3. Save event ────────────────────────────────────────────────────
    event = Event(
        event_type=body.event_type,
        payload=body.payload,
        idempotency_key=idempotency_key,
    )
    session.add(event)
    await session.flush()   # must flush here — event.id needed for FK below

    # ── 4. Fan-out: find active subscriptions whose filter matches ───────
    subs_result = await session.execute(
        select(Subscription).where(Subscription.is_active == True)  # noqa: E712
    )
    active_subs = subs_result.scalars().all()
    matched_subs = [
        s for s in active_subs
        if matches_filter(body.event_type, s.event_filter)
    ]

    # Event is saved even with 0 matches — idempotency key is recorded
    if not matched_subs:
        return EventIngestResponse(
            status="queued",
            event_id=event.id,
            matched_subscriptions=0,
        )

    # ── 5. Create delivery attempts ──────────────────────────────────────
    # D2: one row per (event_id, subscription_id) — enforced by UNIQUE constraint
    attempts = []
    for sub in matched_subs:
        attempt = DeliveryAttempt(
            event_id=event.id,
            subscription_id=sub.id,
            status="pending",
        )
        session.add(attempt)
        attempts.append(attempt)

    await session.flush()   # must flush here — attempt.id needed for job payload

    # ── 6. Enqueue ARQ jobs ──────────────────────────────────────────────
    # Use the shared pool from app.state.redis (created in main.py lifespan).
    # Worker receives attempt_id as a STRING — it converts back to UUID internally.
    try:
        redis = request.app.state.redis
        for attempt in attempts:
            await redis.enqueue_job("deliver_webhook", str(attempt.id))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Job queue unavailable — delivery not scheduled: {exc}",
        )

    return EventIngestResponse(
        status="queued",
        event_id=event.id,
        matched_subscriptions=len(matched_subs),
    )
