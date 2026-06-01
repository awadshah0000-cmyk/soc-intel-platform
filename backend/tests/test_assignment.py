"""Tests for the intelligent incident assignment automation system.

Covers:
* Workload balancing — least-loaded analyst gets assigned
* Fairness distribution — equal distribution across analysts
* Fallback behavior — all analysts overloaded picks least loaded
* Assignment on ingest — automatic assignment when creating incidents
* Reassignment — manual trigger
* API endpoints — workload query and reassignment
"""

from __future__ import annotations

import pytest

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import async_session
from models.incident import Incident
from models.user import User
from services.assignment import AutoAssigner
from services.auth import hash_password

pytestmark = pytest.mark.asyncio


# ── Helpers ──────────────────────────────────────────────────────────


async def _create_user(
    db: AsyncSession,
    name: str,
    role: str = "analyst",
) -> User:
    user = User(
        email=f"{name.lower().replace(' ', '_')}@test.com",
        display_name=name,
        hashed_password=hash_password("testpass123"),
        role=role,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return user


async def _create_incident(
    db: AsyncSession,
    title: str = "Test incident",
    severity: str = "medium",
    assigned_to: str | None = None,
) -> Incident:
    incident = Incident(
        title=title,
        severity=severity,
        status="open",
        assigned_to=assigned_to,
    )
    db.add(incident)
    await db.flush()
    await db.refresh(incident)
    return incident


# ═══════════════════════════════════════════════════════════════════════
# Service-level tests
# ═══════════════════════════════════════════════════════════════════════


class TestAutoAssigner:
    """Tests for the core AutoAssigner service logic."""

    async def test_assign_to_least_loaded(self):
        """AutoAssigner picks the analyst with fewest active incidents."""
        async with async_session() as db:
            alice = await _create_user(db, "Alice")
            bob = await _create_user(db, "Bob")

            for _ in range(3):
                await _create_incident(db, assigned_to=alice.id)
            await _create_incident(db, assigned_to=bob.id)
            await db.commit()

            incident = await _create_incident(db)
            await db.commit()

            assigner = AutoAssigner(max_workload=10)
            assigned = await assigner.assign_incident(db, incident)

            assert assigned == bob.id, "Should assign to least-loaded analyst"

    async def test_round_robin_fairness(self):
        """Equal workload analysts get fair distribution via round-robin."""
        async with async_session() as db:
            analisa = await _create_user(db, "Analisa")
            bronwyn = await _create_user(db, "Bronwyn")
            chen = await _create_user(db, "Chen")
            await db.commit()

            assigner = AutoAssigner(max_workload=10)

            assignments: dict[str, int] = {}
            for i in range(6):
                incident = await _create_incident(db, title=f"RR test {i}")
                await db.commit()
                assigned = await assigner.assign_incident(db, incident)
                await db.commit()
                if assigned:
                    assignments[assigned] = assignments.get(assigned, 0) + 1

            assert analisa.id in assignments
            assert bronwyn.id in assignments
            assert chen.id in assignments
            assert sum(assignments.values()) == 6

    async def test_overloaded_fallback(self):
        """When all analysts are overloaded, assign to least loaded anyway."""
        async with async_session() as db:
            over = await _create_user(db, "Overloaded Analyst")
            loaded = await _create_user(db, "Also Loaded")

            for _ in range(10):
                await _create_incident(db, assigned_to=over.id)
                await _create_incident(db, assigned_to=loaded.id)
            await db.commit()

            incident = await _create_incident(db)
            await db.commit()

            assigner = AutoAssigner(max_workload=10)
            assigned = await assigner.assign_incident(db, incident)

            assert assigned is not None
            assert assigned in (over.id, loaded.id)

    async def test_severity_preference(self):
        """Critical incidents prefer admin role over analyst."""
        async with async_session() as db:
            analyst_user = await _create_user(db, "Regular Analyst", role="analyst")
            admin_user = await _create_user(db, "Senior Admin", role="admin")

            await _create_incident(db, assigned_to=admin_user.id)
            await _create_incident(db, assigned_to=admin_user.id)
            await _create_incident(db, assigned_to=analyst_user.id)
            await db.commit()

            incident = await _create_incident(db, severity="critical")
            await db.commit()

            assigner = AutoAssigner(max_workload=10)
            assigned = await assigner.assign_incident(db, incident)

            # Admin is preferred for critical incidents
            assert assigned == admin_user.id, (
                "Critical incident should prefer admin role despite higher load"
            )

    async def test_already_assigned_skipped(self):
        """If incident is already assigned, assign_incident is a no-op."""
        async with async_session() as db:
            analyst = await _create_user(db, "Assigned Analyst")
            incident = await _create_incident(db, assigned_to=analyst.id)
            await db.commit()

            assigner = AutoAssigner()
            result = await assigner.assign_incident(db, incident)

            assert result == analyst.id

    async def test_no_analysts_available(self):
        """If no active analysts exist, assign returns None."""
        async with async_session() as db:
            await _create_user(db, "Viewer Only", role="viewer")
            await db.commit()

            incident = await _create_incident(db)
            await db.commit()

            assigner = AutoAssigner()
            assigned = await assigner.assign_incident(db, incident)

            assert assigned is None

    async def test_get_workloads(self):
        """get_workloads returns workload for all analysts sorted by load."""
        async with async_session() as db:
            analyst = await _create_user(db, "Workload Analyst")
            await _create_incident(db, assigned_to=analyst.id)
            await _create_incident(db, assigned_to=analyst.id)
            await db.commit()

            assigner = AutoAssigner()
            workloads = await assigner.get_workloads(db)

            assert len(workloads) >= 1
            analyst_wl = next(
                (w for w in workloads if w["analyst_id"] == analyst.id), None
            )
            assert analyst_wl is not None
            assert analyst_wl["total_active"] == 2
            assert analyst_wl["analyst_name"] == "Workload Analyst"
            assert analyst_wl["role"] == "analyst"

    async def test_reassign_overloaded(self):
        """Reassign moves incident from overloaded analyst to less loaded."""
        async with async_session() as db:
            busy = await _create_user(db, "Busy Analyst")
            free = await _create_user(db, "Free Analyst")

            for _ in range(12):
                await _create_incident(db, assigned_to=busy.id)
            await db.commit()

            incident = await _create_incident(db, assigned_to=busy.id)
            await db.commit()

            assigner = AutoAssigner(max_workload=10)
            result = await assigner.reassign_incident(
                db, incident.id, reason="analyst_overloaded",
            )
            await db.commit()

            assert result is not None
            assert result["old_assignee"] == busy.id
            assert result["new_assignee"] == free.id

    async def test_reassign_no_better_analyst(self):
        """Reassign when all analysts equally loaded picks least loaded."""
        async with async_session() as db:
            busy = await _create_user(db, "Busy Analyst")
            also_busy = await _create_user(db, "Also Busy Analyst")

            for _ in range(12):
                await _create_incident(db, assigned_to=busy.id)
                await _create_incident(db, assigned_to=also_busy.id)
            await db.commit()

            incident = await _create_incident(db, assigned_to=busy.id)
            await db.commit()

            assigner = AutoAssigner(max_workload=10)
            result = await assigner.reassign_incident(
                db, incident.id, reason="analyst_overloaded",
            )

            assert result is not None
            assert result["new_assignee"] in (busy.id, also_busy.id)


# ═══════════════════════════════════════════════════════════════════════
# API-level tests
# ═══════════════════════════════════════════════════════════════════════


async def test_get_workload_api(client: AsyncClient):
    """GET /assignment/workload returns analyst workloads."""
    async with async_session() as db:
        analyst = await _create_user(db, "API Analyst")
        await _create_incident(db, assigned_to=analyst.id)
        await db.commit()

    resp = await client.get("/api/routes/assignment/workload")
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert data["total"] >= 1
    assert data["max_workload"] > 0


async def test_reassign_api(client: AsyncClient):
    """POST /assignment/reassign triggers reassignment."""
    async with async_session() as db:
        busy = await _create_user(db, "Busy API User")
        free = await _create_user(db, "Free API User")

        for _ in range(12):
            await _create_incident(db, assigned_to=busy.id)
        await db.commit()

        incident = await _create_incident(db, assigned_to=busy.id)
        await db.commit()

    resp = await client.post(
        f"/api/routes/assignment/reassign?incident_id={incident.id}",
        json={"reason": "analyst_overloaded"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["incident_id"] == incident.id
    assert data["old_assignee"] == busy.id
    assert data["new_assignee"] == free.id


async def test_reassign_not_found(client: AsyncClient):
    """POST /assignment/reassign on non-existent returns 404."""
    resp = await client.post(
        "/api/routes/assignment/reassign?incident_id=nonexistent-id",
        json={"reason": "manual"},
    )
    assert resp.status_code == 404


async def test_reassign_no_better_analyst_api(client: AsyncClient):
    """Reassign when no better analyst returns current assignee with no_better reason."""
    async with async_session() as db:
        only = await _create_user(db, "Only Analyst")
        await db.commit()
        incident = await _create_incident(db, assigned_to=only.id)
        await db.commit()

    resp = await client.post(
        f"/api/routes/assignment/reassign?incident_id={incident.id}",
        json={"reason": "manual"},
    )
    # Only one analyst, so no better option
    assert resp.status_code == 200
    data = resp.json()
    assert data["reason"] == "no_better_analyst_available"
    assert data["new_assignee"] == only.id


# ═══════════════════════════════════════════════════════════════════════
# Integration: auto-assignment on ingest
# ═══════════════════════════════════════════════════════════════════════


async def test_ingest_auto_assigns(client: AsyncClient):
    """Creating an incident via ingest triggers auto-assignment."""
    async with async_session() as db:
        analyst = await _create_user(db, "Ingest Assign Analyst")
        await db.commit()

    resp = await client.post(
        "/api/routes/ingest",
        json={
            "source": "test",
            "event_type": "test_event",
            "severity": "medium",
            "title": "Auto-assign test alert",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["incident_id"] is not None

    # Verify the incident was auto-assigned
    async with async_session() as db:
        stmt = select(Incident).where(Incident.id == data["incident_id"])
        result = await db.execute(stmt)
        incident = result.scalar_one_or_none()
        assert incident is not None
        assert incident.assigned_to == analyst.id
