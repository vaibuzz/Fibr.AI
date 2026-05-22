"""
Step 12: Database Seed Script
==============================
Populates the DB with realistic fibr.ai demo data so the dashboard shows
live data immediately after `docker-compose up --build`.

Run: python -m app.seed
Must run AFTER: alembic upgrade head  (tables must exist first)

Creates:
  6 Subscriptions  — Salesforce, Mixpanel, Google Ads, Slack Alerts, Internal Analytics, Demo Receiver
  8 Events         — Mix of fibr.ai event types (Asian Paints, ACT Fibernet payloads)
  16 Delivery Attempts — success / failed / dead / pending mix for demo dashboard

Idempotent: safe to run multiple times. Existing rows are skipped, not duplicated.
"""

import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import select

from app.database import AsyncSessionMaker
from app.models import DeliveryAttempt, Event, Subscription
from app.utils import matches_filter

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)

# ── Static seed data ───────────────────────────────────────────────────────

_SUBSCRIPTIONS = [
    {
        "client_name": "Salesforce",
        "target_url": "https://api.salesforce.com/hook/fibr",
        "secret": "sf-secret-key-demo",
        "event_filter": "conversion.*",
    },
    {
        "client_name": "Mixpanel",
        "target_url": "https://api.mixpanel.com/hook/fibr",
        "secret": None,
        "event_filter": "page.*",
    },
    {
        "client_name": "Google Ads",
        "target_url": "https://googleads.googleapis.com/hook/fibr",
        "secret": "gads-secret-demo",
        "event_filter": "conversion.completed",
    },
    {
        "client_name": "Slack Alerts",
        "target_url": "https://hooks.slack.com/services/fibr-demo",
        "secret": None,
        "event_filter": "experiment.*",
    },
    {
        "client_name": "Internal Analytics",
        "target_url": "https://analytics.fibr.ai/internal/hook",
        "secret": "internal-secret-demo",
        "event_filter": "*",   # matches all events — widest demo coverage
    },
    {
        # Reachable within the Docker network — always returns HTTP 200.
        # Demonstrates successful delivery in the dashboard without external deps.
        "client_name": "Demo Receiver",
        "target_url": "http://backend:8000/api/test-receiver",
        "secret": None,
        "event_filter": "*",
    },
]

_EVENTS = [
    {
        "idempotency_key": "seed-event-001",
        "event_type": "page.personalized",
        "payload": {"visitor_id": "v_001", "page_url": "asianpaints.com/home", "variant": "diwali-banner-v2", "country": "IN"},
    },
    {
        "idempotency_key": "seed-event-002",
        "event_type": "conversion.completed",
        "payload": {"visitor_id": "v_002", "page_url": "asianpaints.com/buy", "value": 2500, "currency": "INR"},
    },
    {
        "idempotency_key": "seed-event-003",
        "event_type": "experiment.variant_assigned",
        "payload": {"experiment_id": "exp_42", "variant": "control", "visitor_id": "v_003"},
    },
    {
        "idempotency_key": "seed-event-004",
        "event_type": "visitor.identified",
        "payload": {"visitor_id": "v_004", "email": "user@asianpaints.com", "source": "google_ads"},
    },
    {
        "idempotency_key": "seed-event-005",
        "event_type": "page.personalized",
        "payload": {"visitor_id": "v_005", "page_url": "actfibernet.com/plans", "variant": "speed-upgrade-v1", "country": "IN"},
    },
    {
        "idempotency_key": "seed-event-006",
        "event_type": "conversion.completed",
        "payload": {"visitor_id": "v_006", "page_url": "actfibernet.com/buy", "value": 999, "currency": "INR", "plan": "pro-150mbps"},
    },
    {
        "idempotency_key": "seed-event-007",
        "event_type": "experiment.winner_declared",
        "payload": {"experiment_id": "exp_42", "winner": "variant_b", "confidence": 0.95},
    },
    {
        "idempotency_key": "seed-event-008",
        "event_type": "ab_test.started",
        "payload": {"experiment_id": "exp_43", "page_url": "asianpaints.com/pricing", "variants": ["control", "variant_a"]},
    },
]

# Explicit (event_key, client_name, status, attempt_count, response_code, response_body)
# Statuses chosen to show a realistic dashboard: mostly success, some failures, a few pending.
_ATTEMPTS = [
    # Event 1 — page.personalized (6h ago): both delivered
    ("seed-event-001", "Mixpanel",           "success", 1, 200,  "OK"),
    ("seed-event-001", "Internal Analytics", "success", 1, 200,  "Accepted"),
    # Event 2 — conversion.completed (5h ago): all delivered
    ("seed-event-002", "Salesforce",         "success", 1, 200,  "OK"),
    ("seed-event-002", "Google Ads",         "success", 1, 204,  ""),
    ("seed-event-002", "Internal Analytics", "success", 1, 200,  "Accepted"),
    # Event 3 — experiment.variant_assigned (4h ago): Slack failing, Internal OK
    ("seed-event-003", "Slack Alerts",       "failed",  2, 500,  "Internal Server Error"),
    ("seed-event-003", "Internal Analytics", "success", 1, 200,  "Accepted"),
    # Event 4 — visitor.identified (3h ago): only Internal matches
    ("seed-event-004", "Internal Analytics", "success", 1, 200,  "Accepted"),
    # Event 5 — page.personalized (2h ago): Mixpanel failing, Internal OK
    ("seed-event-005", "Mixpanel",           "failed",  3, 503,  "Service Unavailable"),
    ("seed-event-005", "Internal Analytics", "success", 1, 200,  "Accepted"),
    # Event 6 — conversion.completed (1h ago): Salesforce dead, Google Ads failing, Internal OK
    ("seed-event-006", "Salesforce",         "dead",    5, 503,  "Service Unavailable"),
    ("seed-event-006", "Google Ads",         "failed",  2, 429,  "Too Many Requests"),
    ("seed-event-006", "Internal Analytics", "success", 1, 200,  "Accepted"),
    # Event 7 — experiment.winner_declared (10m ago): freshly queued
    ("seed-event-007", "Slack Alerts",       "pending", 0, None, None),
    ("seed-event-007", "Internal Analytics", "pending", 0, None, None),
    # Event 8 — ab_test.started (5m ago): only Internal matches, freshly queued
    ("seed-event-008", "Internal Analytics", "pending", 0, None, None),
]

# Relative creation times for events (older → newer)
_AGO = {
    "seed-event-001": timedelta(hours=6),
    "seed-event-002": timedelta(hours=5),
    "seed-event-003": timedelta(hours=4),
    "seed-event-004": timedelta(hours=3),
    "seed-event-005": timedelta(hours=2),
    "seed-event-006": timedelta(hours=1),
    "seed-event-007": timedelta(minutes=10),
    "seed-event-008": timedelta(minutes=5),
}


async def seed() -> None:
    """Insert all seed rows, skipping any that already exist."""
    now = datetime.utcnow()

    async with AsyncSessionMaker() as session:

        # ── 1. Subscriptions ──────────────────────────────────────────────
        subs: dict[str, Subscription] = {}
        for data in _SUBSCRIPTIONS:
            existing = await session.scalar(
                select(Subscription).where(Subscription.client_name == data["client_name"])
            )
            if existing is None:
                sub = Subscription(**data)
                session.add(sub)
                await session.flush()
                subs[data["client_name"]] = sub
                logger.info("  Created subscription: %s", data["client_name"])
            else:
                subs[data["client_name"]] = existing
                logger.info("  Skipped (exists): subscription %s", data["client_name"])

        # ── 2. Events ─────────────────────────────────────────────────────
        events: dict[str, Event] = {}
        for data in _EVENTS:
            existing = await session.scalar(
                select(Event).where(Event.idempotency_key == data["idempotency_key"])
            )
            if existing is None:
                created = now - _AGO[data["idempotency_key"]]
                event = Event(
                    event_type=data["event_type"],
                    payload=data["payload"],
                    idempotency_key=data["idempotency_key"],
                    received_at=created,
                )
                session.add(event)
                await session.flush()
                events[data["idempotency_key"]] = event
                logger.info("  Created event: %s (%s)", data["idempotency_key"], data["event_type"])
            else:
                events[data["idempotency_key"]] = existing
                logger.info("  Skipped (exists): event %s", data["idempotency_key"])

        # ── 3. Delivery Attempts ──────────────────────────────────────────
        created_count = 0
        skipped_count = 0
        for event_key, client_name, status, attempt_count, response_code, response_body in _ATTEMPTS:
            event = events.get(event_key)
            sub = subs.get(client_name)
            if event is None or sub is None:
                logger.warning("  Skipping attempt — missing event %s or sub %s", event_key, client_name)
                continue

            existing = await session.scalar(
                select(DeliveryAttempt).where(
                    DeliveryAttempt.event_id == event.id,
                    DeliveryAttempt.subscription_id == sub.id,
                )
            )
            if existing is not None:
                skipped_count += 1
                continue

            event_created = now - _AGO[event_key]
            last_attempted = (event_created + timedelta(seconds=10)) if attempt_count > 0 else None
            next_retry = (now + timedelta(minutes=30)) if status == "failed" else None

            attempt = DeliveryAttempt(
                event_id=event.id,
                subscription_id=sub.id,
                status=status,
                attempt_count=attempt_count,
                last_response_code=response_code,
                last_response_body=response_body,
                created_at=event_created,
                last_attempted_at=last_attempted,
                next_retry_at=next_retry,
            )
            session.add(attempt)
            created_count += 1

        await session.flush()
        await session.commit()

    logger.info("\nSeed complete.")
    logger.info("  Subscriptions : %d total (%d in DB)", len(subs), len(subs))
    logger.info("  Events        : %d total (%d in DB)", len(events), len(events))
    logger.info("  Attempts      : %d created, %d skipped", created_count, skipped_count)


if __name__ == "__main__":
    asyncio.run(seed())
