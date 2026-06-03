"""Application configuration via environment variables."""

from pydantic import model_validator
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

    # ── OpenRouter / AI Enrichment ────────────────────────────────────────
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "openai/gpt-4o-mini"
    openrouter_timeout_seconds: int = 30
    openrouter_max_tokens: int = 512

    # ── Threat Intel APIs ──────────────────────────────────────────────────
    virustotal_api_key: str = ""
    abuseipdb_api_key: str = ""
    otx_api_key: str = ""
    urlscan_api_key: str = ""

    # ── Notifications ────────────────────────────────────────────────────
    slack_webhook_url: str = ""
    slack_default_channel: str = "#soc-alerts"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "soc@localhost"

    # ── Rate Limiting ─────────────────────────────────────────────────────
    # Auth endpoints (login/register) get the strictest limit.
    rate_limit_auth: str = "5/minute"
    # Ingest and decision endpoints get a moderate limit.
    rate_limit_ingest: str = "30/minute"
    # General API endpoints.
    rate_limit_default: str = "60/minute"

    # ── Jira Integration ─────────────────────────────────────────────────
    jira_url: str = ""
    jira_email: str = ""
    jira_api_token: str = ""
    jira_default_project_key: str = "SOC"
    jira_default_issue_type: str = "task"

    # ── Attachments ──────────────────────────────────────────────────────
    upload_dir: str = "uploads/attachments"
    max_upload_size_mb: int = 50
    allowed_mime_types: str = (
        "image/png,image/jpeg,image/gif,image/webp,application/pdf,"
        "text/plain,text/csv,application/json,application/octet-stream"
    )

    # ── Application ───────────────────────────────────────────────────────
    app_name: str = "SOC Intel Platform"
    debug: bool = False
    cors_origins: str = "http://localhost:3000"  # No wildcard in production — set to specific origin(s)

    model_config = {"env_file": ".env", "case_sensitive": False}

    @model_validator(mode="after")
    def _validate_jwt_secret(self) -> "Settings":
        """Gate startup on a properly configured JWT signing secret.

        Raises ``EnvironmentError`` (hard crash) if the secret is empty
        or still set to the default placeholder. This prevents accidental
        deployment with a trivially guessable signing key.
        """
        if not self.jwt_secret:
            raise EnvironmentError(
                "JWT_SECRET is empty — set a strong secret via the "
                "environment variable or a .env file before starting the server."
            )
        if self.jwt_secret == "change-me-in-production":
            raise EnvironmentError(
                "JWT_SECRET is still set to the default placeholder "
                "'change-me-in-production'. Generate a unique, strong secret "
                "and set it via the JWT_SECRET environment variable."
            )
        return self

    @property
    def database_url_sync(self) -> str:
        """Return a synchronous-compatible URL (used by Alembic)."""
        return (
            self.database_url.replace("+aiosqlite", "")
            .replace("+asyncpg", "")
        )


settings = Settings()
