"""Deterministic timeline clustering engine.

Analyses alert/entity patterns over time to detect:

* ``burst`` — multiple alerts from the same source in a short window
* ``spread`` — same entity appearing across many distinct incidents
* ``repeated_failure`` — same entity type recurring frequently
* ``distributed_scan`` — multiple IPs targeting the same entity/alert
* ``cross_source`` — same entity appearing across different SIEM sources

All detection is deterministic (no ML, no AI, no randomness).
Every cluster includes a human-readable explanation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any


# ── Configuration ─────────────────────────────────────────────────────

BURST_WINDOW_MINUTES = 10
BURST_MIN_ALERTS = 3
SPREAD_MIN_INCIDENTS = 3
REPEATED_FAILURE_MIN_COUNT = 5
DISTRIBUTED_SCAN_MIN_IPS = 3
CROSS_SOURCE_MIN_SOURCES = 2


@dataclass
class TimelineCluster:
    """A detected pattern/cluster in the alert timeline."""

    cluster_type: str  # burst | spread | repeated_failure | distributed_scan | cross_source
    label: str
    description: str
    confidence: float  # 0.0 - 1.0
    entities_involved: list[str] = field(default_factory=list)
    incident_ids: list[str] = field(default_factory=list)
    alert_ids: list[str] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)


# ── Alert shape for clustering ────────────────────────────────────────


@dataclass
class AlertEntry:
    """Minimal alert representation for clustering."""

    id: str
    source: str
    severity: str
    title: str | None
    fingerprint: str | None
    incident_id: str | None
    created_at: datetime | None
    entity_values: list[str] = field(default_factory=list)
    entity_types: list[str] = field(default_factory=list)


# ── Detectors ─────────────────────────────────────────────────────────


def detect_burst(alerts: list[AlertEntry]) -> list[TimelineCluster]:
    """Detect bursts: multiple alerts from the same source in a short window.

    A burst is identified when ``BURST_MIN_ALERTS`` or more alerts from
    the same source appear within ``BURST_WINDOW_MINUTES``.
    """
    clusters: list[TimelineCluster] = []
    # Sort by timestamp ascending
    sorted_alerts = sorted(
        [a for a in alerts if a.created_at],
        key=lambda a: a.created_at,  # type: ignore[arg-type]
    )

    # Group by source and check time windows
    from collections import defaultdict

    source_alerts: dict[str, list[AlertEntry]] = defaultdict(list)
    for alert in sorted_alerts:
        source_alerts[alert.source].append(alert)

    for source, group in source_alerts.items():
        if len(group) < BURST_MIN_ALERTS:
            continue

        # Slide a window across the group
        for i in range(len(group) - BURST_MIN_ALERTS + 1):
            window = group[i : i + BURST_MIN_ALERTS]
            window_start = window[0].created_at
            window_end = window[-1].created_at
            if window_start and window_end and (window_end - window_start) <= timedelta(
                minutes=BURST_WINDOW_MINUTES
            ):
                entities = set()
                incident_ids = set()
                alert_ids = []
                for a in window:
                    entities.update(a.entity_values)
                    if a.incident_id:
                        incident_ids.add(a.incident_id)
                    alert_ids.append(a.id)

                confidence = min(1.0, len(window) / 10.0)
                clusters.append(
                    TimelineCluster(
                        cluster_type="burst",
                        label=f"Alert burst from {source}",
                        description=(
                            f"{len(window)} alerts from '{source}' within "
                            f"{(window_end - window_start).total_seconds():.0f}s "
                            f"({BURST_WINDOW_MINUTES}-min window). Possible coordinated activity."
                        ),
                        confidence=round(confidence, 2),
                        entities_involved=sorted(entities),
                        incident_ids=sorted(incident_ids),
                        alert_ids=alert_ids,
                        evidence={
                            "source": source,
                            "alert_count": len(window),
                            "window_seconds": (window_end - window_start).total_seconds(),
                            "alert_ids": alert_ids,
                        },
                    )
                )
                # Only report the first burst per source to avoid noise
                break

    return clusters


def detect_spread(alerts: list[AlertEntry]) -> list[TimelineCluster]:
    """Detect spread: same entity appearing across many distinct incidents.

    An entity appearing in ``SPREAD_MIN_INCIDENTS`` or more incidents
    suggests lateral movement or persistent threat activity.
    """
    from collections import Counter, defaultdict

    entity_incidents: dict[str, set[str]] = defaultdict(set)
    entity_alerts: dict[str, list[str]] = defaultdict(list)

    for alert in alerts:
        for entity_value in alert.entity_values:
            if alert.incident_id:
                entity_incidents[entity_value].add(alert.incident_id)
            entity_alerts[entity_value].append(alert.id)

    clusters: list[TimelineCluster] = []
    for entity_value, incident_ids in entity_incidents.items():
        if len(incident_ids) >= SPREAD_MIN_INCIDENTS:
            confidence = min(1.0, len(incident_ids) / 10.0)
            clusters.append(
                TimelineCluster(
                    cluster_type="spread",
                    label=f"Entity spread: {entity_value[:60]}",
                    description=(
                        f"Entity '{entity_value}' appears in {len(incident_ids)} distinct "
                        f"incidents — suggesting lateral movement or persistent activity."
                    ),
                    confidence=round(confidence, 2),
                    entities_involved=[entity_value],
                    incident_ids=sorted(incident_ids),
                    alert_ids=entity_alerts[entity_value],
                    evidence={
                        "entity_value": entity_value,
                        "incident_count": len(incident_ids),
                        "incident_ids": sorted(incident_ids),
                    },
                )
            )

    return clusters


def detect_repeated_failure(alerts: list[AlertEntry]) -> list[TimelineCluster]:
    """Detect repeated failures: same entity type recurring frequently.

    When the same entity type (e.g., 'username', 'ip') appears in many
    alerts, it may indicate a brute-force or scanning pattern.
    """
    from collections import Counter

    type_count: Counter[str] = Counter()
    type_entities: dict[str, set[str]] = {}
    type_alerts: dict[str, list[str]] = {}

    for alert in alerts:
        for i, entity_type in enumerate(alert.entity_types):
            type_count[entity_type] += 1
            if entity_type not in type_entities:
                type_entities[entity_type] = set()
                type_alerts[entity_type] = []
            if i < len(alert.entity_values):
                type_entities[entity_type].add(alert.entity_values[i])
            type_alerts[entity_type].append(alert.id)

    clusters: list[TimelineCluster] = []
    for entity_type, count in type_count.most_common():
        if count >= REPEATED_FAILURE_MIN_COUNT:
            confidence = min(1.0, count / 20.0)
            clusters.append(
                TimelineCluster(
                    cluster_type="repeated_failure",
                    label=f"Repeated {entity_type} activity",
                    description=(
                        f"Entity type '{entity_type}' appears in {count} alerts "
                        f"({len(type_entities.get(entity_type, set()))} unique values). "
                        f"Possible brute-force or scanning pattern."
                    ),
                    confidence=round(confidence, 2),
                    entities_involved=sorted(type_entities.get(entity_type, set())),
                    alert_ids=type_alerts.get(entity_type, []),
                    evidence={
                        "entity_type": entity_type,
                        "alert_count": count,
                        "unique_values": len(type_entities.get(entity_type, set())),
                        "values": sorted(type_entities.get(entity_type, set()))[:20],
                    },
                )
            )

    return clusters


def detect_distributed_scan(alerts: list[AlertEntry]) -> list[TimelineCluster]:
    """Detect distributed scans: multiple IPs targeting the same pattern.

    When ``DISTRIBUTED_SCAN_MIN_IPS`` or more distinct IPs appear across
    alerts sharing the same source, it suggests a distributed scan.
    """
    from collections import defaultdict

    source_ips: dict[str, set[str]] = defaultdict(set)
    source_alert_ids: dict[str, list[str]] = defaultdict(list)

    for alert in alerts:
        ips = [
            v
            for i, v in enumerate(alert.entity_values)
            if i < len(alert.entity_types) and alert.entity_types[i] == "ip"
        ]
        if ips:
            source_ips[alert.source].update(ips)
            source_alert_ids[alert.source].append(alert.id)

    clusters: list[TimelineCluster] = []
    for source, ips in source_ips.items():
        if len(ips) >= DISTRIBUTED_SCAN_MIN_IPS:
            confidence = min(1.0, len(ips) / 20.0)
            clusters.append(
                TimelineCluster(
                    cluster_type="distributed_scan",
                    label=f"Distributed scan detected from {len(ips)} IPs",
                    description=(
                        f"{len(ips)} distinct IP addresses detected across alerts "
                        f"from source '{source}'. Possible distributed scan or "
                        f"coordinated attack."
                    ),
                    confidence=round(confidence, 2),
                    entities_involved=sorted(ips),
                    alert_ids=source_alert_ids[source],
                    evidence={
                        "source": source,
                        "ip_count": len(ips),
                        "ips": sorted(ips)[:50],
                    },
                )
            )

    return clusters


def detect_cross_source(alerts: list[AlertEntry]) -> list[TimelineCluster]:
    """Detect cross-source activity: same entity across different SIEM sources.

    When an entity appears in alerts from ``CROSS_SOURCE_MIN_SOURCES``
    or more distinct SIEM sources, it indicates broad-signal activity.
    """
    from collections import defaultdict

    entity_sources: dict[str, set[str]] = defaultdict(set)
    entity_alerts: dict[str, list[str]] = defaultdict(list)

    for alert in alerts:
        for entity_value in alert.entity_values:
            entity_sources[entity_value].add(alert.source)
            entity_alerts[entity_value].append(alert.id)

    clusters: list[TimelineCluster] = []
    for entity_value, sources in entity_sources.items():
        if len(sources) >= CROSS_SOURCE_MIN_SOURCES:
            confidence = min(1.0, len(sources) / 5.0)
            clusters.append(
                TimelineCluster(
                    cluster_type="cross_source",
                    label=f"Cross-source entity: {entity_value[:60]}",
                    description=(
                        f"Entity '{entity_value}' detected across {len(sources)} "
                        f"SIEM sources ({', '.join(sorted(sources))}). "
                        f"Broad-signal activity warrants investigation."
                    ),
                    confidence=round(confidence, 2),
                    entities_involved=[entity_value],
                    alert_ids=entity_alerts[entity_value],
                    evidence={
                        "entity_value": entity_value,
                        "source_count": len(sources),
                        "sources": sorted(sources),
                    },
                )
            )

    return clusters


# ── Orchestrator ──────────────────────────────────────────────────────


def analyze_timeline(alerts: list[AlertEntry]) -> list[TimelineCluster]:
    """Run all cluster detectors and return merged, sorted results.

    All detectors are deterministic and independent — they run in
    parallel conceptually but execute sequentially (no side effects).
    Results are sorted by descending confidence.

    Returns:
        List of detected ``TimelineCluster`` objects.
    """
    clusters: list[TimelineCluster] = []

    clusters.extend(detect_burst(alerts))
    clusters.extend(detect_spread(alerts))
    clusters.extend(detect_repeated_failure(alerts))
    clusters.extend(detect_distributed_scan(alerts))
    clusters.extend(detect_cross_source(alerts))

    # Sort by confidence descending
    clusters.sort(key=lambda c: c.confidence, reverse=True)

    return clusters
