"""Correlation engine race condition tests.

Verifies that the per-fingerprint correlation lock serialises
concurrent ``correlate_for_incident`` calls and prevents duplicate
incident creation under concurrent load.

Test strategies
---------------
1. **lock_blocks_concurrent** — demonstrates that a second call with
   the same fingerprint blocks until the first call's lock is released
   (uses ``asyncio.create_task`` + explicit ``release_correlation_lock``).

2. **lock_serialises_same_fingerprint** — sequential calls: first
   commits an incident, then the second call matches it (no lock
   contention; verifies the end-to-end match path).

3. **acquire_release_lifecycle** — idempotency and edge cases for
   acquire/release.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import select

from db.session import async_session
from models.alert import Alert
from models.incident import Incident
from services.correlation.correlator import (
    correlate_for_incident,
    acquire_correlation_lock,
    release_correlation_lock,
)


# ── Lock blocks concurrent same-fingerprint calls ──────────────────────


@pytest.mark.asyncio
async def test_correlation_lock_blocks_concurrent():
    """Second concurrent call blocks until the first releases the lock.

    This directly exercises the per-fingerprint lock by:
    1. Calling ``correlate_for_incident`` on session 1 (lock acquired).
    2. Launching a second call on session 2 (should block on lock).
    3. Creating an incident + committing + releasing on session 1.
    4. Observing that session 2's call now completes and **matches**
       session 1's incident (``is_new_incident=False``).
    """
    fingerprint = f"lock-block-{uuid.uuid4().hex[:16]}"

    async with async_session() as s1, async_session() as s2:
        # ── Step 1: s1 acquires the lock ──────────────────────────────
        r1 = await correlate_for_incident(s1, fingerprint=fingerprint, entity_ids=[])
        assert r1.is_new_incident, "First call should see no existing incident"

        # ── Step 2: launch s2 in the background — it should block ─────
        s2_task = asyncio.create_task(
            correlate_for_incident(s2, fingerprint=fingerprint, entity_ids=[])
        )

        # Give the event loop a chance to start the task.
        # s2 should block at acquire_correlation_lock because s1
        # still holds the in-process lock.
        await asyncio.sleep(0.1)
        assert not s2_task.done(), (
            "s2's correlate_for_incident should be blocked on the lock"
        )

        # ── Step 3: s1 creates incident + alert (with fingerprint), commits, releases lock ─
        s1_incident = Incident(title="s1 incident", severity="medium", status="open")
        s1.add(s1_incident)
        await s1.flush()  # materialise s1_incident.id

        s1_alert = Alert(
            source="test",
            severity="medium",
            title="Test alert",
            fingerprint=fingerprint,
            incident_id=s1_incident.id,
        )
        s1.add(s1_alert)
        await s1.commit()
        release_correlation_lock(s1, fingerprint)

        # ── Step 4: s2 should now acquire the lock and match ──────────
        r2 = await asyncio.wait_for(s2_task, timeout=10)
        assert not r2.is_new_incident, (
            "Second call should match the existing incident after lock release, "
            f"but got is_new_incident=True"
        )
        assert r2.matched_incident_id is not None, (
            "Second call should have matched s1's incident"
        )

        # Clean up s2's lock if it held one
        release_correlation_lock(s2, fingerprint)

    # Verify exactly one incident in DB
    async with async_session() as s3:
        stmt = select(Incident)
        result = await s3.execute(stmt)
        incidents = result.scalars().all()
        assert len(incidents) == 1, (
            f"Expected 1 incident, got {len(incidents)} — lock didn't serialise"
        )


# ── Sequential calls verify match path ─────────────────────────────────


@pytest.mark.asyncio
async def test_correlation_lock_serialises_same_fingerprint():
    """Sequential calls: first commits, second matches.

    Unlike the contention test above, this test calls
    ``correlate_for_incident`` in sequence: the first call completes,
    commits, and releases the lock, *then* the second call runs.
    The second call **must** find the first call's incident via
    fingerprint match and return ``is_new_incident=False``.
    """
    fingerprint = f"serial-test-{uuid.uuid4().hex[:16]}"

    async with async_session() as s1, async_session() as s2:
        # First call — no incidents exist yet
        r1 = await correlate_for_incident(s1, fingerprint=fingerprint, entity_ids=[])
        assert r1.is_new_incident

        # Create incident AND an alert with the matching fingerprint
        inc = Incident(title="First incident", severity="medium", status="open")
        s1.add(inc)
        await s1.flush()

        alert = Alert(
            source="test",
            severity="medium",
            title="Test alert",
            fingerprint=fingerprint,
            incident_id=inc.id,
        )
        s1.add(alert)
        await s1.commit()
        release_correlation_lock(s1, fingerprint)

        # Second call — should now find the first incident via fingerprint match
        r2 = await correlate_for_incident(s2, fingerprint=fingerprint, entity_ids=[])
        assert not r2.is_new_incident, (
            f"Second call should match existing incident, "
            f"but got is_new_incident=True. "
            f"Matched incident: {r2.matched_incident_id}"
        )
        assert r2.matched_incident_id is not None

        # Clean up s2's lock (should be a no-op since s2's correlation
        # matched and didn't need to hold the lock beyond the call)
        release_correlation_lock(s2, fingerprint)

    # Verify exactly one incident
    async with async_session() as s3:
        stmt = select(Incident)
        result = await s3.execute(stmt)
        incidents = result.scalars().all()
        assert len(incidents) == 1


# ── Lock lifecycle test ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_acquire_release_correlation_lock():
    """Verify acquire/release_correlation_lock is idempotent and safe."""
    async with async_session() as session:
        # Acquire and release
        await acquire_correlation_lock(session, "test-lock-1")
        release_correlation_lock(session, "test-lock-1")

        # Repeated acquire-releases with different fingerprints
        for i in range(5):
            fp = f"lock-test-{i}"
            await acquire_correlation_lock(session, fp)
            release_correlation_lock(session, fp)

    # Release edge cases — should be safe no-ops
    release_correlation_lock(None, "")
    release_correlation_lock(None, "nonexistent")
