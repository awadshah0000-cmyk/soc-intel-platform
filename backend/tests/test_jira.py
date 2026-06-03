"""Tests for the Jira integration API routes.

Covers:
* ``POST /api/jira/link`` — link incident to existing Jira issue (no API call path)
* ``POST /api/jira/link`` — error paths (nonexistent incident, already linked)
* ``GET /api/jira/status/{incident_id}`` — read Jira link status

The "create new Jira issue" path (no ``jira_issue_key``) is tested only for the
error case because it requires real Jira API credentials (``settings.jira_url``,
``settings.jira_email``, ``settings.jira_api_token``), which are empty in CI/test.

The "link existing issue" path (with ``jira_issue_key``) is the primary success
path and bypasses all external API calls.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from db.session import async_session
from models.incident import Incident


# ── Helper ─────────────────────────────────────────────────────────────


async def _create_incident(db) -> str:
    """Create a minimal incident and return its ID."""
    incident = Incident(
        title="Jira test incident",
        severity="medium",
        status="open",
    )
    db.add(incident)
    await db.flush()
    await db.refresh(incident)
    return incident.id


# ═══════════════════════════════════════════════════════════════════════
# POST /api/jira/link — link existing issue (success path)
# ═══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
class TestJiraLinkExisting:
    """Tests for linking an incident to an existing Jira issue (no API call)."""

    async def test_link_existing_issue(self, client: AsyncClient):
        """POST /api/jira/link with jira_issue_key links existing issue."""
        async with async_session() as db:
            incident_id = await _create_incident(db)
            await db.commit()

        resp = await client.post(
            "/api/jira/link",
            json={
                "incident_id": incident_id,
                "jira_issue_key": "SEC-123",
                "jira_issue_url": "https://jira.example.com/browse/SEC-123",
            },
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["incident_id"] == incident_id
        assert body["jira_issue_key"] == "SEC-123"
        assert body["jira_issue_url"] == "https://jira.example.com/browse/SEC-123"

        # Verify DB was updated
        async with async_session() as db:
            from sqlalchemy import select
            stmt = select(Incident).where(Incident.id == incident_id)
            result = await db.execute(stmt)
            incident = result.scalar_one()
            assert incident.jira_issue_key == "SEC-123"
            assert incident.jira_issue_url == "https://jira.example.com/browse/SEC-123"

    async def test_link_existing_issue_with_different_key(self, client: AsyncClient):
        """POST /api/jira/link with a different key format still works."""
        async with async_session() as db:
            incident_id = await _create_incident(db)
            await db.commit()

        resp = await client.post(
            "/api/jira/link",
            json={
                "incident_id": incident_id,
                "jira_issue_key": "PROJ-42",
                "jira_issue_url": "https://jira.example.com/browse/PROJ-42",
            },
        )
        assert resp.status_code == 201
        assert resp.json()["jira_issue_key"] == "PROJ-42"

    async def test_link_audit_trail_created(self, client: AsyncClient):
        """Linking an incident to Jira creates an audit log entry."""
        async with async_session() as db:
            incident_id = await _create_incident(db)
            await db.commit()

        await client.post(
            "/api/jira/link",
            json={
                "incident_id": incident_id,
                "jira_issue_key": "SEC-456",
                "jira_issue_url": "https://jira.example.com/browse/SEC-456",
            },
        )

        # Verify audit entry
        audit_resp = await client.get(f"/api/routes/audit?action=jira.issue.linked")
        assert audit_resp.status_code == 200
        body = audit_resp.json()
        assert body["total"] >= 1
        # Verify it references our incident
        matching = [
            e for e in body["items"]
            if e.get("target_id") == incident_id
            and e.get("action") == "jira.issue.linked"
        ]
        assert len(matching) >= 1
        assert matching[0]["new_value"]["jira_issue_key"] == "SEC-456"


# ═══════════════════════════════════════════════════════════════════════
# POST /api/jira/link — error paths
# ═══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
class TestJiraLinkErrors:
    """Tests for error handling in the Jira link endpoint."""

    async def test_link_nonexistent_incident(self, client: AsyncClient):
        """POST /api/jira/link with non-existent incident returns 400."""
        resp = await client.post(
            "/api/jira/link",
            json={
                "incident_id": "nonexistent-id",
                "jira_issue_key": "SEC-999",
                "jira_issue_url": "https://jira.example.com/browse/SEC-999",
            },
        )
        assert resp.status_code == 400
        assert "not found" in resp.json()["detail"].lower()

    async def test_link_already_linked_incident(self, client: AsyncClient):
        """POST /api/jira/link on already-linked incident returns 400."""
        async with async_session() as db:
            incident_id = await _create_incident(db)
            await db.commit()

        # First link — should succeed
        resp1 = await client.post(
            "/api/jira/link",
            json={
                "incident_id": incident_id,
                "jira_issue_key": "SEC-001",
                "jira_issue_url": "https://jira.example.com/browse/SEC-001",
            },
        )
        assert resp1.status_code == 201

        # Second link — should fail
        resp2 = await client.post(
            "/api/jira/link",
            json={
                "incident_id": incident_id,
                "jira_issue_key": "SEC-002",
                "jira_issue_url": "https://jira.example.com/browse/SEC-002",
            },
        )
        assert resp2.status_code == 400
        assert "already linked" in resp2.json()["detail"].lower()

    async def test_link_missing_url_returns_422(self, client: AsyncClient):
        """POST /api/jira/link with key but no URL returns 422."""
        async with async_session() as db:
            incident_id = await _create_incident(db)
            await db.commit()

        resp = await client.post(
            "/api/jira/link",
            json={
                "incident_id": incident_id,
                "jira_issue_key": "SEC-789",
                # jira_issue_url is missing — Pydantic validator fails
            },
        )
        assert resp.status_code == 422

    async def test_link_create_path_no_credentials(self, client: AsyncClient):
        """POST /api/jira/link without jira_issue_key (create path) returns 400 when no credentials.

        The "create" path calls ``_check_jira_configured()`` which raises
        ValueError because JIRA_URL/EMAIL/API_TOKEN are empty in test.
        """
        async with async_session() as db:
            incident_id = await _create_incident(db)
            await db.commit()

        resp = await client.post(
            "/api/jira/link",
            json={
                "incident_id": incident_id,
                # No jira_issue_key — triggers create_jira_issue path
            },
        )
        assert resp.status_code == 400
        detail = resp.json()["detail"].lower()
        assert "jira" in detail and "configured" in detail


# ═══════════════════════════════════════════════════════════════════════
# GET /api/jira/status/{incident_id}
# ═══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
class TestJiraStatus:
    """Tests for reading Jira link status from an incident."""

    async def test_get_status_linked(self, client: AsyncClient):
        """GET /api/jira/status/{id} returns Jira details for linked incident."""
        async with async_session() as db:
            incident_id = await _create_incident(db)
            await db.commit()

        # Link first
        await client.post(
            "/api/jira/link",
            json={
                "incident_id": incident_id,
                "jira_issue_key": "SEC-777",
                "jira_issue_url": "https://jira.example.com/browse/SEC-777",
            },
        )

        # Read status
        resp = await client.get(f"/api/jira/status/{incident_id}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["incident_id"] == incident_id
        assert body["jira_issue_key"] == "SEC-777"
        assert body["jira_issue_url"] == "https://jira.example.com/browse/SEC-777"

    async def test_get_status_unlinked(self, client: AsyncClient):
        """GET /api/jira/status/{id} returns null fields for unlinked incident."""
        async with async_session() as db:
            incident_id = await _create_incident(db)
            await db.commit()

        resp = await client.get(f"/api/jira/status/{incident_id}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["incident_id"] == incident_id
        assert body["jira_issue_key"] is None
        assert body["jira_issue_url"] is None

    async def test_get_status_not_found(self, client: AsyncClient):
        """GET /api/jira/status/{id} for non-existent incident returns 404."""
        resp = await client.get("/api/jira/status/nonexistent-id")
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()
