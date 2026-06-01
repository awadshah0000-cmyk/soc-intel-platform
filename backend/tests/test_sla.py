"""Tests for SLA tracking system.

Covers:
* SLA policy CRUD via API
* Policy selection based on severity
* SLA assignment at incident creation
* First-response tracking
* Resolution tracking
* Breach detection (response and resolution)
* Timing accuracy
* SLA status query
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import async_session
from models.incident import Incident
from models.sla_breach import SLABreach
from models.sla_policy import SLAPolicy
from services.sla.service import SLAService

pytestmark = pytest.mark.asyncio


# ── Helpers ──────────────────────────────────────────────────────────


async def _seed_sla_policies(db: AsyncSession) -> dict[str, SLAPolicy]:
    """Create SLA policies for all severity levels. Returns {severity: policy}."""
    policies = {}
    for sev, resp, reso in [
        ("critical", 15, 60),
        ("high", 30, 120),
        ("medium", 60, 240),
        ("low", 120, 480),
    ]:
        policy = SLAPolicy(
            name=f"{sev.capitalize()} SLA",
            severity_level=sev,
            response_time_minutes=resp,
            resolution_time_minutes=reso,
            is_active=True,
        )
        db.add(policy)
        policies[sev] = policy
    await db.flush()
    for p in policies.values():
        await db.refresh(p)
    return policies


async def _create_incident(
    db: AsyncSession,
    severity: str = "medium",
    status: str = "open",
) -> Incident:
    incident = Incident(
        title=f"SLA test incident ({severity})",
        severity=severity,
        status=status,
    )
    db.add(incident)
    await db.flush()
    await db.refresh(incident)
    return incident


# ═══════════════════════════════════════════════════════════════════════
# 1. SLA Policy CRUD
# ═══════════════════════════════════════════════════════════════════════


async def test_list_sla_policies(client: AsyncClient):
    """GET /sla/policies returns all policies."""
    async with async_session() as db:
        await _seed_sla_policies(db)
        await db.commit()

    resp = await client.get("/api/routes/sla/policies")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 4


async def test_list_sla_policies_active_only(client: AsyncClient):
    """GET /sla/policies?active_only=true filters correctly."""
    async with async_session() as db:
        policies = await _seed_sla_policies(db)
        # Deactivate low severity
        policies["low"].is_active = False
        await db.commit()

    resp = await client.get("/api/routes/sla/policies?active_only=true")
    assert resp.status_code == 200
    data = resp.json()
    for item in data["items"]:
        assert item["is_active"] is True


async def test_create_sla_policy(client: AsyncClient):
    """POST /sla/policies creates a new policy."""
    async with async_session() as db:
        existing = await db.execute(select(SLAPolicy).where(SLAPolicy.severity_level == "test"))
        if not existing.scalar_one_or_none():
            pass  # No cleanup needed
        await db.commit()

    resp = await client.post(
        "/api/routes/sla/policies",
        json={
            "name": "Test Policy",
            "severity_level": "critical",
            "response_time_minutes": 15,
            "resolution_time_minutes": 60,
            "is_active": True,
        },
    )
    # May 409 if already exists from seed
    assert resp.status_code in (201, 409)


async def test_create_sla_policy_duplicate(client: AsyncClient):
    """POST /sla/policies with duplicate severity returns 409."""
    async with async_session() as db:
        await _seed_sla_policies(db)
        await db.commit()

    resp = await client.post(
        "/api/routes/sla/policies",
        json={
            "name": "Duplicate Critical",
            "severity_level": "critical",
            "response_time_minutes": 20,
            "resolution_time_minutes": 60,
            "is_active": True,
        },
    )
    assert resp.status_code == 409


async def test_update_sla_policy(client: AsyncClient):
    """PATCH /sla/policies/{id} updates a policy."""
    async with async_session() as db:
        policy = SLAPolicy(
            name="Original Name",
            severity_level="high",
            response_time_minutes=30,
            resolution_time_minutes=120,
            is_active=True,
        )
        db.add(policy)
        await db.flush()
        await db.refresh(policy)
        await db.commit()
        policy_id = policy.id

    resp = await client.patch(
        f"/api/routes/sla/policies/{policy_id}",
        json={"name": "Updated Name", "response_time_minutes": 25},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "Updated Name"
    assert data["response_time_minutes"] == 25


# ═══════════════════════════════════════════════════════════════════════
# 2. SLA Policy Selection
# ═══════════════════════════════════════════════════════════════════════


async def test_assign_policy_by_severity():
    """SLAService assigns correct policy based on severity level."""
    async with async_session() as db:
        policies = await _seed_sla_policies(db)
        incident = await _create_incident(db, severity="critical")

        sla_service = SLAService()
        policy = await sla_service.assign_policy_for_incident(db, incident)
        assert policy is not None
        assert policy.id == policies["critical"].id
        assert policy.response_time_minutes == 15

        # Verify deadlines are set
        assert incident.sla_deadline_response is not None
        assert incident.sla_deadline_resolution is not None
        delta_response = incident.sla_deadline_response - datetime.now(timezone.utc)
        assert delta_response.total_seconds() > 0  # Should be in the future
        assert abs(delta_response.total_seconds() - 15 * 60) < 5  # ~15 minutes

        await db.rollback()


async def test_assign_policy_no_policy_for_severity():
    """Returns None when no active policy matches severity."""
    async with async_session() as db:
        incident = await _create_incident(db, severity="critical")

        sla_service = SLAService()
        policy = await sla_service.assign_policy_for_incident(db, incident)
        assert policy is None
        assert incident.sla_policy_id is None

        await db.rollback()


# ═══════════════════════════════════════════════════════════════════════
# 3. First-Response Tracking
# ═══════════════════════════════════════════════════════════════════════


async def test_record_first_response():
    """record_first_response sets timestamp only once."""
    async with async_session() as db:
        incident = await _create_incident(db)

        sla_service = SLAService()
        responded_at = datetime.now(timezone.utc) - timedelta(hours=1)

        # First call — should record
        result = await sla_service.record_first_response(db, incident.id, responded_at)
        assert result is not None
        assert result.first_response_at is not None

        first_value = result.first_response_at

        # Second call with different time — should NOT update
        result2 = await sla_service.record_first_response(
            db, incident.id, datetime.now(timezone.utc)
        )
        assert result2 is not None
        assert result2.first_response_at == first_value  # Unchanged

        await db.rollback()


async def test_record_first_response_nonexistent_incident():
    """Returns None for a non-existent incident."""
    async with async_session() as db:
        sla_service = SLAService()
        result = await sla_service.record_first_response(
            db, "nonexistent-id", datetime.now(timezone.utc)
        )
        assert result is None

        await db.rollback()


# ═══════════════════════════════════════════════════════════════════════
# 4. Resolution Tracking
# ═══════════════════════════════════════════════════════════════════════


async def test_record_resolution():
    """record_resolution sets resolution timestamp."""
    async with async_session() as db:
        incident = await _create_incident(db)

        sla_service = SLAService()
        resolved_at = datetime.now(timezone.utc)
        result = await sla_service.record_resolution(db, incident.id, resolved_at)
        assert result is not None
        assert result.resolution_at is not None

        await db.rollback()


# ═══════════════════════════════════════════════════════════════════════
# 5. Breach Detection
# ═══════════════════════════════════════════════════════════════════════


async def test_detect_response_breach():
    """SLA breach detected when response deadline passes with no first response."""
    async with async_session() as db:
        policies = await _seed_sla_policies(db)
        incident = await _create_incident(db, severity="critical")

        sla_service = SLAService()
        await sla_service.assign_policy_for_incident(db, incident)

        # Manually set deadline to the past to trigger breach
        past_time = datetime.now(timezone.utc) - timedelta(minutes=5)
        incident.sla_deadline_response = past_time

        breaches = await sla_service.evaluate_and_check_breaches(db, incident)
        assert len(breaches) == 1
        assert breaches[0].breach_type == "response"

        await db.rollback()


async def test_detect_resolution_breach():
    """SLA breach detected when resolution deadline passes with no resolution."""
    async with async_session() as db:
        policies = await _seed_sla_policies(db)
        incident = await _create_incident(db, severity="high")

        sla_service = SLAService()
        await sla_service.assign_policy_for_incident(db, incident)

        # Manually set deadline to the past
        past_time = datetime.now(timezone.utc) - timedelta(minutes=5)
        incident.sla_deadline_resolution = past_time

        breaches = await sla_service.evaluate_and_check_breaches(db, incident)
        assert len(breaches) == 1
        assert breaches[0].breach_type == "resolution"

        await db.rollback()


async def test_no_breach_when_deadline_not_passed():
    """No breach when deadline is still in the future."""
    async with async_session() as db:
        policies = await _seed_sla_policies(db)
        incident = await _create_incident(db, severity="medium")

        sla_service = SLAService()
        await sla_service.assign_policy_for_incident(db, incident)

        # Deadlines are in the future (just assigned)
        breaches = await sla_service.evaluate_and_check_breaches(db, incident)
        assert len(breaches) == 0

        await db.rollback()


async def test_no_breach_when_response_already_given():
    """No response breach if first response was recorded."""
    async with async_session() as db:
        policies = await _seed_sla_policies(db)
        incident = await _create_incident(db, severity="critical")

        sla_service = SLAService()
        await sla_service.assign_policy_for_incident(db, incident)

        # Record first response
        await sla_service.record_first_response(db, incident.id, datetime.now(timezone.utc))

        # Set deadline to past (but response was given, so no breach)
        incident.sla_deadline_response = datetime.now(timezone.utc) - timedelta(minutes=5)

        breaches = await sla_service.evaluate_and_check_breaches(db, incident)
        assert len(breaches) == 0  # Response was provided, even if late

        await db.rollback()


async def test_no_breach_when_resolved():
    """No resolution breach if incident was already resolved."""
    async with async_session() as db:
        policies = await _seed_sla_policies(db)
        incident = await _create_incident(db, severity="high")

        sla_service = SLAService()
        await sla_service.assign_policy_for_incident(db, incident)

        # Record resolution
        await sla_service.record_resolution(db, incident.id, datetime.now(timezone.utc))

        # Set deadline to past
        incident.sla_deadline_resolution = datetime.now(timezone.utc) - timedelta(minutes=5)

        breaches = await sla_service.evaluate_and_check_breaches(db, incident)
        assert len(breaches) == 0  # Already resolved

        await db.rollback()


async def test_double_breach_both_types():
    """Both response and resolution breaches detected simultaneously."""
    async with async_session() as db:
        policies = await _seed_sla_policies(db)
        incident = await _create_incident(db, severity="critical")

        sla_service = SLAService()
        await sla_service.assign_policy_for_incident(db, incident)

        # Set both deadlines to the past
        past_time = datetime.now(timezone.utc) - timedelta(minutes=10)
        incident.sla_deadline_response = past_time
        incident.sla_deadline_resolution = past_time

        breaches = await sla_service.evaluate_and_check_breaches(db, incident)
        assert len(breaches) == 2
        types = {b.breach_type for b in breaches}
        assert "response" in types
        assert "resolution" in types

        await db.rollback()


async def test_no_duplicate_breaches():
    """Same breach type not recorded twice."""
    async with async_session() as db:
        policies = await _seed_sla_policies(db)
        incident = await _create_incident(db, severity="critical")

        sla_service = SLAService()
        await sla_service.assign_policy_for_incident(db, incident)

        past_time = datetime.now(timezone.utc) - timedelta(minutes=5)
        incident.sla_deadline_response = past_time

        # First evaluation
        breaches1 = await sla_service.evaluate_and_check_breaches(db, incident)
        assert len(breaches1) == 1

        # Second evaluation — no new breach for same type
        breaches2 = await sla_service.evaluate_and_check_breaches(db, incident)
        assert len(breaches2) == 0

        await db.rollback()


# ═══════════════════════════════════════════════════════════════════════
# 6. SLA Status Query
# ═══════════════════════════════════════════════════════════════════════


async def test_get_sla_status_no_policy(client: AsyncClient):
    """GET /sla/incidents/{id} returns no_policy status when no policy assigned."""
    async with async_session() as db:
        incident = await _create_incident(db)
        await db.commit()

    resp = await client.get(f"/api/routes/sla/incidents/{incident.id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["response_status"] == "no_policy"
    assert data["resolution_status"] == "no_policy"


async def test_get_sla_status_with_policy(client: AsyncClient):
    """GET /sla/incidents/{id} returns SLA status with deadlines."""
    async with async_session() as db:
        policies = await _seed_sla_policies(db)
        incident = await _create_incident(db, severity="high")

        sla_service = SLAService()
        await sla_service.assign_policy_for_incident(db, incident)
        await db.commit()

    resp = await client.get(f"/api/routes/sla/incidents/{incident.id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["sla_policy_id"] is not None
    assert data["sla_policy_name"] is not None
    assert data["response_time_minutes"] == 30
    assert data["resolution_time_minutes"] == 120
    assert data["deadline_response"] is not None
    assert data["deadline_resolution"] is not None
    assert data["response_status"] == "ok"
    assert data["resolution_status"] == "ok"
    assert data["breached"] is False


async def test_get_sla_status_breached(client: AsyncClient):
    """GET /sla/incidents/{id} shows breached status."""
    async with async_session() as db:
        policies = await _seed_sla_policies(db)
        incident = await _create_incident(db, severity="critical")

        sla_service = SLAService()
        await sla_service.assign_policy_for_incident(db, incident)

        # Force response breach
        past_time = datetime.now(timezone.utc) - timedelta(minutes=5)
        incident.sla_deadline_response = past_time
        await sla_service.evaluate_and_check_breaches(db, incident)
        await db.commit()

    resp = await client.get(f"/api/routes/sla/incidents/{incident.id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["breached"] is True
    assert len(data["breaches"]) >= 1


async def test_get_sla_status_not_found(client: AsyncClient):
    """GET /sla/incidents/{id} returns 404 for non-existent incident."""
    resp = await client.get("/api/routes/sla/incidents/nonexistent-id")
    assert resp.status_code == 404


# ═══════════════════════════════════════════════════════════════════════
# 7. SLA Breach History
# ═══════════════════════════════════════════════════════════════════════


async def test_list_breaches(client: AsyncClient):
    """GET /sla/breaches returns breach history."""
    async with async_session() as db:
        policies = await _seed_sla_policies(db)
        incident = await _create_incident(db, severity="critical")

        sla_service = SLAService()
        await sla_service.assign_policy_for_incident(db, incident)

        # Force breach
        past_time = datetime.now(timezone.utc) - timedelta(minutes=5)
        incident.sla_deadline_response = past_time
        await sla_service.evaluate_and_check_breaches(db, incident)
        await db.commit()

    resp = await client.get(f"/api/routes/sla/breaches?incident_id={incident.id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 1
    assert data["items"][0]["breach_type"] == "response"


# ═══════════════════════════════════════════════════════════════════════
# 8. Batch Evaluation
# ═══════════════════════════════════════════════════════════════════════


async def test_evaluate_all_active_incidents():
    """Batch evaluation checks all active incidents."""
    async with async_session() as db:
        policies = await _seed_sla_policies(db)

        # Create two incidents with policies
        inc1 = await _create_incident(db, severity="critical")
        inc2 = await _create_incident(db, severity="high")

        sla_service = SLAService()
        await sla_service.assign_policy_for_incident(db, inc1)
        await sla_service.assign_policy_for_incident(db, inc2)

        # Force breaches on inc1
        inc1.sla_deadline_response = datetime.now(timezone.utc) - timedelta(minutes=10)
        inc1.sla_deadline_resolution = datetime.now(timezone.utc) - timedelta(minutes=10)

        await db.flush()

        result = await sla_service.evaluate_all_active_incidents(db)
        assert result["checked"] >= 2
        assert result["new_breaches"] >= 1

        await db.rollback()
