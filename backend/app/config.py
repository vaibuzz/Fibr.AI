"""
Step 1: Application Configuration
=================================
Uses pydantic-settings to load environment variables with type validation.
Provides a cached singleton via get_settings() so every module shares one instance.

Loaded by: database.py, worker.py, main.py, routes/*, docker-compose env vars
"""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Central configuration for the Webhook Delivery Service.
    All values can be overridden via environment variables or a .env file.
    """

    # ── Database ──────────────────────────────────────────────
    DATABASE_URL: str = "postgresql+asyncpg://user:password@localhost:5432/webhooks"

    # ── Redis / Job Queue ─────────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379"

    # ── Security ──────────────────────────────────────────────
    SECRET_KEY: str = "dev-secret-key-change-in-production"

    # ── Retry Policy ──────────────────────────────────────────
    MAX_RETRY_ATTEMPTS: int = 5
    DELIVERY_TIMEOUT_SECONDS: int = 10

    # ── Pydantic Settings Config ──────────────────────────────
    model_config = SettingsConfigDict(
        env_file=".env",           # Load from .env in working directory
        env_file_encoding="utf-8",
        case_sensitive=False,      # DATABASE_URL == database_url
        extra="ignore",            # Ignore unknown env vars silently
    )

    @property
    def sync_database_url(self) -> str:
        """
        Returns the DATABASE_URL with async driver replaced by sync driver.
        Alembic migrations need a synchronous connection (psycopg2).
        """
        return self.DATABASE_URL.replace("+asyncpg", "")


@lru_cache()
def get_settings() -> Settings:
    """
    Returns a cached Settings singleton.
    @lru_cache ensures we only parse env vars once per process lifetime.
    """
    return Settings()

