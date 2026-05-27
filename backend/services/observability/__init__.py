"""Observability infrastructure — Prometheus metrics, health gauges, and timing utilities.

Design
=======
All Prometheus metrics are defined in ``metrics.py`` as module-level
singletons so any subsystem can ``from services.observability.metrics import ...``
and increment/observe without coupling to a service instance.

Timing helpers
--------------
``track_duration`` — async context manager for histogram timing::

    from services.observability import track_duration

    async with track_duration(MY_HISTOGRAM, {"step": "normalize"}):
        await do_something()
"""

from __future__ import annotations

from contextlib import asynccontextmanager
import time
from collections.abc import AsyncGenerator

from prometheus_client import Histogram


@asynccontextmanager
async def track_duration(
    histogram: Histogram,
    labels: dict[str, str] | None = None,
) -> AsyncGenerator[None, None]:
    """Async context manager that observes the duration of the wrapped block.

    Usage::

        from services.observability import track_duration
        from services.observability.metrics import PIPELINE_STEP_DURATION_SECONDS

        async with track_duration(PIPELINE_STEP_DURATION_SECONDS, {"step": "normalize"}):
            await normalize(...)
    """
    start = time.monotonic()
    try:
        yield
    finally:
        duration = time.monotonic() - start
        if labels:
            histogram.labels(**labels).observe(duration)
        else:
            histogram.observe(duration)


# ── Explicit re-exports for convenience ───────────────────────────────
from services.observability.metrics import (
    AI_ENRICHMENT_DURATION_SECONDS,
    AI_ENRICHMENT_TOTAL,
    AI_TOKENS_CONSUMED_TOTAL,
    APP_INFO,
    AUTH_OPERATIONS_TOTAL,
    CORRELATION_DURATION_SECONDS,
    CORRELATION_RESULTS_TOTAL,
    DLQ_ENTRIES_TOTAL,
    DLQ_RESOLVED_TOTAL,
    DLQ_SIZE,
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
    INCIDENT_OPERATIONS_TOTAL,
    INCIDENT_QUEUE_DEPTH,
    INGEST_ALERTS_TOTAL,
    INGEST_DURATION_SECONDS,
    INGEST_NEW_INCIDENTS_TOTAL,
    IOC_CACHE_HIT_RATE,
    IOC_CACHE_OPERATIONS_TOTAL,
    IOC_CACHE_SIZE,
    IOC_CHECKS_TOTAL,
    IOC_CONSENSUS_DISTRIBUTION,
    IOC_DURATION_SECONDS,
    NOTIFICATIONS_BY_EVENT,
    NOTIFICATIONS_TOTAL,
    PIPELINE_STEP_DURATION_SECONDS,
    RATE_LIMIT_HITS_TOTAL,
    SCORING_DISTRIBUTION,
    SCORING_DURATION_SECONDS,
    SYSTEM_HEALTH,
    WS_CONNECTIONS_ACTIVE,
    WS_CONNECTIONS_TOTAL,
    WS_MESSAGES_BROADCAST_TOTAL,
)

__all__ = [
    "track_duration",
    # Metrics
    "AI_ENRICHMENT_DURATION_SECONDS",
    "AI_ENRICHMENT_TOTAL",
    "AI_TOKENS_CONSUMED_TOTAL",
    "APP_INFO",
    "AUTH_OPERATIONS_TOTAL",
    "CORRELATION_DURATION_SECONDS",
    "CORRELATION_RESULTS_TOTAL",
    "DLQ_ENTRIES_TOTAL",
    "DLQ_RESOLVED_TOTAL",
    "DLQ_SIZE",
    "HTTP_REQUEST_DURATION_SECONDS",
    "HTTP_REQUESTS_TOTAL",
    "INCIDENT_OPERATIONS_TOTAL",
    "INCIDENT_QUEUE_DEPTH",
    "INGEST_ALERTS_TOTAL",
    "INGEST_DURATION_SECONDS",
    "INGEST_NEW_INCIDENTS_TOTAL",
    "IOC_CACHE_HIT_RATE",
    "IOC_CACHE_OPERATIONS_TOTAL",
    "IOC_CACHE_SIZE",
    "IOC_CHECKS_TOTAL",
    "IOC_CONSENSUS_DISTRIBUTION",
    "IOC_DURATION_SECONDS",
    "NOTIFICATIONS_BY_EVENT",
    "NOTIFICATIONS_TOTAL",
    "PIPELINE_STEP_DURATION_SECONDS",
    "RATE_LIMIT_HITS_TOTAL",
    "SCORING_DISTRIBUTION",
    "SCORING_DURATION_SECONDS",
    "SYSTEM_HEALTH",
    "WS_CONNECTIONS_ACTIVE",
    "WS_CONNECTIONS_TOTAL",
    "WS_MESSAGES_BROADCAST_TOTAL",
]

