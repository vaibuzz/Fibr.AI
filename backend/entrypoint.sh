#!/bin/bash
# Backend API entrypoint
# Sequence: wait-for-postgres → wait-for-redis → migrate → seed → uvicorn
set -e

echo "[entrypoint] Waiting for PostgreSQL at postgres:5432..."
python -c "
import time, socket
while True:
    try:
        s = socket.create_connection(('postgres', 5432), timeout=2)
        s.close()
        print('[entrypoint] PostgreSQL is ready.')
        break
    except Exception:
        time.sleep(1)
"

echo "[entrypoint] Waiting for Redis at redis:6379..."
python -c "
import time, socket
while True:
    try:
        s = socket.create_connection(('redis', 6379), timeout=2)
        s.close()
        print('[entrypoint] Redis is ready.')
        break
    except Exception:
        time.sleep(1)
"

echo "[entrypoint] Running Alembic migrations..."
alembic upgrade head

echo "[entrypoint] Seeding database..."
python -m app.seed

echo "[entrypoint] Starting API server..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
