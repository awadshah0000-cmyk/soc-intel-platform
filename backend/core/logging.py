"""Structured logging configuration for the SOC Intel Platform.

Provides JSON-ready structured logging with event-type markers.
Key events (ingest, enrichment, decisions, auth, DLQ) include
structured ``extra`` context that can be consumed by log aggregators.

Usage::

    logger.info("Alert ingested", extra={
        "event": "ingest.complete",
        "alert_id": alert.id,
        "source": alert.source,
    })
"""

import json
import logging
import sys


class StructuredFormatter(logging.Formatter):
    """Formatter that preserves structured extra fields.

    For log records with an ``event`` key in ``extra``, the formatter
    appends a JSON suffix with the structured context.
    """

    def format(self, record: logging.LogRecord) -> str:
        base = super().format(record)
        # Extract structured fields that were passed via extra={...}
        structured_keys = {
            "event", "alert_id", "incident_id", "entity_id",
            "source", "action", "user_id", "role", "error",
            "ioc_value", "verdict", "dlq_id",
            "model", "tokens", "latency_ms", "http_status",
        }
        extra = {}
        for key in structured_keys:
            val = getattr(record, key, None)
            if val is not None:
                extra[key] = val
        if extra:
            return f"{base} {json.dumps(extra)}"
        return base


def setup_logging(debug: bool = False) -> None:
    """Configure structured logging for both app and Celery workers.

    In production this should be replaced with a JSON-logging handler
    (e.g. structlog or python-json-logger) for log-aggregation pipelines.
    """
    level = logging.DEBUG if debug else logging.INFO

    formatter = StructuredFormatter(
        fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    handler.setFormatter(formatter)

    # Root logger
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()
    root.addHandler(handler)

    # Keep noisy libs quiet
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("aiosqlite").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("celery").setLevel(logging.WARNING)

    # Register structured loggers for key subsystems
    _configure_subsystem_loggers()


def _configure_subsystem_loggers() -> None:
    """Configure loggers for key subsystems to avoid noisy output."""
    for name in (
        "services.ioc",
        "services.dlq",
        "services.auth",
        "services.ai",
        "api.routes.ingest",
        "api.routes.decisions",
    ):
        logger = logging.getLogger(name)
        logger.setLevel(logging.INFO)


# ── Helper to add structured context ──────────────────────────────────


def log_event(
    logger: logging.Logger,
    level: int,
    message: str,
    **kwargs,
) -> None:
    """Log a structured event with extra context as keyword arguments.

    Example::

        log_event(logger, logging.INFO, "Alert ingested",
                  event="ingest.complete",
                  alert_id=alert.id,
                  source=alert.source)
    """
    logger.log(level, message, extra=kwargs)
