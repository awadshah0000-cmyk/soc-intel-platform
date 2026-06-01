"""Deterministic incident correlation engine.

Correlates alerts into incidents based on:
* fingerprint matching
* entity overlap (shared IPs, usernames, hostnames)
* configurable time window

Race-condition safety
---------------------
Uses two complementary mechanisms to prevent duplicate-incident creation
under concurrent ingest load:

1. **PostgreSQL advisory locks** (``pg_advisory_xact_lock``) scoped to the
   fingerprint hash — serializes read-then-create for the same fingerprint.

2. **SQLite in-process per-fingerprint locks** (``asyncio.Lock``) — when
   running against SQLite (dev), an in-process ``asyncio.Lock`` keyed by
   fingerprint serialises concurrent correlation attempts within the same
   worker process.  The lock is released by ``release_correlation_lock()``
   which must be called by the caller after ``db.commit()``.

3. ``SELECT ... FOR UPDATE`` on the fingerprint-matched alert row — locks
   the row so entity-overlap correlations block until the first transaction
   commits, preventing duplicate incident creation via entity matching.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from models.alert import Alert
from models.entity import AlertEntityMap, Entity
from models.incident import Incident

from services.observability import CORRELATION_DURATION_SECONDS, CORRELATION_RESULTS_TOTAL


logger = logging.getLogger(__name__)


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


# ── In-process lock registry (SQLite dev environments) ───────────────
# Keyed by fingerprint string; created on-demand by acquire_correlation_lock.
_in_process_locks: dict[str, asyncio.Lock] = {}

# Tracks which locks are currently held by acquire_correlation_lock.
# Used by release_correlation_lock to know which lock to release.
_held_locks: dict[str, asyncio.Lock] = {}


async def acquire_correlation_lock(db: AsyncSession, fingerprint: str) -> None:
    """Acquire a correlation lock scoped to the fingerprint.

    Serialises concurrent correlation attempts for the **same fingerprint**
    to prevent the read-then-create race condition where two simultaneous
    requests both conclude "new incident" and create duplicate incidents.

    **PostgreSQL** (production)
        Uses ``pg_advisory_xact_lock()`` — transaction-scoped, auto-releases
        on commit/rollback.  Works across all worker processes.

    **SQLite** (dev)
        Uses an in-process ``asyncio.Lock`` keyed by fingerprint hash.
        This serialises concurrent correlation attempts within a single
        worker process.  **Must** be paired with ``release_correlation_lock``
        after ``db.commit()`` to prevent deadlocks.

    The lock is best-effort: if it fails (e.g. unsupported database) the
    system degrades gracefully with a warning log rather than hard-failing.
    """
    if not fingerprint:
        return

    try:
        dialect = db.bind.dialect.name if db.bind else "sqlite"
        if dialect == "postgresql":
            # Deterministic hash — Python's built-in hash() is randomized
            # per interpreter run (PYTHONHASHSEED), which would cause
            # different workers to use different lock keys for the same
            # fingerprint, defeating the lock entirely.
            # pg_locks uses signed bigint, so we stay within 63 bits.
            lock_bytes = fingerprint.encode("utf-8")
            lock_key = int(hashlib.sha256(lock_bytes).hexdigest()[:16], 16) % (2**63)
            await db.execute(
                text("SELECT pg_advisory_xact_lock(:key)"),
                {"key": lock_key},
            )
            logger.debug("Acquired advisory lock for fingerprint=%s", fingerprint)
        else:
            # SQLite / dev: use in-process asyncio.Lock per fingerprint
            if fingerprint not in _in_process_locks:
                _in_process_locks[fingerprint] = asyncio.Lock()
            lock = _in_process_locks[fingerprint]
            await lock.acquire()
            _held_locks[fingerprint] = lock
            logger.debug("Acquired in-process lock for fingerprint=%s", fingerprint)
    except Exception:
        logger.warning(
            "Failed to acquire correlation advisory lock (non-fatal) "
            "for fingerprint=%s", fingerprint,
            exc_info=True,
        )


def release_correlation_lock(db: AsyncSession | None, fingerprint: str) -> None:
    """Release a previously acquired in-process correlation lock.

    Only relevant for SQLite/dev environments where an ``asyncio.Lock``
    was acquired by ``acquire_correlation_lock``.

    For PostgreSQL this is a no-op — the advisory lock auto-releases on
    transaction commit/rollback.

    **Must** be called after ``db.commit()`` when running on SQLite to
    prevent deadlocking subsequent requests for the same fingerprint.
    Safe to call even if the lock was never acquired (no-op).
    """
    if not fingerprint:
        return

    try:
        if db is not None:
            dialect = db.bind.dialect.name if db.bind else "sqlite"
            if dialect == "postgresql":
                return  # advisory lock auto-releases

        lock = _held_locks.pop(fingerprint, None)
        if lock is not None and lock.locked():
            lock.release()
            logger.debug("Released in-process lock for fingerprint=%s", fingerprint)
    except Exception:
        logger.warning(
            "Failed to release correlation lock (non-fatal) "
            "for fingerprint=%s", fingerprint,
            exc_info=True,
        )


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
    # Acquire advisory lock scoped to the fingerprint to serialise
    # concurrent correlation attempts (PostgreSQL only; SQLite no-op).
    await acquire_correlation_lock(db, fingerprint)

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
        # Apply FOR UPDATE only on PostgreSQL (SQLite is single-writer,
        # and older SQLite versions would error on the syntax).
        _dialect = db.bind.dialect.name if db.bind else "sqlite"
        if _dialect == "postgresql":
            stmt = stmt.with_for_update()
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
