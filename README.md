# fibr.ai Webhook Delivery Service

A production-ready webhook delivery system with guaranteed at-least-once delivery, automatic retry with exponential backoff, HMAC-SHA256 payload signing, and a React dashboard for real-time monitoring.

---

## Quick Start

```bash
docker-compose up --build
```

That single command:
1. Starts PostgreSQL 15 and Redis 7
2. Runs Alembic migrations (`alembic upgrade head`)
3. Seeds demo data (6 subscriptions, 8 events, 16 delivery attempts)
4. Starts the FastAPI backend on port 8000
5. Starts the ARQ worker for async webhook delivery
6. Starts the React dashboard on port 3000

| Service | URL |
|---|---|
| Dashboard | http://localhost:3000 |
| API | http://localhost:8000 |
| Swagger docs | http://localhost:8000/docs |
| ReDoc | http://localhost:8000/redoc |

---

## Architecture

```
POST /api/ingest
      │
      ▼
  FastAPI (backend:8000)
      │  saves Event row
      │  creates DeliveryAttempt rows (one per matching subscription)
      │  enqueues ARQ jobs → Redis
      │
      ▼
  ARQ Worker
      │  SELECT FOR UPDATE SKIP LOCKED  (safe multi-instance)
      │  delivers via httpx POST
      │  HMAC-SHA256 signature header (if secret configured)
      │  updates attempt status
      │  schedules retry on failure (exponential backoff + jitter)
      │
      ▼
  Subscriber endpoint
```

**Services:**

| Container | Image | Role |
|---|---|---|
| `postgres` | postgres:15 | Persistent storage — subscriptions, events, attempts |
| `redis` | redis:7 | ARQ job queue |
| `backend` | python:3.12-slim | FastAPI API server (uvicorn) |
| `worker` | python:3.12-slim | ARQ async worker |
| `frontend` | node:20-slim | React 18 + Vite 5 dashboard |

---

## API Reference

### Subscriptions

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/subscriptions` | Register a new webhook subscription |
| `GET` | `/api/subscriptions` | List all subscriptions (newest first, limit 50) |
| `GET` | `/api/subscriptions/{id}` | Get a single subscription |
| `DELETE` | `/api/subscriptions/{id}` | Deactivate a subscription (soft-delete) |

**Create subscription body:**
```json
{
  "client_name": "Salesforce",
  "target_url": "https://api.example.com/webhook",
  "event_filter": "order.*",
  "secret": "optional-hmac-secret"
}
```
`event_filter` supports glob patterns (`order.*`, `*`, `payment.success`).

### Ingest

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/ingest` | Ingest an event and fan out to matching subscribers |

**Ingest body:**
```json
{
  "event_type": "order.created",
  "payload": { "order_id": 123, "amount": 49.99 },
  "idempotency_key": "optional-client-key"
}
```

**Response:**
```json
{ "status": "queued", "event_id": "...", "matched_subscriptions": 3 }
```
`status` is `"duplicate"` if the same `idempotency_key` was seen before.

### Dashboard

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/dashboard/stats` | Aggregate counts (events today, active subs, pending/success rates) |
| `GET` | `/api/dashboard/events` | Latest 50 events |
| `GET` | `/api/dashboard/events/{id}/attempts` | Delivery attempts for one event |
| `GET` | `/api/dashboard/attempts?status=` | All attempts, optionally filtered by status |
| `POST` | `/api/dashboard/attempts/{id}/retry` | Manually retry a failed or dead attempt |

### Health

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Liveness probe — always 200 |
| `GET` | `/ready` | Readiness probe — checks DB + Redis, 503 if either is down |

---

## Delivery Behaviour

### Status flow
```
pending → success   (HTTP 2xx received)
pending → failed    (non-2xx or timeout — retry scheduled)
failed  → dead      (max retries exhausted)
pending → dead      (HTTP 4xx received — permanent client error, no retry)
```
Exception: HTTP 429 is treated as `failed` (retry), not `dead`.

### Retry schedule (with ±20% jitter)
| Attempt | Base delay |
|---|---|
| 1st retry | 10 seconds |
| 2nd retry | 1 minute |
| 3rd retry | 10 minutes |
| 4th retry | 1 hour |
| 5th retry | dead |

`MAX_RETRY_ATTEMPTS` defaults to 5 (configurable via env var).

### HMAC signing
When a subscription has a `secret`, every delivery includes:
```
X-Fibr-Signature: sha256=<hex-digest>
```
Signature is `HMAC-SHA256` over the JSON-serialised payload (keys sorted, no spaces).

---

## Environment Variables

All variables are set in `docker-compose.yml`. Override them there or pass `--env-file`.

| Variable | Default (docker) | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://user:password@postgres:5432/webhooks` | Async SQLAlchemy URL (asyncpg driver) |
| `REDIS_URL` | `redis://redis:6379` | ARQ / Redis connection |
| `SECRET_KEY` | `change-me-in-production` | App secret (for future auth) |
| `MAX_RETRY_ATTEMPTS` | `5` | Max delivery attempts before marking dead |
| `DELIVERY_TIMEOUT_SECONDS` | `10` | httpx timeout per delivery attempt |
| `VITE_API_URL` | `http://localhost:8000` | Browser-visible API base URL (must be `localhost`, not the container name) |

### Local development (without Docker)

```bash
# Backend
cd backend
pip install -r requirements.txt
# edit .env with your local Postgres + Redis URLs
uvicorn app.main:app --reload --port 8000

# Worker (separate terminal)
arq app.worker.WorkerSettings

# Frontend
cd frontend
echo "VITE_API_URL=http://localhost:8000" > .env.local
npm install
npm run dev
```

---

## Database Schema

```
subscriptions
  id            UUID  PK
  client_name   TEXT
  target_url    TEXT
  secret        TEXT  (nullable, stored in plaintext — hash in production)
  event_filter  TEXT  (glob pattern)
  is_active     BOOL  (soft-delete)
  created_at    TIMESTAMP

events
  id              UUID  PK
  event_type      TEXT
  payload         JSONB
  idempotency_key TEXT  UNIQUE
  received_at     TIMESTAMP

delivery_attempts
  id                  UUID  PK
  event_id            UUID  FK → events
  subscription_id     UUID  FK → subscriptions
  status              TEXT  (pending/success/failed/dead)
  attempt_count       INT
  last_response_code  INT   (nullable)
  last_response_body  TEXT  (nullable)
  last_attempted_at   TIMESTAMP (nullable)
  next_retry_at       TIMESTAMP (nullable)
  created_at          TIMESTAMP
  UNIQUE (event_id, subscription_id)
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| API | FastAPI 0.111, Python 3.12 |
| ORM | SQLAlchemy 2.0 (async) + asyncpg |
| Migrations | Alembic 1.13 |
| Job queue | ARQ 0.25 (async Redis queue) |
| HTTP client | httpx 0.27 |
| Validation | Pydantic v2 |
| Frontend | React 18, Vite 5, Tailwind CSS 3 |
| Database | PostgreSQL 15 |
| Cache/Queue | Redis 7 |
| Container | Docker + Docker Compose |

---

## Known Limitations

- **CORS**: `allow_origins=["*"]` — intentional for local dev. Production should restrict to known origins.
- **Secret storage**: Subscription secrets stored in plaintext. Production should hash or use a secrets manager.
- **Idempotency edge case**: Two events with identical `event_type + payload` and no explicit `idempotency_key` are treated as duplicates. This is a known trade-off (D1).
- **Event replay**: A duplicate ingest after new subscriptions are added will return `"duplicate"` and not fan out to the new subscribers.
- **No auth**: The API has no authentication. Add an API key middleware before exposing publicly.
