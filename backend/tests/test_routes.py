"""Integration tests for API routes — ingest + investigation."""

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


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
