# Design Decisions — Webhook Delivery Service

Three areas: storage, concurrency, and retry policy. Each decision records what was
chosen, what the alternative was, and why.

---

## Storage

**PostgreSQL + JSONB for event payloads.**
Events carry arbitrary JSON payloads. JSONB stores them natively — no serialisation
layer, indexed if needed, and queryable. The alternative (storing payload as a TEXT
column) would require deserialising in application code on every read and makes
future filtering impossible at the DB level.

**Single-row delivery tracking (`attempt_count`).**
The spec implies one row per retry attempt. Instead, each `(event_id, subscription_id)`
pair has exactly one `delivery_attempts` row, updated in place with `attempt_count`,
`last_response_code`, `last_response_body`, `last_attempted_at`, and `next_retry_at`.
A UNIQUE constraint on `(event_id, subscription_id)` enforces this at the database
level.

*Why:* Multi-row designs require a "latest attempt per subscription" join on every
dashboard query. The single-row design is simpler to query and the dashboard only
needs current state, not full history. *Trade-off:* Individual attempt history is
lost — only the most recent outcome is visible.

**Idempotency key on events.**
The spec doesn't mention idempotency. Without it, a client retrying a timed-out
`POST /api/ingest` creates duplicate events and double-delivers to every subscriber.
An `idempotency_key` column (UNIQUE-indexed) and a check before insert prevent this.
When the caller doesn't provide a key, one is auto-generated as
`SHA-256(event_type + ":" + json.dumps(payload, sort_keys=True))`.

*Trade-off:* Two genuinely distinct events with identical type and payload are treated
as duplicates. Callers who need to distinguish them must supply an explicit key.

---

## Concurrency

**Async FastAPI + asyncpg + ARQ.**
The dominant work is I/O — waiting for subscriber HTTP responses and DB writes. An
async worker can hold many in-flight HTTP connections with a single thread. A
sync/threaded worker (Celery) would need one thread per concurrent delivery, which
limits throughput and increases memory under load.

**`SELECT FOR UPDATE SKIP LOCKED` in the worker.**
ARQ can run multiple worker instances, and each job may be retried by the queue if
a worker dies mid-execution. Without a row-level lock, two workers could pick up the
same `attempt_id` simultaneously and deliver the same webhook twice. `SKIP LOCKED`
means a second worker that races on the same row immediately gets `None` and exits —
no blocking, no double delivery. This is enforced at the database level with no
application-level coordination needed.

**Single lifespan Redis pool.**
The original design opened a new Redis connection on every `POST /api/ingest`. Under
load this creates and destroys hundreds of connections per second. A single pool
created at app startup (`app.state.redis` via FastAPI's `lifespan` context) is shared
across all requests.

**`expire_on_commit=False` on the session factory.**
By default, SQLAlchemy expires all ORM object attributes after `session.commit()`.
In async code, the next attribute access triggers a lazy load from a closed session,
raising `DetachedInstanceError`. `expire_on_commit=False` keeps in-memory values
valid after commit without re-querying — required for async SQLAlchemy.

---

## Retry Policy

**Backoff schedule: 10s → 60s → 600s → 3600s, max 5 attempts.**
After 5 total attempts the delivery is marked `dead`. The delays are configured in
`RETRY_DELAYS = [10, 60, 600, 3600]` and selectable via `MAX_RETRY_ATTEMPTS` env var.

**±20% jitter on every delay.**
Without jitter, all workers retrying after a spike wake up simultaneously and hammer
a recovering subscriber in a synchronised wave. Multiplying the base delay by
`random.uniform(0.8, 1.2)` spreads retries across a 40% window, breaking this
pattern.

**4xx responses → dead immediately (except 429 → retry).**
A 4xx from a subscriber means the request itself is wrong — wrong URL, missing auth,
bad content type. Retrying an identical request will get the same 4xx indefinitely.
Marking it `dead` on the first 4xx avoids burning the retry budget on a permanently
broken endpoint. HTTP 429 (Too Many Requests) is the exception: it signals transient
rate-limiting, not a permanent rejection, so it is treated as `failed` and retried.
5xx responses and network timeouts are also retried — they indicate transient
server-side or network problems.

**HMAC-SHA256 with `sort_keys=True`.**
Subscriber endpoints verify signatures by re-serialising the payload. Python dicts
preserve insertion order, but that order is not guaranteed across languages or
serialisers. Using `sort_keys=True` makes the canonical form deterministic regardless
of the subscriber's implementation language, so signatures are verifiable.

---

## Known Limitations

- `allow_origins=["*"]` in CORS middleware — intentional for local dev; must be
  restricted before public deployment.
- Subscription secrets stored in plaintext — production should use a secrets manager
  or at minimum hash them.
- No authentication on any endpoint — an API key middleware layer is needed before
  exposing this publicly.
