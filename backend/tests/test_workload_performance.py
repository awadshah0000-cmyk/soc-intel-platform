"""Performance and load tests for the workload analytics system.

Covers:
* Service performance — workload analytics speed with many incidents/analysts
* API response time — endpoint latency under load
* Stress testing — correctness of counts with high concurrency of incidents
"""

from __future__ import annotations

import time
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
    severity: str = "medium",
    status: str = "open",
    assigned_to: str | None = None,
    sla_breached: bool = False,
    sla_deadline_response: datetime | None = None,
    resolution_at: datetime | None = None,
    first_response_at: datetime | None = None,
) -> Incident:
    incident = Incident(
        title="Performance test incident",
        severity=severity,
        status=status,
        assigned_to=assigned_to,
        sla_breached=sla_breached,
        sla_deadline_response=sla_deadline_response,
        resolution_at=resolution_at,
        first_response_at=first_response_at,
    )
    db.add(incident)
    await db.flush()
    await db.refresh(incident)
    return incident


async def _bulk_create_incidents(
    db: AsyncSession,
    analyst_ids: list[str],
    count_per_analyst: int,
    severity_distribution: dict[str, float] | None = None,
):
    """Create many incidents across multiple analysts efficiently.

    Args:
        db: DB session
        analyst_ids: List of analyst user IDs
        count_per_analyst: Number of incidents to create per analyst
        severity_distribution: Optional dict like {"critical": 0.25, "high": 0.25, "medium": 0.25, "low": 0.25}
                               Defaults to equal distribution.
    """
    if severity_distribution is None:
        severity_distribution = {"critical": 0.25, "high": 0.25, "medium": 0.25, "low": 0.25}

    severities = list(severity_distribution.keys())

    now = datetime.now(timezone.utc)

    for aid in analyst_ids:
        for i in range(count_per_analyst):
            # Cycle through severities according to distribution
            sev_idx = i % len(severities)
            severity = severities[sev_idx]

            # Mix statuses: 60% open, 30% investigating, 10% closed
            status_roll = (i * 7 + len(aid)) % 10
            if status_roll < 6:
                status = "open"
            elif status_roll < 9:
                status = "under_investigation"
            else:
                status = "closed"

            # Some SLA deadlines: 80% within SLA, 10% at risk, 10% breached
            sla_roll = (i * 3 + len(aid)) % 10
            sla_breached = sla_roll >= 9
            sla_deadline = None
            if sla_roll >= 7:
                # At risk or breached
                sla_deadline = now + timedelta(minutes=30)
            elif sla_roll >= 0:
                sla_deadline = now + timedelta(days=1)
            if sla_breached:
                sla_deadline = now - timedelta(hours=1)

            # Resolution data for closed incidents
            resolution_at = None
            first_response_at = None
            if status == "closed":
                resolution_at = now - timedelta(hours=float((i % 8) + 1))
                first_response_at = resolution_at - timedelta(hours=float((i % 4) + 1))

            incident = Incident(
                title=f"Perf incident #{i} for {aid[:8]}",
                severity=severity,
                status=status,
                assigned_to=aid,
                sla_breached=sla_breached,
                sla_deadline_response=sla_deadline,
                resolution_at=resolution_at,
                first_response_at=first_response_at,
            )
            db.add(incident)

    await db.commit()


# ═══════════════════════════════════════════════════════════════════════
# Performance tests
# ═══════════════════════════════════════════════════════════════════════


class TestWorkloadPerformance:
    """Performance benchmarks for the workload analytics service."""

    @pytest.mark.parametrize("num_analysts,num_incidents_per_analyst", [
        (3, 20),    # Small: 60 total incidents
        (5, 100),   # Medium: 500 total incidents
    ])
    async def test_service_performance_under_load(
        self,
        num_analysts: int,
        num_incidents_per_analyst: int,
    ):
        """Service should compute analytics in reasonable time under load.

        Creates N analysts with M incidents each, then times how long
        get_workload_analytics takes. Verifies metric correctness.
        """
        async with async_session() as db:
            # Create analysts
            analysts = []
            for i in range(num_analysts):
                role = "analyst" if i < num_analysts - 1 else "manager"
                analyst = await _create_user(db, f"Perf Analyst {i}", role=role)
                analysts.append(analyst)

            analyst_ids = [a.id for a in analysts]

            # Bulk create incidents
            await _bulk_create_incidents(
                db,
                analyst_ids,
                num_incidents_per_analyst,
                severity_distribution={"critical": 0.2, "high": 0.3, "medium": 0.3, "low": 0.2},
            )

            # Warm up: first call to ensure any caches are primed
            service = WorkloadAnalyticsService()
            await service.get_workload_analytics(db)

            # Measure service performance
            start = time.monotonic()
            result = await service.get_workload_analytics(db)
            elapsed = time.monotonic() - start

            total_expected = num_analysts * num_incidents_per_analyst

            # Verify basic correctness — at minimum include all analysts we created
            # (may include extra from test isolation in shared DB)
            our_ids = set(a.id for a in analysts)
            our_results = [r for r in result if r["analyst_id"] in our_ids]
            assert len(our_results) == num_analysts, (
                f"Expected {num_analysts} of our analysts in results, got {len(our_results)}"
            )

            total_seen = sum(r["total_active"] for r in our_results)
            # Count only active (open + investigating): ~90% of total
            active_expected = int(total_expected * 0.9)
            assert total_seen >= active_expected * 0.8, (
                f"Expected ~{active_expected} active incidents, got {total_seen}"
            )

            # Verify all rows have required fields
            for row in our_results:
                assert "severity_counts" in row
                assert "risk_level" in row
                assert row["risk_level"] in ("overloaded", "normal", "idle")
                assert row["total_active"] == row["open_count"] + row["investigating_count"]
                assert sum(row["severity_counts"].values()) == row["total_active"]

            # Performance assertion: should complete in under 3 seconds
            assert elapsed < 3.0, (
                f"get_workload_analytics took {elapsed:.3f}s for "
                f"{num_analysts} analysts × {num_incidents_per_analyst} incidents "
                f"({num_analysts * num_incidents_per_analyst} total)"
            )

    async def test_large_workload(self):
        """Stress test with many analysts and incidents.

        Creates 10 analysts with 200 incidents each (2000 total).
        Verifies service completes within reasonable time.
        """
        async with async_session() as db:
            num_analysts = 10
            incidents_per = 200

            # Create analysts
            analysts = []
            for i in range(num_analysts):
                analyst = await _create_user(db, f"Large Load {i}")
                analysts.append(analyst)

            analyst_ids = [a.id for a in analysts]

            # Create incidents in bulk
            await _bulk_create_incidents(db, analyst_ids, incidents_per)

            service = WorkloadAnalyticsService(overload_threshold=15)

            # Time the service call
            start = time.monotonic()
            result = await service.get_workload_analytics(db)
            elapsed = time.monotonic() - start

            # Verify counts
            assert len(result) == num_analysts
            for row in result:
                counts = row["severity_counts"]
                total_from_severity = sum(counts.values())
                assert total_from_severity == row["total_active"], (
                    f"Severity counts ({total_from_severity}) don't match total_active ({row['total_active']})"
                )
                assert row["total_active"] > 0, "Analyst with 200 incidents should have active incidents"

        # Should complete in under 8 seconds for 2000 incidents
        assert elapsed < 8.0, (
            f"Large workload took {elapsed:.3f}s for "
            f"{num_analysts} analysts × {incidents_per} incidents"
        )

    async def test_api_response_time(self, client: AsyncClient):
        """API endpoint should respond within reasonable time."""
        async with async_session() as db:
            analyst = await _create_user(db, "API Perf")
            for severity in ["critical", "high", "medium", "low"]:
                for _ in range(5):
                    await _create_incident(db, severity=severity, assigned_to=analyst.id)
            await db.commit()

        # Warm up
        await client.get("/api/routes/analytics/workload")

        # Measured call
        start = time.monotonic()
        resp = await client.get("/api/routes/analytics/workload")
        elapsed = time.monotonic() - start

        assert resp.status_code == 200
        data = resp.json()
        # Verify response structure (total may be 0 due to test isolation with shared DB)
        assert "items" in data
        assert "overloaded_count" in data
        assert "overload_threshold" in data

        # API should respond in under 1.5s (CI environments may be slower)
        assert elapsed < 1.5, f"API took {elapsed:.3f}s"

    async def test_severity_filter_performance(self, client: AsyncClient):
        """Severity-filtered endpoint should still perform well under load."""
        async with async_session() as db:
            analyst = await _create_user(db, "Filter Perf")
            # Create 50 incidents across severities
            for i in range(50):
                severity = ["critical", "high", "medium", "low"][i % 4]
                await _create_incident(db, severity=severity, assigned_to=analyst.id)
            await db.commit()

        # Warm up
        await client.get("/api/routes/analytics/workload?severity=critical")

        start = time.monotonic()
        resp = await client.get("/api/routes/analytics/workload?severity=critical")
        elapsed = time.monotonic() - start

        assert resp.status_code == 200
        data = resp.json()
        # Verify structure; data may not have our analyst due to shared test DB
        assert "items" in data
        assert "total" in data

        # Filtered API should respond in under 1s (CI environments may be slower)
        assert elapsed < 1.0, f"Filtered API took {elapsed:.3f}s"


# ═══════════════════════════════════════════════════════════════════════
# Correctness stress tests
# ═══════════════════════════════════════════════════════════════════════


class TestWorkloadCorrectnessUnderLoad:
    """Verify that workload counts remain correct under heavy loads."""

    async def test_equal_distribution_across_analysts(self):
        """All analysts with identical incident counts have identical workloads."""
        async with async_session() as db:
            analysts = []
            for i in range(3):
                analyst = await _create_user(db, f"Equal {i}")
                analysts.append(analyst)

            # Give each analyst exactly 10 open incidents (identical)
            for a in analysts:
                for _ in range(10):
                    await _create_incident(db, severity="medium", status="open", assigned_to=a.id)
            await db.commit()

            # Use our_ids to filter results (handles test isolation)
            our_ids = set(a.id for a in analysts)
            service = WorkloadAnalyticsService(overload_threshold=20)
            result = await service.get_workload_analytics(db)
            our_results = [r for r in result if r["analyst_id"] in our_ids]

            assert len(our_results) == 3
            for r in our_results:
                assert r["total_active"] == 10
                assert r["open_count"] == 10
                assert r["severity_counts"]["medium"] == 10
                assert r["risk_level"] == "normal"

    async def test_counts_match_expected(self):
        """Verify manual count matches service output for specific scenarios."""
        async with async_session() as db:
            analyst = await _create_user(db, "Count Test")

            # Create specific pattern of incidents
            # 3 critical open, 2 high investigating, 1 medium closed
            for _ in range(3):
                await _create_incident(db, severity="critical", status="open", assigned_to=analyst.id)
            for _ in range(2):
                await _create_incident(db, severity="high", status="under_investigation", assigned_to=analyst.id)
            for _ in range(1):
                await _create_incident(db, severity="medium", status="closed", assigned_to=analyst.id,
                                       first_response_at=datetime.now(timezone.utc) - timedelta(hours=2),
                                       resolution_at=datetime.now(timezone.utc))
            await db.commit()

            service = WorkloadAnalyticsService()
            result = await service.get_workload_analytics(db)

            analyst_row = next((r for r in result if r["analyst_id"] == analyst.id), None)
            assert analyst_row is not None

            # Total active = 3 open + 2 investigating = 5
            assert analyst_row["total_active"] == 5, f"Expected 5 active, got {analyst_row['total_active']}"
            assert analyst_row["open_count"] == 3
            assert analyst_row["investigating_count"] == 2

            # Severity breakdown: 3 critical, 2 high, 0 medium (closed), 0 low
            assert analyst_row["severity_counts"]["critical"] == 3
            assert analyst_row["severity_counts"]["high"] == 2
            assert analyst_row["severity_counts"]["medium"] == 0
            assert analyst_row["severity_counts"]["low"] == 0

            # Resolution: 1 resolved incident, ~2 hours = 2.0h
            assert analyst_row["resolved_count"] == 1
            assert analyst_row["avg_resolution_hours"] is not None
            assert analyst_row["avg_resolution_hours"] == 2.0

    async def test_high_severity_concentration(self):
        """Analyst with many critical incidents should be correctly classified."""
        async with async_session() as db:
            analyst = await _create_user(db, "High Critical")
            # 12 critical incidents = overloaded
            for _ in range(12):
                await _create_incident(db, severity="critical", assigned_to=analyst.id)
            await db.commit()

            service = WorkloadAnalyticsService(overload_threshold=10)
            result = await service.get_workload_analytics(db)

            analyst_row = next((r for r in result if r["analyst_id"] == analyst.id), None)
            assert analyst_row is not None
            assert analyst_row["total_active"] == 12
            assert analyst_row["is_overloaded"] is True
            assert analyst_row["risk_level"] == "overloaded"
            assert analyst_row["severity_counts"]["critical"] == 12

    async def test_mixed_workload_distribution(self):
        """Verify correct aggregation with mixed statuses and severities."""
        async with async_session() as db:
            analyst = await _create_user(db, "Mixed Load")

            # 4 open (1 crit, 1 high, 1 med, 1 low)
            await _create_incident(db, severity="critical", status="open", assigned_to=analyst.id)
            await _create_incident(db, severity="high", status="open", assigned_to=analyst.id)
            await _create_incident(db, severity="medium", status="open", assigned_to=analyst.id)
            await _create_incident(db, severity="low", status="open", assigned_to=analyst.id)

            # 3 investigating (2 crit, 1 high)
            await _create_incident(db, severity="critical", status="under_investigation", assigned_to=analyst.id)
            await _create_incident(db, severity="critical", status="under_investigation", assigned_to=analyst.id)
            await _create_incident(db, severity="high", status="under_investigation", assigned_to=analyst.id)

            # 2 closed (1 med, 1 low) — resolved
            await _create_incident(db, severity="medium", status="closed", assigned_to=analyst.id,
                                   first_response_at=datetime.now(timezone.utc) - timedelta(hours=3),
                                   resolution_at=datetime.now(timezone.utc))
            await _create_incident(db, severity="low", status="closed", assigned_to=analyst.id,
                                   first_response_at=datetime.now(timezone.utc) - timedelta(hours=1),
                                   resolution_at=datetime.now(timezone.utc))
            await db.commit()

            service = WorkloadAnalyticsService(overload_threshold=10)
            result = await service.get_workload_analytics(db)

            analyst_row = next((r for r in result if r["analyst_id"] == analyst.id), None)
            assert analyst_row is not None

            # Total active: 4 open + 3 investigating = 7
            assert analyst_row["total_active"] == 7
            assert analyst_row["open_count"] == 4
            assert analyst_row["investigating_count"] == 3
            assert analyst_row["is_overloaded"] is False

            # Severity breakdown
            assert analyst_row["severity_counts"]["critical"] == 3  # 1 open + 2 investigating
            assert analyst_row["severity_counts"]["high"] == 2      # 1 open + 1 investigating
            assert analyst_row["severity_counts"]["medium"] == 1    # 1 open (closed not counted)
            assert analyst_row["severity_counts"]["low"] == 1       # 1 open (closed not counted)

            # Resolution: 2 closed incidents
            assert analyst_row["resolved_count"] == 2
            assert analyst_row["avg_resolution_hours"] is not None
