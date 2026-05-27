"""Deterministic incident correlation engine.

Correlates alerts into incidents based on:
* fingerprint matching
* entity overlap (shared IPs, usernames, hostnames)
* configurable time window
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.alert import Alert
from models.entity import AlertEntityMap, Entity
from models.incident import Incident

from services.observability import CORRELATION_DURATION_SECONDS, CORRELATION_RESULTS_TOTAL


# Default correlation window — alerts sharing entities within this window
# are grouped into the same incident.
CORRELATION_WINDOW_MINUTES = 15


@dataclass
class CorrelationResult:
    """Result of the correlation check."""

    matched_incident_id: str | None
    matched_incident: Incident | None
    is_new_incident: bool

    @property
    def result_type(self) -> str:
        """Return a label describing how this result was reached."""
        if self.is_new_incident:
            return "new_incident"
        if self.matched_incident_id:
            return "match_existing"
        return "new_incident"


async def correlate_for_incident(
    db: AsyncSession,
    fingerprint: str,
    entity_ids: list[str],
    event_timestamp: datetime | None = None,
    window_minutes: int = CORRELATION_WINDOW_MINUTES,
) -> CorrelationResult:
    """Determine whether an alert should join an existing incident.

    Strategy (in priority order):
    1. **Fingerprint match** — if the same fingerprint exists on an open
       incident within the time window, attach to it.
    2. **Entity overlap** — if the alert shares entities with an open
       incident within the time window, attach to it.
    3. **New incident** — otherwise, signal that a new incident should be
       created.

    Returns a ``CorrelationResult`` with the matched incident (if any).
    """
    _start = time.monotonic()
    now = event_timestamp or datetime.now(timezone.utc)
    window_start = now - timedelta(minutes=window_minutes)

    # Result object updated by each strategy
    result: CorrelationResult | None = None

    # ── Strategy 1: fingerprint match ─────────────────────────────────
    if result is None and fingerprint:
        stmt = (
            select(Alert)
            .where(Alert.fingerprint == fingerprint)
            .where(Alert.created_at >= window_start)
            .where(Alert.created_at <= now)
            .order_by(Alert.created_at.desc())
            .limit(1)
        )
        r = await db.execute(stmt)
        match = r.scalar_one_or_none()

        if match and match.incident_id:
            incident_stmt = select(Incident).where(Incident.id == match.incident_id)
            incident_result = await db.execute(incident_stmt)
            incident = incident_result.scalar_one_or_none()
            if incident and incident.status == "open":
                result = CorrelationResult(
                    matched_incident_id=incident.id,
                    matched_incident=incident,
                    is_new_incident=False,
                )

    # ── Strategy 2: entity overlap ────────────────────────────────────
    if result is None and entity_ids:
        overlap_stmt = (
            select(Alert.id)
            .join(AlertEntityMap, AlertEntityMap.alert_id == Alert.id)
            .where(AlertEntityMap.entity_id.in_(entity_ids))
            .where(Alert.created_at >= window_start)
            .where(Alert.created_at <= now)
            .distinct()
            .limit(5)
        )
        overlap_result = await db.execute(overlap_stmt)
        overlapping_alert_ids = [row[0] for row in overlap_result.fetchall()]

        for alert_id in overlapping_alert_ids:
            alert_stmt = select(Alert).where(Alert.id == alert_id)
            alert_result = await db.execute(alert_stmt)
            alert = alert_result.scalar_one_or_none()
            if alert and alert.incident_id:
                inc_stmt = select(Incident).where(Incident.id == alert.incident_id)
                inc_result = await db.execute(inc_stmt)
                incident = inc_result.scalar_one_or_none()
                if incident and incident.status == "open":
                    result = CorrelationResult(
                        matched_incident_id=incident.id,
                        matched_incident=incident,
                        is_new_incident=False,
                    )
                    break

    # ── No match — caller should create a new incident ────────────────
    if result is None:
        result = CorrelationResult(
            matched_incident_id=None,
            matched_incident=None,
            is_new_incident=True,
        )

    # ── Record correlation metrics (always runs once) ─────────────────
    CORRELATION_DURATION_SECONDS.observe(time.monotonic() - _start)
    CORRELATION_RESULTS_TOTAL.labels(result_type=result.result_type).inc()

    return result
