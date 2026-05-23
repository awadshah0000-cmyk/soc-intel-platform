"""Application configuration via environment variables."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Central configuration — loaded from env vars or .env file."""

    # ── Database ──────────────────────────────────────────────────────────
    # Dev default: SQLite (async).  Override with DATABASE_URL in prod.
    database_url: str = "sqlite+aiosqlite:///./soc_intel.db"

    # ── Redis ─────────────────────────────────────────────────────────────
    redis_url: str = "redis://localhost:6379/0"

    # ── JWT ───────────────────────────────────────────────────────────────
    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expiry_minutes: int = 60

    # ── Application ───────────────────────────────────────────────────────
    app_name: str = "SOC Intel Platform"
    debug: bool = False
    cors_origins: str = "*"

    model_config = {"env_file": ".env", "case_sensitive": False}

    @property
    def database_url_sync(self) -> str:
        """Return a synchronous-compatible URL (used by Alembic)."""
        return (
            self.database_url.replace("+aiosqlite", "")
            .replace("+asyncpg", "")
        )


settings = Settings()
