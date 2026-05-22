"""
Alembic migration environment.

Key decisions:
  - Uses settings.sync_database_url (postgresql://...) NOT settings.DATABASE_URL
    (postgresql+asyncpg://...) — Alembic is synchronous, asyncpg won't work here.
  - Explicitly imports all 3 models so they register with Base.metadata before
    target_metadata is read. Without these imports, Base.metadata.tables is empty
    and Alembic generates an empty migration with no tables created.
"""

import logging
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.config import get_settings
from app.database import Base

# ── Model imports are REQUIRED ────────────────────────────────────────────
# Without these, Base.metadata.tables is empty → Alembic sees nothing to migrate.
from app.models import DeliveryAttempt, Event, Subscription  # noqa: F401

logger = logging.getLogger("alembic.env")

_settings = get_settings()

# Alembic config object — gives access to values in alembic.ini
config = context.config

# Override sqlalchemy.url with sync URL from settings
# D8: psycopg2-binary is the sync driver used here; asyncpg is used by the app
config.set_main_option("sqlalchemy.url", _settings.sync_database_url)

# Configure logging from alembic.ini
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# All registered ORM models — Alembic compares this against the live DB schema
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """
    Run in 'offline' mode: generate SQL script without a live DB connection.
    Useful for reviewing SQL before applying: alembic upgrade --sql head
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """
    Run in 'online' mode: connect to DB and apply migrations.
    Called by: alembic upgrade head  (in docker entrypoint before Uvicorn starts)
    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
