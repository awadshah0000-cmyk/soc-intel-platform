"""Tests for the search API routes — incidents, entities, IOCs, and operational views.

Tests cover all six search endpoints:
* ``GET /api/routes/search/incidents``
* ``GET /api/routes/search/entities``
* ``GET /api/routes/search/iocs``
* ``GET /api/routes/search/stale-incidents``
* ``GET /api/routes/search/unassigned-incidents``
* ``GET /api/routes/search/analyst-workload``

Prerequisite data is created directly via async_session to avoid
dependency on the ingest endpoint (which may have rate-limiter
interference in certain test environments).
"""

import os
import uuid
from datetime import datetime, timezone

import pytest
from httpx import AsyncClient

from db.session import async_session
from models.alert import Alert
from models.entity import AlertEntityMap, Entity
from models.incident import Incident
from models.ioc import IOCResult


async def _seed_incident(
    title: str = "Test Incident",
    severity: str = "medium",
    status: str = "open",
    assigned_to: str | None = None,
) -> dict:
    """Create a minimal incident with one linked alert and return IDs."""
    async with async_session() as db:
        incident = Incident(
            title=title,
            description=title,
            severity=severity,
            status=status,
            assigned_to=assigned_to,
        )
        db.add(incident)
        await db.flush()

        alert = Alert(
            source="wazuh",
            severity=severity,
            title=title,
            fingerprint=uuid.uuid4().hex,
        )
        alert.incident_id = incident.id
        db.add(alert)
        await db.flush()

        incident_id = incident.id
        alert_id = alert.id
        await db.commit()

    return {"incident_id": incident_id, "alert_id": alert_id}


async def _seed_entity(value: str, entity_type: str = "ip") -> dict:
    """Create an entity and link it to an alert."""
    async with async_session() as db:
        alert = Alert(
            source="generic",
            severity="low",
            title="Entity test alert",
            fingerprint=uuid.uuid4().hex,
        )
        db.add(alert)
        await db.flush()

        entity = Entity(
            value=value,
            entity_type=entity_type,
            first_seen=datetime.now(timezone.utc),
            last_seen=datetime.now(timezone.utc),
        )
        db.add(entity)
        await db.flush()

        link = AlertEntityMap(alert_id=alert.id, entity_id=entity.id)
        db.add(link)

        # Create an incident and link alert to it
        incident = Incident(title="Entity test incident", severity="low")
        db.add(incident)
        await db.flush()
        alert.incident_id = incident.id

        await db.commit()

    return {"entity_id": entity.id, "alert_id": alert.id, "incident_id": incident.id}


async def _seed_ioc(ioc_value: str, verdict: str = "malicious", source: str = "virustotal") -> dict:
    """Create an IOC result linked to an alert."""
    async with async_session() as db:
        alert = Alert(
            source="generic",
            severity="medium",
            title="IOC test alert",
            fingerprint=uuid.uuid4().hex,
        )
        db.add(alert)
        await db.flush()

        incident = Incident(title="IOC test incident", severity="medium")
        db.add(incident)
        await db.flush()
        alert.incident_id = incident.id

        ioc = IOCResult(
            alert_id=alert.id,
            ioc_value=ioc_value,
            source=source,
            verdict=verdict,
            confidence=0.95,
        )
        db.add(ioc)
        await db.commit()

    return {"ioc_id": ioc.id, "alert_id": alert.id, "incident_id": incident.id}


# ═══════════════════════════════════════════════════════════════════════
# Incident search tests
# ═══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_search_incidents_basic(client: AsyncClient):
    """Search incidents returns seeded incidents."""
    await _seed_incident(title="Ransomware detected", severity="critical")
    await _seed_incident(title="SSH brute force", severity="medium")

    search_resp = await client.get("/api/routes/search/incidents")
    assert search_resp.status_code == 200
    body = search_resp.json()
    assert body["total"] >= 2
    assert len(body["items"]) >= 2
    assert body["limit"] == 20
    assert body["offset"] == 0


@pytest.mark.asyncio
async def test_search_incidents_by_status(client: AsyncClient):
    """Search incidents filtered by status."""
    await _seed_incident(status="open")
    await _seed_incident(status="closed")

    search_resp = await client.get("/api/routes/search/incidents?status=open")
    assert search_resp.status_code == 200
    body = search_resp.json()
    assert body["total"] >= 1
    for item in body["items"]:
        assert item["status"] == "open"


@pytest.mark.asyncio
async def test_search_incidents_by_severity(client: AsyncClient):
    """Search incidents filtered by severity."""
    await _seed_incident(severity="critical")
    await _seed_incident(severity="low")

    search_resp = await client.get("/api/routes/search/incidents?severity=critical")
    assert search_resp.status_code == 200
    body = search_resp.json()
    assert body["total"] >= 1
    for item in body["items"]:
        assert item["severity"] == "critical"


@pytest.mark.asyncio
async def test_search_incidents_by_query(client: AsyncClient):
    """Search incidents with full-text query on title."""
    await _seed_incident(title="UniqueMalwareEvent-XYZ")

    search_resp = await client.get("/api/routes/search/incidents?q=UniqueMalwareEvent-XYZ")
    assert search_resp.status_code == 200
    body = search_resp.json()
    assert body["total"] >= 1
    assert any("UniqueMalwareEvent-XYZ" in item["title"] for item in body["items"])


@pytest.mark.asyncio
async def test_search_incidents_pagination(client: AsyncClient):
    """Search incidents respects limit and offset."""
    for i in range(3):
        await _seed_incident(title=f"PaginateTest-{i}")

    # First page: limit 1
    resp1 = await client.get("/api/routes/search/incidents?limit=1&offset=0")
    assert resp1.status_code == 200
    body1 = resp1.json()
    assert len(body1["items"]) == 1
    assert body1["total"] >= 3

    # Second page: offset 1
    resp2 = await client.get("/api/routes/search/incidents?limit=1&offset=1")
    assert resp2.status_code == 200
    body2 = resp2.json()
    assert len(body2["items"]) == 1
    assert body1["items"][0]["id"] != body2["items"][0]["id"]


@pytest.mark.asyncio
async def test_search_incidents_empty_result(client: AsyncClient):
    """Search for a non-existent query returns empty results."""
    resp = await client.get("/api/routes/search/incidents?q=ZZZZNONEXISTENT12345")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 0
    assert body["items"] == []


@pytest.mark.asyncio
async def test_search_incidents_sort_and_direction(client: AsyncClient):
    """Search incidents supports sort_by and sort_dir parameters."""
    await _seed_incident(title="Sort test incident")

    resp = await client.get("/api/routes/search/incidents?sort_by=created_at&sort_dir=asc")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["items"]) >= 1


# ═══════════════════════════════════════════════════════════════════════
# Entity search tests
# ═══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_search_entities_basic(client: AsyncClient):
    """Search entities returns seeded entities."""
    await _seed_entity("10.0.0.99", "ip")
    await _seed_entity("admin", "username")

    search_resp = await client.get("/api/routes/search/entities")
    assert search_resp.status_code == 200
    body = search_resp.json()
    assert body["total"] >= 2
    assert body["limit"] == 20


@pytest.mark.asyncio
async def test_search_entities_by_type(client: AsyncClient):
    """Search entities filtered by entity type."""
    await _seed_entity("10.0.0.50", "ip")
    await _seed_entity("server-01", "hostname")

    search_resp = await client.get("/api/routes/search/entities?entity_type=ip")
    assert search_resp.status_code == 200
    body = search_resp.json()
    assert body["total"] >= 1
    for item in body["items"]:
        assert item["entity_type"] == "ip"


@pytest.mark.asyncio
async def test_search_entities_by_query(client: AsyncClient):
    """Search entities by value query."""
    await _seed_entity("UniqueHost99", "hostname")

    search_resp = await client.get("/api/routes/search/entities?q=UniqueHost99")
    assert search_resp.status_code == 200
    body = search_resp.json()
    assert body["total"] >= 1
    assert any("UniqueHost99" in item["value"] for item in body["items"])


# ═══════════════════════════════════════════════════════════════════════
# IOC search tests
# ═══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_search_iocs_basic(client: AsyncClient):
    """Search IOCs returns seeded IOC results."""
    await _seed_ioc("evil.exe")

    search_resp = await client.get("/api/routes/search/iocs")
    assert search_resp.status_code == 200
    body = search_resp.json()
    assert body["total"] >= 1
    assert body["limit"] == 20


@pytest.mark.asyncio
async def test_search_iocs_with_filters(client: AsyncClient):
    """Search IOCs with verdict and source filters."""
    await _seed_ioc("malware.exe", verdict="malicious", source="virustotal")
    await _seed_ioc("clean.exe", verdict="clean", source="abuseipdb")

    resp = await client.get("/api/routes/search/iocs?verdict=malicious")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    for item in body["items"]:
        assert item["verdict"] == "malicious"


# ═══════════════════════════════════════════════════════════════════════
# Operational view tests
# ═══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
@pytest.mark.skipif(
    "sqlite" in os.environ.get("TEST_DATABASE_URL", "sqlite"),
    reason="Stale-incidents uses PostgreSQL INTERVAL syntax not supported on SQLite",
)
async def test_search_stale_incidents_requires_analyst_role(client: AsyncClient):
    """GET /search/stale-incidents requires at least analyst role.

    Uses PostgreSQL INTERVAL syntax — skipped on SQLite.
    """
    resp = await client.get("/api/routes/search/stale-incidents?stale_hours=24")
    assert resp.status_code not in (401, 403), f"Auth error for stale-incidents: {resp.status_code}"


@pytest.mark.asyncio
async def test_search_unassigned_incidents(client: AsyncClient):
    """Search unassigned incidents returns incidents with no analyst."""
    await _seed_incident(assigned_to=None)

    resp = await client.get("/api/routes/search/unassigned-incidents")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    for item in body["items"]:
        assert "created_at" in item


@pytest.mark.asyncio
async def test_search_analyst_workload(client: AsyncClient):
    """Analyst workload returns list of analysts with counts."""
    resp = await client.get("/api/routes/search/analyst-workload")
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body, list)


# ═══════════════════════════════════════════════════════════════════════
# Stale-incidents functional tests (PostgreSQL only)
# ═══════════════════════════════════════════════════════════════════════


@pytest.mark.skipif(
    "sqlite" in os.environ.get("TEST_DATABASE_URL", "sqlite"),
    reason="Stale-incidents uses PostgreSQL INTERVAL syntax not supported on SQLite",
)
@pytest.mark.asyncio
async def test_stale_incidents_detects_stale(client: AsyncClient):
    """GET /search/stale-incidents returns incidents with old updated_at."""
    from datetime import timedelta
    from sqlalchemy import update

    # Seed an incident with a very old updated_at
    async with async_session() as session:
        inc = Incident(
            title="Stale incident",
            severity="medium",
            status="open",
        )
        session.add(inc)
        await session.flush()
        await session.refresh(inc)

        # Directly set updated_at to 48 hours ago
        old_time = datetime.now(timezone.utc) - timedelta(hours=48)
        stmt = update(Incident).where(Incident.id == inc.id).values(
            updated_at=old_time
        )
        await session.execute(stmt)
        await session.commit()

    resp = await client.get("/api/routes/search/stale-incidents?stale_hours=24")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    ids = [item["id"] for item in body["items"]]
    assert inc.id in ids, "Stale incident should appear in stale-incidents results"


@pytest.mark.skipif(
    "sqlite" in os.environ.get("TEST_DATABASE_URL", "sqlite"),
    reason="Stale-incidents uses PostgreSQL INTERVAL syntax not supported on SQLite",
)
@pytest.mark.asyncio
async def test_stale_incidents_excludes_recent(client: AsyncClient):
    """GET /search/stale-incidents does NOT return recently updated incidents."""
    # Seed a recent incident
    seed = await _seed_incident(title="Recent incident")

    resp = await client.get("/api/routes/search/stale-incidents?stale_hours=24")
    assert resp.status_code == 200
    body = resp.json()

    # Our incident was just created, so it should NOT be considered stale
    if body["total"] > 0:
        recent_ids = [item["id"] for item in body["items"]]
        assert seed["incident_id"] not in recent_ids, (
            "Recently created incident should NOT appear in stale results"
        )


@pytest.mark.skipif(
    "sqlite" in os.environ.get("TEST_DATABASE_URL", "sqlite"),
    reason="Stale-incidents uses PostgreSQL INTERVAL syntax not supported on SQLite",
)
@pytest.mark.asyncio
async def test_stale_incidents_response_shape(client: AsyncClient):
    """GET /search/stale-incidents has expected response fields."""
    # Create a stale incident
    async with async_session() as session:
        from datetime import timedelta
        from sqlalchemy import update

        inc = Incident(
            title="Shape test incident",
            severity="low",
            status="open",
        )
        session.add(inc)
        await session.flush()
        await session.refresh(inc)

        old_time = datetime.now(timezone.utc) - timedelta(hours=48)
        stmt = update(Incident).where(Incident.id == inc.id).values(
            updated_at=old_time
        )
        await session.execute(stmt)
        await session.commit()

    resp = await client.get("/api/routes/search/stale-incidents?stale_hours=24")
    assert resp.status_code == 200
    body = resp.json()

    assert "items" in body
    assert "total" in body
    assert "limit" in body
    assert "offset" in body
    assert "stale_hours" in body
    assert body["stale_hours"] == 24

    if body["total"] > 0:
        item = body["items"][0]
        assert "id" in item
        assert "title" in item
        assert "status" in item
        assert "severity" in item
        assert "updated_at" in item
        assert "created_at" in item
