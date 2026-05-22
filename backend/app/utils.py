"""
Step 5: Utility Functions
=========================
Three pure functions — no side effects, no DB, no imports from other app modules.
No circular dependency risk: this file imports only Python stdlib.

Consumers:
  sign_payload    → worker.py (Step 9): builds X-Fibr-Signature header
  matches_filter  → ingest.py (Step 7): fan-out — which subscriptions match this event?
  get_retry_delay → worker.py (Step 9): how long before the next retry attempt
"""

import fnmatch
import hashlib
import hmac
import json
import random

# Base retry delays in seconds. Index 0 = after 1st failure, index 3 = after 4th failure.
# get_retry_delay() applies ±20% jitter on top of these values.
RETRY_DELAYS = [10, 60, 600, 3600]  # 10s → 1min → 10min → 1hr


def sign_payload(payload: dict, secret: str) -> str:
    """
    Returns HMAC-SHA256 signature of the JSON payload for the X-Fibr-Signature header.

    Keys are sorted (sort_keys=True) to guarantee the same byte representation
    regardless of dict insertion order — both sender and receiver must use the same
    serialization to produce matching signatures.

    Usage in worker:
        headers["X-Fibr-Signature"] = sign_payload(event.payload, subscription.secret)
    Receiver verifies by computing the same HMAC over the raw request body bytes.
    """
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    digest = hmac.new(
        secret.encode(),
        body,
        hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


def matches_filter(event_type: str, event_filter: str) -> bool:
    """
    Returns True if event_type matches the subscription's event_filter pattern.
    Uses fnmatch wildcards — '*' matches any sequence of characters.

    Examples (from spec):
      matches_filter("conversion.completed", "conversion.*")       → True
      matches_filter("page.personalized",    "conversion.*")       → False
      matches_filter("page.personalized",    "page.*")             → True
      matches_filter("conversion.completed", "conversion.completed") → True
      matches_filter("any.event",            "*")                  → True
    """
    return fnmatch.fnmatch(event_type, event_filter)


def get_retry_delay(attempt_count: int) -> int:
    """
    Returns a jittered retry delay in seconds for the given attempt count.

    D4: ±20% random jitter prevents thundering herd — if 100 deliveries fail at the
    same time, they retry spread across a time window instead of all hitting the
    subscriber simultaneously and failing again.

    Mapping (before jitter):
      attempt_count=1 → 10s   (range  [8,   12])
      attempt_count=2 → 60s   (range  [48,  72])
      attempt_count=3 → 600s  (range  [480, 720])
      attempt_count=4 → 3600s (range  [2880, 4320])
      attempt_count>4 → clamped to 3600s range  (defensive — MAX_RETRY_ATTEMPTS=5)
      attempt_count=0 → clamped to 10s range    (defensive — shouldn't happen)
    """
    idx = max(0, min(attempt_count - 1, len(RETRY_DELAYS) - 1))
    base = RETRY_DELAYS[idx]
    return int(base * random.uniform(0.8, 1.2))
