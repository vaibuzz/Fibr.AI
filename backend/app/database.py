"""
Step 2: Database Engine & Session Factory
==========================================
Creates the async SQLAlchemy engine, session factory, and Base class.

Consumed by:
  - models.py       → inherits Base
  - routes/*        → uses get_session() as FastAPI Depends(get_session)
  - worker.py       → uses AsyncSessionMaker directly (no FastAPI DI)
  - alembic/env.py  → uses Base.metadata + settings.sync_database_url
"""

from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import declarative_base

from app.config import get_settings

settings = get_settings()

# Async engine — asyncpg driver handles the actual PostgreSQL connection.
# pool_pre_ping=True re-validates stale connections before use (handles DB restarts).
engine: AsyncEngine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
)

# Session factory bound to the engine.
# expire_on_commit=False: keeps ORM objects usable after commit without re-querying DB.
# This matters in routes that return the object after saving it.
AsyncSessionMaker = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

# All ORM models inherit from Base.
# Base.metadata is used by Alembic to auto-generate migrations.
Base = declarative_base()


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that yields a managed async DB session.
    Commits on clean exit, rolls back on any exception, always closes.

    Usage in route functions:
        async def my_route(session: AsyncSession = Depends(get_session)):
    """
    async with AsyncSessionMaker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
