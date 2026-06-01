"""Tests for the workload analytics system.

Covers:
* Workload service — severity heatmap, resolution stats, SLA risk, idle detection
* API endpoint — GET /analytics/workload with filters
* Metric correctness — counts match expected values
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import async_session
from models.incident import Incident
from models.user import User
from services.analytics.workload_service import WorkloadAnalyticsService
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
    status: str = "open",
    assigned_to: str | None = None,
    first_response_at: datetime | None = None,
    resolution_at: datetime | None = None,
    sla_breached: bool = False,
    sla_deadline_response: datetime | None = None,
) -> Incident:
    incident = Incident(
        title=title,
        severity=severity,
        status=status,
        assigned_to=assigned_to,
        first_response_at=first_response_at,
        resolution_at=resolution_at,
        sla_breached=sla_breached,
        sla_deadline_response=sla_deadline_response,
    )
    db.add(incident)
    await db.flush()
    await db.refresh(incident)
    return incident


# ═══════════════════════════════════════════════════════════════════════
# Service-level tests
# ═══════════════════════════════════════════════════════════════════════


class TestWorkloadAnalyticsService:
    """Tests for the core WorkloadAnalyticsService logic."""

    async def test_heatmap_counts_by_severity(self):
        """Severity heatmap correctly breaks down incidents by severity."""
        async with async_session() as db:
            analyst = await _create_user(db, "Heatmap Analyst")
            await _create_incident(db, severity="critical", assigned_to=analyst.id)
            await _create_incident(db, severity="high", assigned_to=analyst.id)
            await _create_incident(db, severity="medium", assigned_to=analyst.id)
            await _create_incident(db, severity="critical", assigned_to=analyst.id)
            await db.commit()

            service = WorkloadAnalyticsService()
            result = await service.get_workload_analytics(db)

            analyst_row = next((r for r in result if r["analyst_id"] == analyst.id), None)
            assert analyst_row is not None
            assert analyst_row["total_active"] == 4
            assert analyst_row["severity_counts"]["critical"] == 2
            assert analyst_row["severity_counts"]["high"] == 1
            assert analyst_row["severity_counts"]["medium"] == 1
            assert analyst_row["severity_counts"]["low"] == 0

    async def test_resolution_stats(self):
        """Avg resolution time computed correctly from resolved incidents."""
        async with async_session() as db:
            analyst = await _create_user(db, "Resolution Analyst")
            now = datetime.now(timezone.utc)

            # Resolved incident: 4 hours between first_response and resolution
            await _create_incident(
                db,
                status="closed",
                assigned_to=analyst.id,
                first_response_at=now - timedelta(hours=4),
                resolution_at=now,
            )
            # Another resolved: 2 hours
            await _create_incident(
                db,
                status="resolved",
                assigned_to=analyst.id,
                first_response_at=now - timedelta(hours=6),
                resolution_at=now - timedelta(hours=4),
            )
            await db.commit()

            service = WorkloadAnalyticsService()
            result = await service.get_workload_analytics(db)

            analyst_row = next((r for r in result if r["analyst_id"] == analyst.id), None)
            assert analyst_row is not None
            assert analyst_row["resolved_count"] == 2
            assert analyst_row["avg_resolution_hours"] is not None
            # Avg: (4 + 2) / 2 = 3 hours
            assert analyst_row["avg_resolution_hours"] == 3.0

    async def test_resolution_stats_no_resolved(self):
        """Analyst with no resolved incidents returns null avg."""
        async with async_session() as db:
            analyst = await _create_user(db, "New Analyst")
            await _create_incident(db, status="open", assigned_to=analyst.id)
            await db.commit()

            service = WorkloadAnalyticsService()
            result = await service.get_workload_analytics(db)

            analyst_row = next((r for r in result if r["analyst_id"] == analyst.id), None)
            assert analyst_row is not None
            assert analyst_row["resolved_count"] == 0
            assert analyst_row["avg_resolution_hours"] is None

    async def test_sla_risk_distribution(self):
        """SLA risk correctly classifies incidents as within_sla / at_risk / breached."""
        async with async_session() as db:
            analyst = await _create_user(db, "SLA Analyst")
            now = datetime.now(timezone.utc)

            # Breached
            await _create_incident(db, assigned_to=analyst.id, sla_breached=True)
            # At risk (deadline in 30 min)
            await _create_incident(
                db,
                assigned_to=analyst.id,
                sla_deadline_response=now + timedelta(minutes=30),
            )
            # Within SLA (deadline far out)
            await _create_incident(
                db,
                assigned_to=analyst.id,
                sla_deadline_response=now + timedelta(days=1),
            )
            await db.commit()

            service = WorkloadAnalyticsService()
            result = await service.get_workload_analytics(db)

            analyst_row = next((r for r in result if r["analyst_id"] == analyst.id), None)
            assert analyst_row is not None
            assert analyst_row["active_sla_breached"] == 1
            assert analyst_row["active_sla_at_risk"] == 1
            assert analyst_row["active_within_sla"] >= 1  # at least the one with far deadline

    async def test_overloaded_classification(self):
        """Analyst with >= threshold incidents is classified as overloaded."""
        async with async_session() as db:
            analyst = await _create_user(db, "Overloaded")
            for _ in range(10):
                await _create_incident(db, assigned_to=analyst.id)
            await db.commit()

            service = WorkloadAnalyticsService(overload_threshold=10)
            result = await service.get_workload_analytics(db)

            analyst_row = next((r for r in result if r["analyst_id"] == analyst.id), None)
            assert analyst_row is not None
            assert analyst_row["is_overloaded"] is True
            assert analyst_row["risk_level"] == "overloaded"

    async def test_normal_classification(self):
        """Analyst with below-threshold load is classified as normal."""
        async with async_session() as db:
            analyst = await _create_user(db, "Normal")
            for _ in range(3):
                await _create_incident(db, assigned_to=analyst.id)
            await db.commit()

            service = WorkloadAnalyticsService(overload_threshold=10)
            result = await service.get_workload_analytics(db)

            analyst_row = next((r for r in result if r["analyst_id"] == analyst.id), None)
            assert analyst_row is not None
            assert analyst_row["is_overloaded"] is False
            assert analyst_row["risk_level"] == "normal"

    async def test_idle_detection(self):
        """Analyst with old last activity is classified as idle."""
        async with async_session() as db:
            analyst = await _create_user(db, "Idle Analyst")
            # Incident last updated 72 hours ago
            old_time = datetime.now(timezone.utc) - timedelta(hours=72)
            await _create_incident(db, assigned_to=analyst.id)
            await db.commit()

            # Manually set updated_at to old time
            from sqlalchemy import update as sa_update
            stmt = sa_update(Incident).where(Incident.assigned_to == analyst.id).values(
                updated_at=old_time
            )
            await db.execute(stmt)
            await db.commit()

            service = WorkloadAnalyticsService()
            result = await service.get_workload_analytics(db)

            analyst_row = next((r for r in result if r["analyst_id"] == analyst.id), None)
            assert analyst_row is not None
            assert analyst_row["is_idle"] is True
            assert analyst_row["risk_level"] == "idle"

    async def test_severity_filter(self):
        """Severity filter correctly limits results to matching incidents."""
        async with async_session() as db:
            analyst = await _create_user(db, "Filtered")
            await _create_incident(db, severity="critical", assigned_to=analyst.id)
            await _create_incident(db, severity="low", assigned_to=analyst.id)
            await _create_incident(db, severity="critical", assigned_to=analyst.id)
            await db.commit()

            service = WorkloadAnalyticsService()
            result = await service.get_workload_analytics(db, severity_filter="critical")

            analyst_row = next((r for r in result if r["analyst_id"] == analyst.id), None)
            assert analyst_row is not None
            assert analyst_row["total_active"] == 2  # Only critical incidents counted
            assert analyst_row["severity_counts"]["critical"] == 2
            assert analyst_row["severity_counts"]["low"] == 0

    async def test_multiple_analysts(self):
        """Workload across multiple analysts is computed correctly."""
        async with async_session() as db:
            alice = await _create_user(db, "Alice")
            bob = await _create_user(db, "Bob")

            await _create_incident(db, severity="high", assigned_to=alice.id)
            await _create_incident(db, severity="critical", assigned_to=alice.id)
            await _create_incident(db, severity="medium", assigned_to=bob.id)
            await db.commit()

            service = WorkloadAnalyticsService()
            result = await service.get_workload_analytics(db)

            alice_row = next((r for r in result if r["analyst_id"] == alice.id), None)
            bob_row = next((r for r in result if r["analyst_id"] == bob.id), None)

            assert alice_row is not None
            assert bob_row is not None
            assert alice_row["total_active"] == 2
            assert bob_row["total_active"] == 1
            # Sorted by total_active descending
            assert result[0]["total_active"] >= result[1]["total_active"]


# ═══════════════════════════════════════════════════════════════════════
# API-level tests
# ═══════════════════════════════════════════════════════════════════════


async def test_get_analytics_api(client: AsyncClient):
    """GET /analytics/workload returns enhanced analytics."""
    async with async_session() as db:
        analyst = await _create_user(db, "API Analyst")
        await _create_incident(db, severity="high", assigned_to=analyst.id)
        await _create_incident(db, severity="critical", assigned_to=analyst.id)
        await db.commit()

    resp = await client.get("/api/routes/analytics/workload")
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert data["total"] >= 1
    assert data["overloaded_count"] is not None
    assert data["idle_count"] is not None
    assert data["overload_threshold"] > 0

    # Check structure of items
    item = data["items"][0]
    assert "severity_counts" in item
    assert "avg_resolution_hours" in item
    assert "active_sla_at_risk" in item
    assert "risk_level" in item
    assert "is_overloaded" in item
    assert "is_idle" in item


async def test_get_analytics_with_severity_filter(client: AsyncClient):
    """GET /analytics/workload?severity=critical filters results."""
    async with async_session() as db:
        analyst = await _create_user(db, "Filter Analyst")
        await _create_incident(db, severity="critical", assigned_to=analyst.id)
        await _create_incident(db, severity="low", assigned_to=analyst.id)
        await db.commit()

    resp = await client.get("/api/routes/analytics/workload?severity=critical")
    assert resp.status_code == 200
    data = resp.json()

    # Find our analyst's data
    analyst_data = next((i for i in data["items"] if i["analyst_name"] == "Filter Analyst"), None)
    assert analyst_data is not None, "Filtered analyst should appear in results"
    assert analyst_data["total_active"] == 1  # Only critical counted
    assert analyst_data["severity_counts"]["critical"] == 1


async def test_get_analytics_with_team_filter(client: AsyncClient):
    """GET /analytics/workload?team=admin returns only admin analysts."""
    async with async_session() as db:
        await _create_user(db, "Admin Analyst", role="admin")
        await _create_user(db, "Regular Analyst", role="analyst")
        await db.commit()

    resp = await client.get("/api/routes/analytics/workload?team=admin")
    assert resp.status_code == 200
    data = resp.json()

    # Only admin analysts should appear
    for item in data["items"]:
        assert item["role"] == "admin"


async def test_get_analytics_empty_team(client: AsyncClient):
    """GET /analytics/workload with no matching team returns empty items."""
    resp = await client.get("/api/routes/analytics/workload?team=viewer")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 0
    assert data["items"] == []
