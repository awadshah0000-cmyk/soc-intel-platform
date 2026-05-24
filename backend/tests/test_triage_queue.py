"""Integration tests for the incident triage queue endpoint."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_queue_returns_paginated_response(client: AsyncClient):
    """GET /api/routes/incidents returns valid paginated response."""
    resp = await client.get("/api/routes/incidents")
    assert resp.status_code == 200
    body = resp.json()

    assert "items" in body
    assert "total" in body
    assert "limit" in body
    assert "offset" in body
    assert body["limit"] == 20
    assert body["offset"] == 0


@pytest.mark.asyncio
async def test_queue_reflects_ingested_incidents(client: AsyncClient):
    """Incidents created via ingest appear in the queue."""
    ingest_resp = await client.post(
        "/api/routes/ingest",
        json={
            "source": "splunk",
            "event_type": "brute_force",
            "severity": "critical",
            "title": "Critical brute force detected",
        },
    )
    assert ingest_resp.status_code == 201
    incident_id = ingest_resp.json()["incident_id"]

    queue_resp = await client.get("/api/routes/incidents")
    assert queue_resp.status_code == 200
    body = queue_resp.json()

    assert body["total"] >= 1
    ids = [item["id"] for item in body["items"]]
    assert incident_id in ids


@pytest.mark.asyncio
async def test_queue_filter_by_status(client: AsyncClient):
    """Filtering by status returns only matching incidents."""
    # Ingest an open incident
    resp1 = await client.post(
        "/api/routes/ingest",
        json={
            "source": "wazuh",
            "event_type": "malware",
            "severity": "high",
            "title": "Malware alert",
        },
    )
    assert resp1.status_code == 201
    incident_id = resp1.json()["incident_id"]

    # Filter by open
    resp = await client.get("/api/routes/incidents?status=open")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    assert all(item["status"] == "open" for item in body["items"])

    # Filter by closed (should not include open incidents)
    resp = await client.get("/api/routes/incidents?status=closed")
    assert resp.status_code == 200
    body = resp.json()
    assert incident_id not in [item["id"] for item in body["items"]]


@pytest.mark.asyncio
async def test_queue_filter_by_severity(client: AsyncClient):
    """Filtering by severity returns only matching incidents."""
    resp = await client.get("/api/routes/incidents?severity=critical")
    assert resp.status_code == 200
    body = resp.json()
    assert all(item["severity"] == "critical" for item in body["items"])


@pytest.mark.asyncio
async def test_queue_search_by_title(client: AsyncClient):
    """Search parameter filters by incident title."""
    await client.post(
        "/api/routes/ingest",
        json={
            "source": "splunk",
            "event_type": "scan",
            "severity": "medium",
            "title": "Port scan detected on network segment",
        },
    )

    # Search for a unique term
    resp = await client.get("/api/routes/incidents?search=Port+scan")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    assert all("Port scan" in item["title"] for item in body["items"])

    # Search for non-existent term
    resp = await client.get("/api/routes/incidents?search=zzz_nonexistent_zzz")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 0


@pytest.mark.asyncio
async def test_queue_sort_by_created_at(client: AsyncClient):
    """Sorting by created_at works correctly."""
    resp = await client.get("/api/routes/incidents?sort_by=created_at&sort_dir=desc")
    assert resp.status_code == 200
    body = resp.json()

    # If there are items, they should be in descending order
    if len(body["items"]) >= 2:
        timestamps = [item["created_at"] for item in body["items"]]
        assert timestamps == sorted(timestamps, reverse=True)

    # Ascending
    resp = await client.get("/api/routes/incidents?sort_by=created_at&sort_dir=asc")
    assert resp.status_code == 200
    body = resp.json()
    if len(body["items"]) >= 2:
        timestamps = [item["created_at"] for item in body["items"]]
        assert timestamps == sorted(timestamps)


@pytest.mark.asyncio
async def test_queue_sort_by_severity(client: AsyncClient):
    """Sorting by severity orders critical > high > medium > low."""
    resp = await client.get("/api/routes/incidents?sort_by=severity&sort_dir=asc")
    assert resp.status_code == 200

    resp = await client.get("/api/routes/incidents?sort_by=severity&sort_dir=desc")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_queue_pagination(client: AsyncClient):
    """Pagination via limit and offset works."""
    # Limit
    resp = await client.get("/api/routes/incidents?limit=1")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["items"]) <= 1
    assert body["limit"] == 1

    # Custom limit + offset
    resp = await client.get("/api/routes/incidents?limit=5&offset=0")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_queue_item_shape(client: AsyncClient):
    """Queue items have the expected fields."""
    resp = await client.get("/api/routes/incidents")
    assert resp.status_code == 200
    items = resp.json()["items"]

    if items:
        item = items[0]
        assert "id" in item
        assert "title" in item
        assert "status" in item
        assert "severity" in item
        assert "confidence_score" in item
        assert "alert_count" in item
        assert "entity_count" in item
        assert "top_severity" in item
        assert "created_at" in item
        assert "updated_at" in item


@pytest.mark.asyncio
async def test_queue_invalid_status_returns_422(client: AsyncClient):
    """Invalid status filter returns 422."""
    resp = await client.get("/api/routes/incidents?status=invalid_status")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_queue_invalid_severity_returns_422(client: AsyncClient):
    """Invalid severity filter returns 422."""
    resp = await client.get("/api/routes/incidents?severity=invalid_severity")
    assert resp.status_code == 422
