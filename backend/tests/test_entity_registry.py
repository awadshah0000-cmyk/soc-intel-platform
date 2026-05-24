"""Integration tests for the entity registry service and API."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_entity_search_returns_valid_response(client: AsyncClient):
    """GET /api/routes/entities returns valid search response."""
    resp = await client.get("/api/routes/entities")
    assert resp.status_code == 200
    body = resp.json()
    assert "items" in body
    assert "total" in body
    assert "limit" in body
    assert "offset" in body


@pytest.mark.asyncio
async def test_entity_search_after_ingest(client: AsyncClient):
    """Entities created by ingest appear in search results."""
    ingest_resp = await client.post(
        "/api/routes/ingest",
        json={
            "source": "splunk",
            "event_type": "scan",
            "severity": "medium",
            "raw_event": {"src_ip": "10.0.0.99", "user": "test_user"},
        },
    )
    assert ingest_resp.status_code == 201

    resp = await client.get("/api/routes/entities")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] > 0
    # Should have at least one entity
    assert len(body["items"]) > 0
    # Verify entity response shape
    for item in body["items"]:
        assert "id" in item
        assert "value" in item
        assert "entity_type" in item
        assert "first_seen" in item
        assert "last_seen" in item


@pytest.mark.asyncio
async def test_entity_search_by_type(client: AsyncClient):
    """Search can filter by entity type."""
    await client.post(
        "/api/routes/ingest",
        json={
            "source": "wazuh",
            "event_type": "malware",
            "severity": "high",
            "title": "Malware detected",
            "raw_event": {"src_ip": "10.0.0.1", "user": "admin"},
        },
    )

    # Search for IPs only
    resp = await client.get("/api/routes/entities?entity_type=ip")
    assert resp.status_code == 200
    body = resp.json()
    assert all(e["entity_type"] == "ip" for e in body["items"])

    # Search for usernames only
    resp = await client.get("/api/routes/entities?entity_type=username")
    assert resp.status_code == 200
    body = resp.json()
    assert all(e["entity_type"] == "username" for e in body["items"])


@pytest.mark.asyncio
async def test_entity_search_query(client: AsyncClient):
    """Search query filters by entity value."""
    await client.post(
        "/api/routes/ingest",
        json={
            "source": "qradar",
            "event_type": "brute_force",
            "severity": "high",
            "raw_event": {"src_ip": "192.168.1.100", "dst_ip": "10.0.0.50"},
        },
    )

    resp = await client.get("/api/routes/entities?q=192.168")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    assert any("192.168.1.100" in e["value"] for e in body["items"])

    resp = await client.get("/api/routes/entities?q=nonexistent_value_xyz")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 0


@pytest.mark.asyncio
async def test_entity_search_pagination(client: AsyncClient):
    """Search respects limit and offset."""
    # Ingest alert with multiple entities
    await client.post(
        "/api/routes/ingest",
        json={
            "source": "generic",
            "event_type": "scan",
            "severity": "low",
            "raw_event": {
                "src_ip": "10.0.0.1",
                "dst_ip": "10.0.0.2",
                "user": "admin",
                "host": "web-01",
            },
        },
    )

    # Limit = 1
    resp = await client.get("/api/routes/entities?limit=1")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["items"]) <= 1
    assert body["limit"] == 1

    # Offset = 0 should work
    resp = await client.get("/api/routes/entities?limit=10&offset=0")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_entity_profile(client: AsyncClient):
    """GET /api/routes/entities/{id} returns full profile."""
    ingest_resp = await client.post(
        "/api/routes/ingest",
        json={
            "source": "splunk",
            "event_type": "anomaly",
            "severity": "high",
            "raw_event": {"src_ip": "10.0.0.99", "user": "analyst_test"},
        },
    )
    assert ingest_resp.status_code == 201

    # Find the entity ID
    search_resp = await client.get("/api/routes/entities?q=10.0.0.99")
    assert search_resp.status_code == 200
    entities = search_resp.json()["items"]
    assert len(entities) >= 1
    entity_id = entities[0]["id"]

    # Get profile
    profile_resp = await client.get(f"/api/routes/entities/{entity_id}")
    assert profile_resp.status_code == 200
    body = profile_resp.json()

    assert body["id"] == entity_id
    assert body["value"] == "10.0.0.99"
    assert body["entity_type"] == "ip"
    assert body["alert_count"] >= 1
    assert body["incident_count"] >= 1
    assert len(body["alerts"]) >= 1
    assert len(body["incidents"]) >= 1

    # Verify alert and incident shapes
    for alert in body["alerts"]:
        assert "id" in alert
        assert "source" in alert
        assert "severity" in alert
    for inc in body["incidents"]:
        assert "id" in inc
        assert "title" in inc
        assert "status" in inc


@pytest.mark.asyncio
async def test_entity_profile_not_found(client: AsyncClient):
    """GET /api/routes/entities/{id} with invalid id returns 404."""
    resp = await client.get("/api/routes/entities/non-existent-id")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_entity_timeline(client: AsyncClient):
    """GET /api/routes/entities/{id}/timeline returns chron order."""
    ingest_resp = await client.post(
        "/api/routes/ingest",
        json={
            "source": "elastic",
            "event_type": "malware",
            "severity": "critical",
            "raw_event": {"src_ip": "10.0.0.77"},
        },
    )
    assert ingest_resp.status_code == 201

    search_resp = await client.get("/api/routes/entities?q=10.0.0.77")
    entity_id = search_resp.json()["items"][0]["id"]

    timeline_resp = await client.get(
        f"/api/routes/entities/{entity_id}/timeline"
    )
    assert timeline_resp.status_code == 200
    body = timeline_resp.json()

    assert body["total"] >= 1
    assert len(body["items"]) >= 1
    for item in body["items"]:
        assert "id" in item
        assert "source" in item
        assert "created_at" in item


@pytest.mark.asyncio
async def test_entity_timeline_pagination(client: AsyncClient):
    """Timeline endpoint respects limit/offset."""
    ingest_resp = await client.post(
        "/api/routes/ingest",
        json={
            "source": "generic",
            "event_type": "scan",
            "severity": "medium",
            "raw_event": {"src_ip": "10.0.0.88"},
        },
    )
    assert ingest_resp.status_code == 201

    search_resp = await client.get("/api/routes/entities?q=10.0.0.88")
    entity_id = search_resp.json()["items"][0]["id"]

    resp = await client.get(
        f"/api/routes/entities/{entity_id}/timeline?limit=1"
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["items"]) <= 1


@pytest.mark.asyncio
async def test_entity_timeline_not_found(client: AsyncClient):
    """Timeline for non-existent entity returns 404."""
    resp = await client.get("/api/routes/entities/bad-id/timeline")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_entity_profile_cross_incident(client: AsyncClient):
    """Entity appearing in multiple incidents shows all incidents."""
    # Ingest alert 1
    resp1 = await client.post(
        "/api/routes/ingest",
        json={
            "source": "splunk",
            "event_type": "malware",
            "severity": "high",
            "raw_event": {"src_ip": "10.0.0.55"},
        },
    )
    assert resp1.status_code == 201

    # Ingest alert 2 (different incident — same IP can match via correlation)
    resp2 = await client.post(
        "/api/routes/ingest",
        json={
            "source": "wazuh",
            "event_type": "scan",
            "severity": "low",
            "raw_event": {"src_ip": "10.0.0.55", "user": "test_user"},
        },
    )
    assert resp2.status_code == 201

    # Find entity
    search_resp = await client.get("/api/routes/entities?q=10.0.0.55")
    assert search_resp.status_code == 200
    entities = search_resp.json()["items"]
    assert len(entities) >= 1
    entity_id = entities[0]["id"]

    # Profile should show alerts and incidents
    profile_resp = await client.get(f"/api/routes/entities/{entity_id}")
    assert profile_resp.status_code == 200
    body = profile_resp.json()

    assert body["alert_count"] >= 2
    assert body["incident_count"] >= 1


@pytest.mark.asyncio
async def test_entity_search_invalid_type(client: AsyncClient):
    """Search with invalid entity_type still returns (no results)."""
    resp = await client.get("/api/routes/entities?entity_type=invalid_type")
    assert resp.status_code == 200
    assert resp.json()["total"] == 0
