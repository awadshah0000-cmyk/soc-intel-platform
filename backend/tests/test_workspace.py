"""Tests for the analyst workspace endpoints.

Uses the conftest mock auth (admin user) — no tokens needed.
"""

from __future__ import annotations

import pytest

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import async_session
from models.incident import Incident
from models.user import User
from services.auth import hash_password

pytestmark = pytest.mark.asyncio


# ── Helpers ──────────────────────────────────────────────────────────


async def _create_incident(db: AsyncSession) -> Incident:
    incident = Incident(
        title="Workspace test incident",
        severity="medium",
        status="open",
    )
    db.add(incident)
    await db.flush()
    await db.refresh(incident)
    return incident


async def _create_user(db: AsyncSession, name: str, role: str = "analyst") -> User:
    user = User(
        email=f"{name.lower()}@test.com",
        display_name=name,
        hashed_password=hash_password("testpass123"),
        role=role,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return user


# ── Status update tests ──────────────────────────────────────────────


async def test_update_status_valid(client: AsyncClient):
    """PATCH /incidents/{id}/status updates the incident status."""
    async with async_session() as db:
        incident = await _create_incident(db)
        await db.commit()

    resp = await client.patch(
        f"/api/routes/incidents/{incident.id}/status",
        json={"status": "under_investigation"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["old_status"] == "open"
    assert data["new_status"] == "under_investigation"
    assert "incident status updated" in data["message"].lower()

    # Verify DB was updated
    async with async_session() as db:
        stmt = select(Incident).where(Incident.id == incident.id)
        result = await db.execute(stmt)
        updated = result.scalar_one()
        assert updated.status == "under_investigation"


async def test_update_status_invalid(client: AsyncClient):
    """PATCH with invalid status returns 422."""
    async with async_session() as db:
        incident = await _create_incident(db)
        await db.commit()

    resp = await client.patch(
        f"/api/routes/incidents/{incident.id}/status",
        json={"status": "nonexistent_status"},
    )
    assert resp.status_code == 422


async def test_update_status_not_found(client: AsyncClient):
    """PATCH on non-existent incident returns 404."""
    resp = await client.patch(
        "/api/routes/incidents/nonexistent-id/status",
        json={"status": "closed"},
    )
    assert resp.status_code == 404


async def test_update_status_escalated(client: AsyncClient):
    """Escalating an incident should succeed."""
    async with async_session() as db:
        incident = await _create_incident(db)
        await db.commit()

    resp = await client.patch(
        f"/api/routes/incidents/{incident.id}/status",
        json={"status": "escalated"},
    )
    assert resp.status_code == 200
    assert resp.json()["new_status"] == "escalated"


async def test_update_status_close_and_reopen(client: AsyncClient):
    """Closing an incident and re-opening works."""
    async with async_session() as db:
        incident = await _create_incident(db)
        await db.commit()

    # Close
    resp = await client.patch(
        f"/api/routes/incidents/{incident.id}/status",
        json={"status": "closed"},
    )
    assert resp.status_code == 200
    assert resp.json()["new_status"] == "closed"

    # Re-open
    resp = await client.patch(
        f"/api/routes/incidents/{incident.id}/status",
        json={"status": "open"},
    )
    assert resp.status_code == 200
    assert resp.json()["new_status"] == "open"


# ── Users list tests ─────────────────────────────────────────────────


async def test_list_users(client: AsyncClient):
    """GET /auth/users returns all active users."""
    async with async_session() as db:
        await _create_user(db, "AnalystOne")
        await _create_user(db, "AnalystTwo")
        await db.commit()

    resp = await client.get("/api/routes/auth/users")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) >= 2
    emails = [u["email"] for u in data]
    assert "analystone@test.com" in emails
    assert "analysttwo@test.com" in emails


async def test_list_users_returns_expected_fields(client: AsyncClient):
    """GET /auth/users returns id, email, display_name, role."""
    async with async_session() as db:
        await _create_user(db, "Frank")
        await db.commit()

    resp = await client.get("/api/routes/auth/users")
    assert resp.status_code == 200
    for u in resp.json():
        assert "id" in u
        assert "email" in u
        assert "display_name" in u
        assert "role" in u


# ── Investigation response tests ────────────────────────────────────


async def test_investigation_includes_assignee_details(client: AsyncClient):
    """GET /investigation/{id} returns assignee details when assigned."""
    async with async_session() as db:
        incident = await _create_incident(db)
        assignee = await _create_user(db, "Grace")
        incident.assigned_to = assignee.id
        await db.commit()

    resp = await client.get(
        f"/api/routes/investigation/{incident.id}",
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["assigned_to"] is not None
    assert data["assigned_to"]["id"] == assignee.id
    assert data["assigned_to"]["email"] == assignee.email
    assert data["assigned_to"]["display_name"] == assignee.display_name
    assert data["assigned_to"]["role"] == assignee.role


async def test_investigation_assignee_null_when_unassigned(client: AsyncClient):
    """GET /investigation/{id} returns null assignee when unassigned."""
    async with async_session() as db:
        incident = await _create_incident(db)
        await db.commit()

    resp = await client.get(
        f"/api/routes/investigation/{incident.id}",
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["assigned_to"] is None
    assert data["assigned_at"] is None


# ── Claim & assign tests ────────────────────────────────────────────


async def test_claim_incident(client: AsyncClient):
    """POST /incidents/{id}/claim assigns the current (mock) user."""
    async with async_session() as db:
        incident = await _create_incident(db)
        await db.commit()

    resp = await client.post(
        f"/api/routes/incidents/{incident.id}/claim",
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["assigned_to"] is not None  # Mock admin user


async def test_assign_incident(client: AsyncClient):
    """POST /incidents/{id}/assign assigns to a specific user."""
    async with async_session() as db:
        incident = await _create_incident(db)
        assignee = await _create_user(db, "Karl")
        await db.commit()

    resp = await client.post(
        f"/api/routes/incidents/{incident.id}/assign",
        json={"assignee_id": assignee.id},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "Incident assigned to" in data["message"]
    assert data["assigned_to"] == assignee.id
