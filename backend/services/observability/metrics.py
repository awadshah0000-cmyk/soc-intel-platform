"""Centralized Prometheus metric definitions.

Every subsystem metric lives here so we have a single source of truth
for metric names, labels, and documentation.  Subsystems import the
specific counters / histograms / gauges they need.

Naming convention
==================
All metrics use the ``soc_`` prefix (SOC Intel Platform) and follow
Prometheus/Grafana best practices:

    ``soc_<subsystem>_<noun>[_<verb>]_<unit>``

* Counters end with ``_total``.
* Histograms end with ``_seconds``, ``_count``, or ``_bytes``.
* Gauges end with ``_active``, ``_size``, etc.
"""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram, Info

# ═══════════════════════════════════════════════════════════════════════
# Application info
# ═══════════════════════════════════════════════════════════════════════

APP_INFO = Info("soc_app", "SOC Intel Platform application info")

# ═══════════════════════════════════════════════════════════════════════
# HTTP / API layer
# ═══════════════════════════════════════════════════════════════════════

HTTP_REQUESTS_TOTAL = Counter(
    "soc_http_requests_total",
    "Total HTTP requests by method, route, and response status",
    ["method", "route", "status"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "soc_http_request_duration_seconds",
    "HTTP request duration in seconds by method and route",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

# ═══════════════════════════════════════════════════════════════════════
# Ingestion pipeline
# ═══════════════════════════════════════════════════════════════════════

INGEST_ALERTS_TOTAL = Counter(
    "soc_ingest_alerts_total",
    "Total alerts ingested by source, severity, and result (success/error)",
    ["source", "severity", "result"],
)

INGEST_DURATION_SECONDS = Histogram(
    "soc_ingest_duration_seconds",
    "End-to-end ingestion pipeline duration in seconds by source",
    ["source"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

INGEST_NEW_INCIDENTS_TOTAL = Counter(
    "soc_ingest_new_incidents_total",
    "Total new incidents created during ingestion",
    ["severity"],
)

# ═══════════════════════════════════════════════════════════════════════
# Correlation engine
# ═══════════════════════════════════════════════════════════════════════

CORRELATION_DURATION_SECONDS = Histogram(
    "soc_correlation_duration_seconds",
    "Incident correlation duration in seconds",
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5),
)

CORRELATION_RESULTS_TOTAL = Counter(
    "soc_correlation_results_total",
    "Correlation results by type (new_incident, fingerprint_match, entity_overlap)",
    ["result_type"],
)

# ═══════════════════════════════════════════════════════════════════════
# Triage scoring
# ═══════════════════════════════════════════════════════════════════════

SCORING_DURATION_SECONDS = Histogram(
    "soc_scoring_duration_seconds",
    "Triage scoring computation duration in seconds",
    buckets=(0.0005, 0.001, 0.002, 0.005, 0.01, 0.025, 0.05),
)

SCORING_DISTRIBUTION = Histogram(
    "soc_scoring_distribution",
    "Triage score distribution across all scored events",
    buckets=(0, 10, 25, 40, 55, 70, 85, 95, 100),
)

# ═══════════════════════════════════════════════════════════════════════
# IOC enrichment
# ═══════════════════════════════════════════════════════════════════════

IOC_CHECKS_TOTAL = Counter(
    "soc_ioc_checks_total",
    "Total IOC lookups by source and verdict",
    ["source", "verdict"],
)

IOC_DURATION_SECONDS = Histogram(
    "soc_ioc_duration_seconds",
    "Duration of IOC check against a single source per IOC value in seconds",
    ["source"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

IOC_CACHE_OPERATIONS_TOTAL = Counter(
    "soc_ioc_cache_operations_total",
    "IOC cache operations by type (hit, miss, set)",
    ["operation_type"],
)

IOC_CACHE_SIZE = Gauge(
    "soc_ioc_cache_size",
    "Current size of the IOC in-memory cache",
)

IOC_CACHE_HIT_RATE = Gauge(
    "soc_ioc_cache_hit_rate",
    "Current IOC cache hit rate as a percentage (0-100)",
)

IOC_CONSENSUS_DISTRIBUTION = Counter(
    "soc_ioc_consensus_distribution_total",
    "IOC consensus verdict distribution by verdict",
    ["verdict"],
)

# ═══════════════════════════════════════════════════════════════════════
# AI enrichment
# ═══════════════════════════════════════════════════════════════════════

AI_ENRICHMENT_TOTAL = Counter(
    "soc_ai_enrichment_total",
    "Total AI enrichment calls by result category",
    ["result"],  # success, api_key_unconfigured, timeout, http_error, request_error, parse_error
)

AI_ENRICHMENT_DURATION_SECONDS = Histogram(
    "soc_ai_enrichment_duration_seconds",
    "AI enrichment duration in seconds (successful calls only)",
    buckets=(0.5, 1.0, 2.5, 5.0, 10.0, 20.0, 30.0),
)

AI_TOKENS_CONSUMED_TOTAL = Counter(
    "soc_ai_tokens_consumed_total",
    "Total tokens consumed by AI enrichment by model",
    ["model"],
)

# ═══════════════════════════════════════════════════════════════════════
# WebSocket
# ═══════════════════════════════════════════════════════════════════════

WS_CONNECTIONS_ACTIVE = Gauge(
    "soc_ws_connections_active",
    "Current number of active WebSocket connections",
)

WS_CONNECTIONS_TOTAL = Counter(
    "soc_ws_connections_total",
    "Total WebSocket connection events by type (connect, disconnect)",
    ["event_type"],
)

WS_MESSAGES_BROADCAST_TOTAL = Counter(
    "soc_ws_messages_broadcast_total",
    "Total WebSocket messages successfully broadcast",
)

# ═══════════════════════════════════════════════════════════════════════
# Notification service
# ═══════════════════════════════════════════════════════════════════════

NOTIFICATIONS_TOTAL = Counter(
    "soc_notifications_total",
    "Total notification dispatch attempts by provider and status",
    ["provider", "status"],  # status: success, error, throttled
)

NOTIFICATIONS_BY_EVENT = Counter(
    "soc_notifications_by_event_total",
    "Total notification events by event type",
    ["event_type"],
)

# ═══════════════════════════════════════════════════════════════════════
# Dead Letter Queue
# ═══════════════════════════════════════════════════════════════════════

DLQ_ENTRIES_TOTAL = Counter(
    "soc_dlq_entries_total",
    "Total DLQ entries created by source",
    ["source"],
)

DLQ_RESOLVED_TOTAL = Counter(
    "soc_dlq_resolved_total",
    "Total DLQ entries resolved by method (manual, auto, retry_success, retry_failed)",
    ["method"],
)

DLQ_SIZE = Gauge(
    "soc_dlq_size",
    "Current number of unresolved DLQ entries",
)

# ═══════════════════════════════════════════════════════════════════════
# Pipeline step durations (granular breakdown of the ingest pipeline)
# ═══════════════════════════════════════════════════════════════════════

PIPELINE_STEP_DURATION_SECONDS = Histogram(
    "soc_pipeline_step_duration_seconds",
    "Duration of individual pipeline steps during alert ingestion",
    ["step"],
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5),
)

# ═══════════════════════════════════════════════════════════════════════
# Incident operations
# ═══════════════════════════════════════════════════════════════════════

INCIDENT_OPERATIONS_TOTAL = Counter(
    "soc_incident_operations_total",
    "Total incident lifecycle operations by type",
    ["operation"],  # created, claimed, assigned, escalated, closed, status_updated
)

# ═══════════════════════════════════════════════════════════════════════
# System health
# ═══════════════════════════════════════════════════════════════════════

SYSTEM_HEALTH = Gauge(
    "soc_system_health",
    "System component health — 1 = healthy, 0 = degraded/unreachable",
    ["component"],  # database, redis, celery, cache
)

# ── Incident queue depth ──────────────────────────────────────────────

INCIDENT_QUEUE_DEPTH = Gauge(
    "soc_incident_queue_depth",
    "Number of open/active incidents in the triage queue",
)

# ═══════════════════════════════════════════════════════════════════════
# Authentication & rate limiting
# ═══════════════════════════════════════════════════════════════════════

AUTH_OPERATIONS_TOTAL = Counter(
    "soc_auth_operations_total",
    "Total authentication operations by type and result",
    ["operation", "result"],  # operation: login, register; result: success, failure
)

RATE_LIMIT_HITS_TOTAL = Counter(
    "soc_rate_limit_hits_total",
    "Total rate limit violations by route",
    ["route"],
)
