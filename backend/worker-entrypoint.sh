#!/bin/bash
# Worker entrypoint
# Sequence: wait-for-postgres → wait-for-redis → ensure-migrated → arq worker
# Runs alembic upgrade head to handle the race where the worker starts before
# the backend entrypoint finishes migrations (idempotent — safe to run twice).
set -e

echo "[worker] Waiting for PostgreSQL at postgres:5432..."
python -c "
import time, socket
while True:
    try:
        s = socket.create_connection(('postgres', 5432), timeout=2)
        s.close()
        print('[worker] PostgreSQL is ready.')
        break
    except Exception:
        time.sleep(1)
"

echo "[worker] Waiting for Redis at redis:6379..."
python -c "
import time, socket
while True:
    try:
        s = socket.create_connection(('redis', 6379), timeout=2)
        s.close()
        print('[worker] Redis is ready.')
        break
    except Exception:
        time.sleep(1)
"

echo "[worker] Ensuring migrations are applied..."
alembic upgrade head

echo "[worker] Starting ARQ worker..."
exec python -m arq app.worker.WorkerSettings
