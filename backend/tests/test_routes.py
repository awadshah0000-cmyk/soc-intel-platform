"""Integration tests for API routes — ingest + investigation."""

import pytest
from httpx import AsyncClient

from app.main import app
@pytest.mark.asyncio
async def test_health_check(client: AsyncClient):
    """GET /health should return 200."""
    response = await client.get("/health")
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_ingest_wazuh_alert(client: AsyncClient):
    """POST /api/routes/ingest with a Wazuh payload."""
    payload = {
        "source": "wazuh",
        "event_type": "authentication_failure",
        "severity": "high",
        "title": "Multiple failed login attempts detected",
        "raw_event": {
            "rule": {
                "level": 10,
                "groups": ["authentication_failure"],
                "description": "Multiple failed login attempts detected",
            },
            "agent": {"name": "client-01"},
            "src_ip": "192.168.1.100",
            "user": "root",
            "timestamp": "2026-05-21T10:30:00Z",
        },
    }
    response = await client.post("/api/routes/ingest", json=payload)
    assert response.status_code == 201
    body = response.json()

    assert "alert_id" in body
    assert "incident_id" in body
    assert "fingerprint" in body
    assert len(body["fingerprint"]) == 64
    assert body["priority_score"] is not None
    assert body["triage_level"] is not None
    assert body["entity_count"] >= 2  # src_ip + username
    assert body["is_new_incident"] is True


@pytest.mark.asyncio
async def test_ingest_generic_minimal(client: AsyncClient):
    """POST /api/routes/ingest with minimal generic payload."""
    payload = {
        "source": "generic",
        "event_type": "scan",
        "severity": "medium",
    }
    response = await client.post("/api/routes/ingest", json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["alert_id"] is not None
    assert body["triage_level"] == "medium"


@pytest.mark.asyncio
async def test_ingest_invalid_severity(client: AsyncClient):
    """POST /api/routes/ingest with invalid severity should fail."""
    payload = {
        "source": "wazuh",
        "event_type": "test",
        "severity": "extreme",
    }
    response = await client.post("/api/routes/ingest", json=payload)
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_ingest_missing_source(client: AsyncClient):
    """POST /api/routes/ingest without source should fail."""
    payload = {"event_type": "test"}
    response = await client.post("/api/routes/ingest", json=payload)
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_investigation_not_found(client: AsyncClient):
    """GET /api/routes/investigation/{id} for non-existent incident."""
    response = await client.get("/api/routes/investigation/non-existent-id")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_investigation_round_trip(client: AsyncClient):
    """Ingest an alert, then retrieve the investigation."""
    # Ingest
    ingest_payload = {
        "source": "splunk",
        "event_type": "windows_security",
        "severity": "critical",
        "title": "Critical security event",
        "raw_event": {
            "sourcetype": "windows_security",
            "severity": "critical",
            "title": "Critical security event",
            "src_ip": "10.0.0.5",
            "user": "admin",
            "host": "dc-01",
        },
    }
    ingest_resp = await client.post("/api/routes/ingest", json=ingest_payload)
    assert ingest_resp.status_code == 201
    ingest_body = ingest_resp.json()
    incident_id = ingest_body["incident_id"]

    # Investigate
    inv_resp = await client.get(f"/api/routes/investigation/{incident_id}")
    assert inv_resp.status_code == 200
    inv_body = inv_resp.json()

    assert inv_body["id"] == incident_id
    assert inv_body["title"] == "Critical security event"
    assert inv_body["status"] == "open"
    assert inv_body["severity"] == "critical"
    assert len(inv_body["alerts"]) >= 1
    assert inv_body["alert_count"] >= 1

    # Verify alert details
    alert = inv_body["alerts"][0]
    assert alert["source"] == "splunk"
    assert alert["fingerprint"] is not None


@pytest.mark.asyncio
async def test_ingest_deduplicates_entities(client: AsyncClient):
    """Ingest two similar alerts and verify entity deduplication."""
    payload = {
        "source": "wazuh",
        "event_type": "brute_force",
        "severity": "high",
        "raw_event": {
            "rule": {"level": 10, "groups": ["brute_force"], "description": "SSH brute force"},
            "src_ip": "10.0.0.1",
        },
    }
    resp1 = await client.post("/api/routes/ingest", json=payload)
    resp2 = await client.post("/api/routes/ingest", json=payload)
    assert resp1.status_code == 201
    assert resp2.status_code == 201

    body1 = resp1.json()
    body2 = resp2.json()

    # Second ingest should correlate to the same incident (fingerprint match)
    assert body2["incident_id"] == body1["incident_id"]
    # But should NOT be a new incident
    assert body2["is_new_incident"] is False


# ── Decision endpoint tests ────────────────────────────────────────────


@pytest.mark.asyncio
async def test_decision_dismiss(client: AsyncClient):
    """POST /api/routes/investigation/{id}/action with dismiss."""
    # First, ingest an alert to create an incident
    ingest_payload = {"source": "generic", "event_type": "test", "severity": "low"}
    ingest_resp = await client.post("/api/routes/ingest", json=ingest_payload)
    assert ingest_resp.status_code == 201
    incident_id = ingest_resp.json()["incident_id"]

    # Dismiss the incident
    decision_payload = {
        "action": "dismiss",
        "analyst_id": "analyst-01",
        "reason": "False positive — benign scanning activity",
    }
    resp = await client.post(
        f"/api/routes/investigation/{incident_id}/action",
        json=decision_payload,
    )
    assert resp.status_code == 201
    body = resp.json()

    assert body["action"] == "dismiss"
    assert body["analyst_id"] == "analyst-01"
    assert body["reason"] == "False positive — benign scanning activity"
    assert body["incident_id"] == incident_id
    assert "created_at" in body

    # Verify incident status changed to closed
    inv_resp = await client.get(f"/api/routes/investigation/{incident_id}")
    assert inv_resp.status_code == 200
    assert inv_resp.json()["status"] == "closed"

    # Verify decision appears in investigation
    decisions = inv_resp.json()["decisions"]
    assert len(decisions) >= 1
    assert decisions[-1]["action"] == "dismiss"


@pytest.mark.asyncio
async def test_decision_escalate(client: AsyncClient):
    """POST /api/routes/investigation/{id}/action with escalate."""
    ingest_payload = {"source": "wazuh", "event_type": "malware", "severity": "critical"}
    ingest_resp = await client.post("/api/routes/ingest", json=ingest_payload)
    assert ingest_resp.status_code == 201
    incident_id = ingest_resp.json()["incident_id"]

    resp = await client.post(
        f"/api/routes/investigation/{incident_id}/action",
        json={"action": "escalate", "analyst_id": "analyst-02"},
    )
    assert resp.status_code == 201
    assert resp.json()["action"] == "escalate"

    # Verify incident status changed
    inv_resp = await client.get(f"/api/routes/investigation/{incident_id}")
    assert inv_resp.json()["status"] == "escalated"


@pytest.mark.asyncio
async def test_decision_investigate(client: AsyncClient):
    """POST /api/routes/investigation/{id}/action with investigate."""
    ingest_payload = {"source": "splunk", "event_type": "anomaly", "severity": "medium"}
    ingest_resp = await client.post("/api/routes/ingest", json=ingest_payload)
    assert ingest_resp.status_code == 201
    incident_id = ingest_resp.json()["incident_id"]

    resp = await client.post(
        f"/api/routes/investigation/{incident_id}/action",
        json={"action": "investigate", "analyst_id": "analyst-03", "reason": "Investigating unusual outbound traffic"},
    )
    assert resp.status_code == 201
    assert resp.json()["action"] == "investigate"

    inv_resp = await client.get(f"/api/routes/investigation/{incident_id}")
    assert inv_resp.json()["status"] == "under_investigation"


@pytest.mark.asyncio
async def test_decision_invalid_action(client: AsyncClient):
    """POST /api/routes/investigation/{id}/action with invalid action."""
    ingest_payload = {"source": "generic", "event_type": "test", "severity": "low"}
    ingest_resp = await client.post("/api/routes/ingest", json=ingest_payload)
    assert ingest_resp.status_code == 201
    incident_id = ingest_resp.json()["incident_id"]

    resp = await client.post(
        f"/api/routes/investigation/{incident_id}/action",
        json={"action": "delete", "analyst_id": "analyst-01"},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_decision_incident_not_found(client: AsyncClient):
    """POST /api/routes/investigation/{id}/action for non-existent incident."""
    resp = await client.post(
        "/api/routes/investigation/non-existent-id/action",
        json={"action": "dismiss", "analyst_id": "analyst-01"},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_decision_immutable_append_only(client: AsyncClient):
    """Decisions are append-only — multiple decisions accumulate."""
    ingest_payload = {"source": "generic", "event_type": "test", "severity": "low"}
    ingest_resp = await client.post("/api/routes/ingest", json=ingest_payload)
    assert ingest_resp.status_code == 201
    incident_id = ingest_resp.json()["incident_id"]

    # Make two decisions in sequence
    resp1 = await client.post(
        f"/api/routes/investigation/{incident_id}/action",
        json={"action": "investigate", "analyst_id": "analyst-01", "reason": "Initial review"},
    )
    assert resp1.status_code == 201

    resp2 = await client.post(
        f"/api/routes/investigation/{incident_id}/action",
        json={"action": "escalate", "analyst_id": "analyst-02", "reason": "Found malicious indicators"},
    )
    assert resp2.status_code == 201

    # Investigation should show both decisions
    inv_resp = await client.get(f"/api/routes/investigation/{incident_id}")
    decisions = inv_resp.json()["decisions"]
    assert len(decisions) >= 2
    assert decisions[-2]["action"] == "investigate"
    assert decisions[-1]["action"] == "escalate"
