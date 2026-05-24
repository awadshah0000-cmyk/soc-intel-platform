"""Tests for the GET /api/routes/entities/by-value/{value} compatibility route."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_entity_by_value_found(client: AsyncClient):
    """GET /entities/by-value/{value} returns entity profile."""
    # Ingest an alert to create entities
    ingest_resp = await client.post(
        "/api/routes/ingest",
        json={
            "source": "splunk",
            "event_type": "scan",
            "severity": "low",
            "raw_event": {"src_ip": "10.0.0.42", "user": "test_user_val"},
        },
    )
    assert ingest_resp.status_code == 201

    # Look up entity by value
    resp = await client.get(
        "/api/routes/entities/by-value/10.0.0.42?entity_type=ip"
    )
    assert resp.status_code == 200
    body = resp.json()

    assert body["value"] == "10.0.0.42"
    assert body["entity_type"] == "ip"
    assert body["alert_count"] >= 1
    assert body["incident_count"] >= 1
    assert len(body["alerts"]) >= 1
    assert len(body["incidents"]) >= 1


@pytest.mark.asyncio
async def test_entity_by_value_not_found(client: AsyncClient):
    """GET /entities/by-value/{value} with unknown value returns 404."""
    resp = await client.get(
        "/api/routes/entities/by-value/unknown-value?entity_type=ip"
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_entity_by_value_missing_type(client: AsyncClient):
    """GET /entities/by-value/{value} without entity_type returns 422."""
    resp = await client.get("/api/routes/entities/by-value/10.0.0.1")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_entity_by_value_username(client: AsyncClient):
    """GET /entities/by-value/{value} works for usernames."""
    # First ingest an alert with a username to create the entity
    ingest_resp = await client.post(
        "/api/routes/ingest",
        json={
            "source": "splunk",
            "event_type": "scan",
            "severity": "low",
            "raw_event": {"src_ip": "10.0.0.42", "user": "test_user_val"},
        },
    )
    assert ingest_resp.status_code == 201

    resp = await client.get(
        "/api/routes/entities/by-value/test_user_val?entity_type=username"
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["entity_type"] == "username"
    assert body["value"] == "test_user_val"
