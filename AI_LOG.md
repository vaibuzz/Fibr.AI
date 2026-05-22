# AI Log — Webhook Delivery Service

How I used AI tools (Claude) during this project. Each entry covers what I asked,
what came back, and what I actually did with it — including where I pushed back or
caught something wrong.

---

## Entry 1 — Choosing the async stack

**What I asked:** Whether to use FastAPI + asyncpg + ARQ or the more familiar
Flask + psycopg2 + Celery for this service.

**What AI said:** Async is the right fit here because the dominant work is I/O —
waiting for HTTP delivery responses and database writes — not CPU. An async worker
can hold open hundreds of in-flight HTTP connections with a single thread, while a
Celery worker would need one thread/process per concurrent delivery. ARQ (async
Redis queue) fits naturally with an async codebase; Celery would require bridging
between sync and async worlds. The counter-argument is that the async stack has a
steeper learning curve and async SQLAlchemy has more gotchas than the sync version.

**What I did:** Followed the recommendation. The I/O argument is sound for a webhook
delivery service where you could have many slow subscriber endpoints in flight at
once. I accepted the trade-off on complexity.

---

## Entry 2 — Idempotency key (AI flagged a gap in the spec)

**What I asked:** To review the spec and flag anything missing before I started
building.

**What AI said:** The spec doesn't mention idempotency. Without it, if a client's
`POST /api/ingest` times out and they retry, the system would create two events and
deliver each to every subscriber — effectively doubling deliveries. This is a
correctness issue, not a nice-to-have. Suggested adding an `idempotency_key` column
on `events` with a UNIQUE constraint and auto-generating it as
`SHA-256(event_type + payload)` when not provided by the caller.

**What I did:** Added it. The trade-off AI noted — that two genuinely distinct events
with identical type and payload would be collapsed into one — is real and I've
documented it in DECISIONS.md. I think it's the right call for a delivery service.

---

## Entry 3 — Single-row delivery tracking (AI suggested a design simplification)

**What I asked:** How to model delivery attempts — the spec implied a new DB row per
retry attempt.

**What AI said:** Multi-row (one row per attempt) gives full history but makes every
dashboard query more complex — you always have to join to "latest attempt per
subscription". A single row with `attempt_count`, `last_response_code`, and
`last_attempted_at` is simpler to query and sufficient for the dashboard use case.
Add a UNIQUE constraint on `(event_id, subscription_id)` to enforce it at the DB
level.

**What I did:** Took the single-row approach. I did verify that this would meet all
the spec's stated requirements (retry, status display, manual retry) before
committing — it does. The loss of full attempt history is noted as a known limitation.

---

## Entry 4 — SELECT FOR UPDATE SKIP LOCKED (AI knew the pattern, I verified it)

**What I asked:** How to prevent two ARQ worker instances from delivering the same
webhook twice.

**What AI said:** Use `SELECT ... FOR UPDATE SKIP LOCKED` on the `delivery_attempts`
row at the start of each job. The first worker to acquire the row lock processes it;
any other worker that picks up the same job ID will get `None` from the query and
exit immediately. This is a database-native approach — no application-level locking
or distributed coordination needed.

**What I did:** Implemented it exactly as described. I then verified during testing
that a second concurrent call with the same `attempt_id` returns `None` and exits
cleanly. The pattern is well-established in PostgreSQL and I was comfortable relying
on it.

---

## Entry 5 — `expire_on_commit=False` (AI diagnosed a bug I hit)

**What I asked:** Why I was getting `DetachedInstanceError` when the route handler
tried to read `sub.id` after `session.commit()`.

**What AI said:** By default, SQLAlchemy expires all ORM object attributes after
`commit()`. When the response serialiser later reads `sub.id`, SQLAlchemy tries to
lazy-load it — but the session is already closed, so it raises
`DetachedInstanceError`. The fix is `expire_on_commit=False` on the session factory,
which keeps the in-memory values valid after commit without re-querying.

**What I did:** Added `expire_on_commit=False` to `async_sessionmaker`. This was
exactly right — the error disappeared immediately. I also understood why: in async
code, lazy loads after session close are fatal, so disabling expiry is standard
practice for async SQLAlchemy.

---

## Entry 6 — Alembic needs psycopg2, not asyncpg (AI knew this immediately)

**What I asked:** How to wire up Alembic migrations when the app uses asyncpg.

**What AI said:** Alembic's migration runner is synchronous — it cannot use asyncpg
directly. You need `psycopg2-binary` in `requirements.txt` alongside `asyncpg`.
Alembic uses psycopg2 only at migration time; the FastAPI app uses asyncpg at
runtime. They coexist without conflict. Also: `alembic/env.py` must use
`settings.sync_database_url` which strips `+asyncpg` from the URL — otherwise
psycopg2 will reject the driver prefix.

**What I did:** Followed exactly. I had not hit this specific gotcha before. After
adding both drivers and the `sync_database_url` property, `alembic upgrade head` ran
without issues.

---

## Entry 7 — VITE_API_URL must be localhost, not the Docker service name

**What I asked:** What value `VITE_API_URL` should have in `docker-compose.yml`.

**What AI said:** The React app is built into a JavaScript bundle that runs in the
user's browser — not inside the Docker network. So `VITE_API_URL` must be a URL the
browser can resolve: `http://localhost:8000`, not `http://backend:8000`. The hostname
`backend` only resolves inside the Docker network. This is a common Docker + frontend
mistake.

**What I did:** Set `VITE_API_URL: http://localhost:8000` in `docker-compose.yml`.
Confirmed it works — the dashboard calls the API correctly from the browser.

---

## Entry 8 — Retry policy details (collaborative, I made the final call)

**What I asked:** What the retry backoff schedule and failure classification should be.

**What AI proposed:** Exponential backoff: 10s, 60s, 600s, 3600s (4 retries, then
dead). Add ±20% jitter to prevent thundering-herd after incidents. Treat 4xx as
permanently dead (the request itself is wrong — retrying won't help), except 429
which signals rate-limiting and should retry. Treat 5xx and timeouts as transient.

**What I pushed back on:** I asked whether 5 max attempts (not 4 retries) was more
natural — i.e., total attempts rather than retry count. AI agreed and we settled on
`MAX_RETRY_ATTEMPTS=5` as total attempts, making attempt 5 the last before `dead`.

**What I did:** Implemented exactly this. The jitter and 4xx classification are the
two decisions I'm most confident about from this session.

---

## Entry 9 — `session.flush()` before reading FK-referenced IDs

**What I asked:** Why `event.id` was `None` when I tried to use it to create
`DeliveryAttempt` rows immediately after `session.add(event)`.

**What AI said:** `default=uuid.uuid4` on a SQLAlchemy column fires at INSERT time —
not when the Python object is created. The UUID is `None` until the INSERT runs.
Call `await session.flush()` after `session.add(event)` to send the INSERT to the
database without committing; this populates `event.id` so it can be used as a
foreign key in the next statements.

**What I did:** Added two `flush()` calls in the ingest route — one after saving the
event (to get `event.id`) and one after saving the attempts (to get `attempt.id` for
ARQ job payloads). Once I understood why it happens, the fix was obvious and I applied
the same pattern anywhere else an ID was needed before commit.

---

## Entry 10 — Where I didn't just follow AI output

A few cases where I verified or overrode:

**Test counts:** AI-generated tests occasionally had wrong expected values (e.g.
expected 11 columns on a model that had 10, or expected status codes stored as `200`
when FastAPI stores `None` for default-200 routes). I caught these by reading the
actual code rather than trusting the test assertions blindly.

**Seed data subscriptions:** AI's initial seed used generic names (Acme Corp, etc.).
I changed them to realistic fibr.ai-adjacent clients (Salesforce, Mixpanel, Google
Ads, Slack, Internal Analytics) with realistic event filters to make the demo more
convincing.

**DECISIONS.md scope:** AI initially wrote 11 detailed decisions covering everything
from CORS to `expire_on_commit`. For the final submission I trimmed this to the three
areas the assignment specifically asked about — storage, concurrency, and retry
policy — rather than submitting a document that was longer than asked for.
