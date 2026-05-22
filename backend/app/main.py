"""
Step 10: FastAPI Application Entry Point
=========================================
Wires all routers, configures CORS, manages the Redis pool lifespan,
and exposes health-check endpoints.

Uvicorn start command (used by docker-compose backend service):
    uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
"""

import logging
from contextlib import asynccontextmanager

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import get_settings
from app.database import AsyncSessionMaker
from app.routes.dashboard import router as dashboard_router
from app.routes.ingest import router as ingest_router
from app.routes.subscriptions import router as subscriptions_router

logger = logging.getLogger(__name__)
_settings = get_settings()


# ── Lifespan ───────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Creates a single long-lived Redis pool at startup, stores it on app.state.redis.
    Routes use request.app.state.redis instead of creating a new pool per request.
    Closes the pool cleanly on shutdown.
    """
    app.state.redis = await create_pool(RedisSettings.from_dsn(_settings.REDIS_URL))
    logger.info("Redis pool created: %s", _settings.REDIS_URL)
    yield
    await app.state.redis.aclose()
    logger.info("Redis pool closed.")


# ── Application ────────────────────────────────────────────────────────────

app = FastAPI(
    title="fibr.ai Webhook Delivery Service",
    description=(
        "Receives events from fibr.ai's personalization engine, "
        "fans out to subscriber webhooks, and retries on failure."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# CORS — frontend runs on :3000, backend on :8000.
# allow_origins=["*"] is intentionally permissive for the take-home demo.
# Production should restrict to known origins.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Routers ────────────────────────────────────────────────────────────────

app.include_router(subscriptions_router, prefix="/api", tags=["subscriptions"])
app.include_router(ingest_router,        prefix="/api", tags=["ingest"])
app.include_router(dashboard_router,     prefix="/api/dashboard", tags=["dashboard"])


# ── Health Checks ──────────────────────────────────────────────────────────

@app.get("/health", tags=["health"])
async def health() -> dict:
    """Liveness probe — returns 200 if the process is alive."""
    return {"status": "ok"}


# ── Test Webhook Receiver ──────────────────────────────────────────────────

@app.post("/api/test-receiver", tags=["demo"])
async def test_receiver(request: Request) -> dict:
    """
    Demo endpoint that acts as a working subscriber.
    Subscriptions with target_url=http://backend:8000/api/test-receiver
    will always succeed — useful for showing successful delivery in demos.
    The worker reaches 'backend:8000' within the Docker network.
    """
    body = await request.body()
    logger.info("test-receiver got %d bytes", len(body))
    return {"received": True, "bytes": len(body)}


@app.get("/ready", tags=["health"])
async def ready() -> dict:
    """
    Readiness probe — checks both DB and Redis connectivity.
    Returns 200 only when both are reachable.
    docker-compose healthcheck and Kubernetes readiness probes call this.
    """
    errors: dict[str, str] = {}

    # Check PostgreSQL
    try:
        async with AsyncSessionMaker() as session:
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        errors["db"] = str(exc)

    # Check Redis
    try:
        await app.state.redis.ping()
    except Exception as exc:
        errors["redis"] = str(exc)

    if errors:
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail={"status": "not ready", "errors": errors})

    return {"status": "ready", "db": "ok", "redis": "ok"}
