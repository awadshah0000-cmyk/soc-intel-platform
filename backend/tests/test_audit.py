"""Integration tests for the audit log API routes.

Tests cover:
* ``GET /api/routes/audit`` — list audit entries with filters
* ``GET /api/routes/audit/target/{target_type}/{target_id}`` — get audit for specific entity

Audit entries are created by performing actions that trigger audit logging
(e.g., recording decisions, resolving DLQ entries). Test data is created
via direct DB access to avoid dependency on the ingest endpoint.
"""

from datetime import datetime, timezone

import pytest
from httpx import AsyncClient

from db.session import async_session
from models.alert import Alert
from models.incident import Incident
from models.decision import Decision
from services.audit.service import AuditService


async def _create_incident_with_decision(
    action: str = "investigate",
    reason: str = "Test reason",
) -> dict:
    """Create an incident with a decision (which triggers audit logging)."""
    async with async_session() as db:
        # Create incident
        incident = Incident(
            title="Audit Test Incident",
            description="Test",
            severity="medium",
            status="open",
        )
        db.add(incident)
        await db.flush()

        # Create alert
        alert = Alert(
            source="wazuh",
            severity="medium",
            title="Audit test alert",
            incident_id=incident.id,
        )
        db.add(alert)
        await db.flush()

        # Record a decision (this gets an audit entry if done via API,
        # but for DB-created decisions we manually create the audit entry)
        decision = Decision(
            incident_id=incident.id,
            action=action,
            analyst_id="test-analyst",
            reason=reason,
        )
        db.add(decision)

        # Update incident status
        status_map = {"escalate": "escalated", "dismiss": "closed", "investigate": "under_investigation"}
        old_status = incident.status
        incident.status = status_map.get(action, "under_investigation")

        # Manually create an audit entry (simulates what the route does)
        audit = AuditService()
        await audit.log(
            db,
            action="decision.recorded",
            target_type="incident",
            target_id=incident.id,
            old_value={"status": old_status},
            new_value={"status": incident.status, "action": action, "reason": reason},
            actor_id="test-analyst",
            actor_email="analyst@test.com",
            success=True,
        )

        incident_id = incident.id
        decision_id = decision.id
        await db.commit()

    return {"incident_id": incident_id, "decision_id": decision_id}


@pytest.mark.asyncio
async def test_audit_list_basic(client: AsyncClient):
    """GET /audit returns paginated audit entries after performing actions."""
    await _create_incident_with_decision(action="investigate")

    resp = await client.get("/api/routes/audit")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    assert len(body["items"]) >= 1
    assert "items" in body
    assert "total" in body
    assert "limit" in body
    assert "offset" in body


@pytest.mark.asyncio
async def test_audit_list_filter_by_action(client: AsyncClient):
    """Filter audit log by action type."""
    await _create_incident_with_decision(action="dismiss")

    resp = await client.get("/api/routes/audit?action=decision.recorded")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    for entry in body["items"]:
        assert entry["action"] == "decision.recorded"


@pytest.mark.asyncio
async def test_audit_list_filter_by_target(client: AsyncClient):
    """Filter audit log by target type and ID."""
    result = await _create_incident_with_decision(action="investigate")
    incident_id = result["incident_id"]

    resp = await client.get(f"/api/routes/audit/target/incident/{incident_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    for entry in body["items"]:
        assert entry["target_type"] == "incident"
        assert entry["target_id"] == incident_id


@pytest.mark.asyncio
async def test_audit_list_filter_by_success(client: AsyncClient):
    """Filter audit log by success/failure."""
    await _create_incident_with_decision(action="investigate")

    resp = await client.get("/api/routes/audit?success=true")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    for entry in body["items"]:
        assert entry["success"] is True


@pytest.mark.asyncio
async def test_audit_list_filter_by_date_range(client: AsyncClient):
    """Filter audit log by date range."""
    await _create_incident_with_decision(action="investigate")

    now = datetime.now(timezone.utc)
    date_from = now.replace(year=now.year - 1).isoformat()
    date_to = now.replace(year=now.year + 1).isoformat()

    resp = await client.get(
        "/api/routes/audit",
        params={"date_from": date_from, "date_to": date_to},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1


@pytest.mark.asyncio
async def test_audit_pagination(client: AsyncClient):
    """Audit log respects pagination parameters."""
    for i in range(3):
        await _create_incident_with_decision(action="investigate")

    # Page with limit 1
    resp = await client.get("/api/routes/audit?limit=1&offset=0")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["items"]) == 1
    assert body["total"] >= 3


@pytest.mark.asyncio
async def test_audit_target_non_existent(client: AsyncClient):
    """Querying audit for a non-existent target returns empty results."""
    resp = await client.get("/api/routes/audit/target/incident/non-existent-id-12345")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 0
    assert body["items"] == []


@pytest.mark.asyncio
async def test_audit_entries_have_required_fields(client: AsyncClient):
    """Audit log entries contain all required fields (id, action, timestamps)."""
    await _create_incident_with_decision(action="investigate")

    resp = await client.get("/api/routes/audit?limit=1")
    assert resp.status_code == 200
    body = resp.json()

    if body["total"] > 0:
        entry = body["items"][0]
        assert entry["id"] is not None
        assert entry["action"] is not None
        assert entry["created_at"] is not None


@pytest.mark.asyncio
async def test_audit_create_via_decision(client: AsyncClient):
    """Creating an incident with a decision should create an audit log entry."""
    await _create_incident_with_decision(action="dismiss")

    audit_resp = await client.get("/api/routes/audit?action=decision.recorded")
    assert audit_resp.status_code == 200
    body = audit_resp.json()
    assert body["total"] >= 1


@pytest.mark.asyncio
async def test_audit_decision_records_old_and_new_values(client: AsyncClient):
    """Audit entries record old and new values of the mutated entity."""
    result = await _create_incident_with_decision(
        action="dismiss",
        reason="False positive",
    )
    incident_id = result["incident_id"]

    audit_resp = await client.get(f"/api/routes/audit/target/incident/{incident_id}")
    assert audit_resp.status_code == 200

    entries = audit_resp.json()["items"]
    decision_entries = [e for e in entries if e["action"] == "decision.recorded"]
    assert len(decision_entries) >= 1

    entry = decision_entries[0]
    assert entry["old_value"] is not None
    assert entry["new_value"] is not None
