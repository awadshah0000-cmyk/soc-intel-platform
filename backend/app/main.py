"""SOC Intel Platform — FastAPI Backend Entry Point."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from sqlalchemy import text

from api import (
    auth_router,
    decision_router,
    dlq_router,
    entity_router,
    incident_router,
    ingest_router,
    investigation_router,
    realtime_router,
)
from core.config import settings
from core.logging import setup_logging
from db.session import engine, init_db


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Startup and shutdown lifecycle."""
    setup_logging(debug=settings.debug)
    # Startup: create tables if they don't exist (dev-friendly)
    await init_db()
    yield
    # Shutdown: dispose the DB engine
    await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Enterprise-grade SOC Intelligence Platform",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.cors_origins],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Register API routes ───────────────────────────────────────────────
app.include_router(auth_router)
app.include_router(dlq_router)
app.include_router(ingest_router)
app.include_router(investigation_router)
app.include_router(decision_router)
app.include_router(entity_router)
app.include_router(incident_router)
app.include_router(realtime_router)


def _check_redis() -> bool:
    """Attempt to connect to Redis. Returns True if reachable."""
    try:
        import redis as redis_lib  # type: ignore[import-untyped]
        r = redis_lib.from_url(settings.redis_url, socket_connect_timeout=2)
        r.ping()
        r.close()
        return True
    except Exception:
        return False


def _check_celery() -> bool:
    """Verify Celery app configuration is loadable."""
    try:
        from workers.celery_app import celery_app  # noqa: F401
        return True
    except Exception:
        return False


@app.get("/health")
async def health_check():
    """Health check endpoint — verifies service, DB, Redis, and Celery.

    Returns:
        * ``status``: ``ok`` if DB is reachable, ``degraded`` otherwise.
        * ``database``: ``connected`` or error detail.
        * ``redis``: ``connected`` or ``unreachable`` (best-effort).
        * ``celery``: ``configured`` or ``unavailable`` (best-effort).
    """
    db_ok = False
    db_error: str | None = None
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            db_ok = True
    except Exception as exc:
        db_error = str(exc)

    redis_ok = _check_redis()
    celery_ok = _check_celery()

    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else f"unreachable: {db_error}",
        "redis": "connected" if redis_ok else "unreachable",
        "celery": "configured" if celery_ok else "unavailable",
    }
