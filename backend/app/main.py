"""SOC Intel Platform — FastAPI Backend Entry Point."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler as slowapi_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from sqlalchemy import text

from api import (
    activity_router,
    analytics_router,
    assignment_router,
    attachment_router,
    auth_router,
    audit_router,
    comment_router,
    decision_router,
    dlq_router,
    entity_router,
    escalation_router,
    incident_router,
    ingest_router,
    investigation_router,
    jira_router,
    notification_router,
    realtime_router,
    search_router,
    sla_router,
    soar_router,
    timeline_router,
)
from core.config import settings
from core.logging import setup_logging
from db.session import engine, init_db
from services.ratelimit import limiter
from services.notification import init_notification_service
from services.observability.metrics import (
    APP_INFO,
    SYSTEM_HEALTH,
    DLQ_SIZE,
    RATE_LIMIT_HITS_TOTAL,
    INCIDENT_QUEUE_DEPTH,
)
from services.observability.middleware import setup_prometheus_middleware


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Startup and shutdown lifecycle.

    In production (DEBUG=False), tables are managed via Alembic
    migrations — auto-create is disabled.  In development, ``init_db``
    creates tables for convenience.
    """
    setup_logging(debug=settings.debug)
    # Startup: create tables only in dev mode (Alembic handles prod)
    if settings.debug:
        await init_db()
        logger.info("Dev mode: auto-created tables via init_db()")
    else:
        logger.info("Production mode: skipping auto-create — use Alembic migrations")

    # Initialize notification service
    init_notification_service(
        slack_webhook_url=settings.slack_webhook_url or None,
        slack_default_channel=settings.slack_default_channel or None,
        smtp_host=settings.smtp_host or None,
        smtp_port=settings.smtp_port,
        smtp_user=settings.smtp_user or None,
        smtp_password=settings.smtp_password or None,
        smtp_from=settings.smtp_from or None,
    )

    # ── Set application info metric ───────────────────────────────────
    APP_INFO.info({
        "name": settings.app_name,
        "version": "0.1.0",
        "python": __import__("sys").version,
    })

    yield
    # Shutdown: dispose the DB engine
    await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Enterprise-grade SOC Intelligence Platform",
    lifespan=lifespan,
)

# ── Rate limiting (disabled in test mode) ──────────────────────────────
import os as _os

if _os.environ.get("SOC_TESTING") != "true":
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, slowapi_handler)
    app.add_middleware(SlowAPIMiddleware)

    # ── Rate-limit hit counter (only relevant when middleware is active) ──
    @app.middleware("http")
    async def count_rate_limit_hits(request: Request, call_next):
        """Count rate-limit violations via Prometheus metric."""
        response = await call_next(request)
        if response.status_code == 429:
            RATE_LIMIT_HITS_TOTAL.labels(route=request.url.path).inc()
        return response
else:
    import logging as _logging
    _logging.getLogger(__name__).info("Rate limiting disabled: SOC_TESTING=true")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.cors_origins],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Prometheus HTTP metrics middleware ────────────────────────────────
setup_prometheus_middleware(app)

# ── Audit middleware ─────────────────────────────────────────────────
@app.middleware("http")
async def capture_audit_context(request: Request, call_next):
    """Capture request metadata for the audit trail before the handler runs."""
    # Harvest IP (respecting X-Forwarded-For) and user agent
    forwarded = request.headers.get("X-Forwarded-For")
    ip_address = forwarded.split(",")[0].strip() if forwarded else (
        request.client.host if request.client else None
    )
    user_agent = request.headers.get("user-agent")
    request.state.audit_context = {
        "ip_address": ip_address,
        "user_agent": user_agent,
    }
    response = await call_next(request)
    return response


# ── Register API routes ───────────────────────────────────────────────
app.include_router(activity_router)
app.include_router(analytics_router)
app.include_router(assignment_router)
app.include_router(attachment_router)
app.include_router(auth_router)
app.include_router(audit_router)
app.include_router(comment_router)
app.include_router(dlq_router)
app.include_router(ingest_router)
app.include_router(investigation_router)
app.include_router(jira_router)
app.include_router(decision_router)
app.include_router(entity_router)
app.include_router(notification_router)
app.include_router(incident_router)
app.include_router(realtime_router)
app.include_router(search_router)
app.include_router(escalation_router)
app.include_router(sla_router)
app.include_router(soar_router)
app.include_router(timeline_router)


# ── Prometheus metrics endpoint ───────────────────────────────────────
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from starlette.responses import Response


@app.get("/metrics")
async def metrics_endpoint() -> Response:
    """Prometheus metrics scrape endpoint.

    Returns all registered metrics in Prometheus plain-text format.
    """
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )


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

    Also updates Prometheus health gauges for each component.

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

    # ── Update Prometheus health gauges ───────────────────────────────
    SYSTEM_HEALTH.labels(component="database").set(1 if db_ok else 0)
    SYSTEM_HEALTH.labels(component="redis").set(1 if redis_ok else 0)
    SYSTEM_HEALTH.labels(component="celery").set(1 if celery_ok else 0)

    # ── Report open incident count as a queue-depth indicator ─────────
    try:
        from sqlalchemy import select as _select, func as _func
        from models.incident import Incident
        from db.session import async_session as _async_session

        async with _async_session() as _sess:
            _count_result = await _sess.execute(
                _select(_func.count(Incident.id)).where(
                    Incident.status.in_(["open", "under_investigation"])
                )
            )
            open_count = _count_result.scalar() or 0
            await _sess.close()
        INCIDENT_QUEUE_DEPTH.set(open_count)
    except Exception:
        pass

    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else f"unreachable: {db_error}",
        "redis": "connected" if redis_ok else "unreachable",
        "celery": "configured" if celery_ok else "unavailable",
    }
