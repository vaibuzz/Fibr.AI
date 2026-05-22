"""
Step 9: ARQ Async Worker
=========================
Picks up delivery jobs from Redis and makes HTTP calls to subscriber URLs.

Start command (used in docker-compose worker service):
    python -m arq app.worker.WorkerSettings

Design decisions implemented:
  D3: 4xx responses → dead (no retry), EXCEPT 429 → retry
  D4: ±20% jitter on retry delays via get_retry_delay()
  Race condition: SELECT FOR UPDATE SKIP LOCKED prevents double delivery
  attempt_count is incremented BEFORE delivery (not after)
  attempt_id arrives from ARQ as a STRING — converted to UUID before DB lookup
"""

import logging
from datetime import datetime, timedelta
from uuid import UUID

import httpx
from arq.connections import RedisSettings
from sqlalchemy import select

from app.config import get_settings
from app.database import AsyncSessionMaker
from app.models import DeliveryAttempt, Event, Subscription
from app.utils import get_retry_delay, sign_payload

logger = logging.getLogger(__name__)
_settings = get_settings()

# Truncate stored response body to avoid filling the DB with large payloads
MAX_RESPONSE_BODY_LEN = 1000


async def deliver_webhook(ctx: dict, attempt_id: str) -> None:
    """
    ARQ job function — one call per DeliveryAttempt row.

    ctx['redis'] — the ARQ pool, used to re-enqueue retries with _defer_by
    attempt_id   — UUID as string (enqueued by ingest.py / dashboard retry)
    """
    async with AsyncSessionMaker() as session:

        # ── 1. Load attempt with row-level lock ──────────────────────────
        # with_for_update(skip_locked=True): if another worker already locked
        # this row (e.g., duplicate job on restart), skip it instead of waiting.
        result = await session.execute(
            select(DeliveryAttempt)
            .where(DeliveryAttempt.id == UUID(attempt_id))
            .with_for_update(skip_locked=True)
        )
        attempt = result.scalar_one_or_none()
        if attempt is None:
            # Row locked by another worker, or deleted — exit cleanly
            return

        # ── 2. Load related rows ─────────────────────────────────────────
        subscription = await session.get(Subscription, attempt.subscription_id)
        event = await session.get(Event, attempt.event_id)

        if subscription is None or event is None:
            attempt.status = "dead"
            attempt.last_response_body = "Orphaned: subscription or event no longer exists"
            await session.commit()
            return

        # ── 3. Build outgoing headers ────────────────────────────────────
        headers: dict[str, str] = {
            "Content-Type": "application/json",
            "X-Fibr-Event": event.event_type,
            "X-Fibr-Delivery": str(attempt.id),
        }
        if subscription.secret:
            # sign_payload uses HMAC-SHA256 with sort_keys=True — receiver must match
            headers["X-Fibr-Signature"] = sign_payload(event.payload, subscription.secret)

        # ── 4. Increment attempt_count BEFORE delivery ───────────────────
        # get_retry_delay(1)→10s, get_retry_delay(2)→60s, etc.
        # Must increment first so the delay tier is correct after a failure.
        attempt.attempt_count += 1
        attempt.last_attempted_at = datetime.utcnow()

        # ── 5. Make HTTP POST ─────────────────────────────────────────────
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    subscription.target_url,
                    json=event.payload,
                    headers=headers,
                    timeout=_settings.DELIVERY_TIMEOUT_SECONDS,
                )

            attempt.last_response_code = response.status_code
            attempt.last_response_body = response.text[:MAX_RESPONSE_BODY_LEN]

            # ── 6. Classify response (D3) ────────────────────────────────
            if 200 <= response.status_code < 300:
                # Delivered successfully
                attempt.status = "success"

            elif response.status_code == 429:
                # Rate limited — transient, receiver will recover
                await _schedule_retry(attempt, ctx)

            elif 400 <= response.status_code < 500:
                # Permanent client-side error — retrying won't help (D3)
                attempt.status = "dead"

            else:
                # 5xx server error — transient
                await _schedule_retry(attempt, ctx)

        except httpx.TimeoutException:
            attempt.last_response_code = None
            attempt.last_response_body = "Delivery timed out"
            await _schedule_retry(attempt, ctx)

        except Exception as exc:
            attempt.last_response_code = None
            attempt.last_response_body = f"Delivery error: {str(exc)[:200]}"
            await _schedule_retry(attempt, ctx)
            logger.exception("Unexpected error delivering attempt %s", attempt_id)

        await session.commit()


async def _schedule_retry(attempt: DeliveryAttempt, ctx: dict) -> None:
    """
    Schedules a retry with jittered backoff, or marks dead if max attempts reached.
    Only called for retriable responses: 5xx, 429, timeout, unexpected exception.
    """
    if attempt.attempt_count >= _settings.MAX_RETRY_ATTEMPTS:
        # Exhausted all retries → mark dead, no more jobs queued
        attempt.status = "dead"
        attempt.next_retry_at = None
    else:
        # D4: jittered delay — attempt_count already incremented above
        delay = get_retry_delay(attempt.attempt_count)
        attempt.status = "failed"
        attempt.next_retry_at = datetime.utcnow() + timedelta(seconds=delay)
        # Re-enqueue via the ARQ pool in ctx — _defer_by delays pickup
        await ctx["redis"].enqueue_job(
            "deliver_webhook",
            str(attempt.id),
            _defer_by=timedelta(seconds=delay),
        )


class WorkerSettings:
    """
    ARQ worker process configuration.
    Start: python -m arq app.worker.WorkerSettings
    """
    functions = [deliver_webhook]
    max_jobs = 10   # ARQ default is also 10 — explicit for clarity
    redis_settings = RedisSettings.from_dsn(_settings.REDIS_URL)
