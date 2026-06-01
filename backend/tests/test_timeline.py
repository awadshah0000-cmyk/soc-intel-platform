"""Tests for the Investigation Timeline system.

Coverage:
* CRUD: recording and listing timeline events
* Ordering: newest-first by default
* Filtering: by event type(s)
* Pagination: limit/offset
* Validation: non-existent incident
* Hooks: auto-creation via ingest, comment, attachment, decision
* Authorization: timeline endpoint requires auth
"""

from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.main import app
from db.session import async_session
from models.incident import Incident
from models.timeline_event import TimelineEvent
from models.user import User
from services.auth import hash_password


# ═══════════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════════


async def _create_incident(db) -> str:
    """Create a minimal incident and return its ID."""
    incident = Incident(
        title="Timeline Test Incident",
        severity="medium",
        status="open",
    )
    db.add(incident)
    await db.flush()
    await db.refresh(incident)
    return incident.id


async def _create_user(db) -> User:
    """Create a test user and return it."""
    user = User(
        email=f"timeline_test_{uuid.uuid4().hex[:8]}@test.com",
        hashed_password=hash_password("testpass123"),
        display_name="Timeline Tester",
        role="analyst",
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return user


# ═══════════════════════════════════════════════════════════════════════
# Tests: API CRUD
# ═══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_record_timeline_event(client: AsyncClient):
    """POST /incidents/{id}/timeline creates a new timeline event."""
    async with async_session() as db:
        incident_id = await _create_incident(db)
        user = await _create_user(db)
        await db.commit()

    resp = await client.post(
        f"/api/routes/incidents/{incident_id}/timeline",
        json={
            "event_type": "incident.created",
            "title": "Test Event",
            "description": "A test timeline entry",
            "metadata": {"key": "value"},
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["event_type"] == "incident.created"
    assert data["title"] == "Test Event"
    assert data["description"] == "A test timeline entry"
    assert data["incident_id"] == incident_id
    assert data["id"] is not None


@pytest.mark.asyncio
async def test_list_timeline_events(client: AsyncClient):
    """GET /incidents/{id}/timeline returns events newest-first."""
    async with async_session() as db:
        incident_id = await _create_incident(db)
        await db.commit()

    # Create two events
    resp1 = await client.post(
        f"/api/routes/incidents/{incident_id}/timeline",
        json={"event_type": "incident.created", "title": "First event"},
    )
    assert resp1.status_code == 201

    resp2 = await client.post(
        f"/api/routes/incidents/{incident_id}/timeline",
        json={"event_type": "incident.assigned", "title": "Second event"},
    )
    assert resp2.status_code == 201

    # List
    list_resp = await client.get(
        f"/api/routes/incidents/{incident_id}/timeline",
    )
    assert list_resp.status_code == 200
    data = list_resp.json()
    assert data["total"] >= 2
    assert len(data["items"]) >= 2
    # Newest first
    assert data["items"][0]["title"] == "Second event"
    assert data["items"][1]["title"] == "First event"


@pytest.mark.asyncio
async def test_list_timeline_filter_by_event_type(client: AsyncClient):
    """Filtering by event_type returns only matching events."""
    async with async_session() as db:
        incident_id = await _create_incident(db)
        await db.commit()

    await client.post(
        f"/api/routes/incidents/{incident_id}/timeline",
        json={"event_type": "incident.created", "title": "Created event"},
    )
    await client.post(
        f"/api/routes/incidents/{incident_id}/timeline",
        json={"event_type": "incident.assigned", "title": "Assigned event"},
    )
    await client.post(
        f"/api/routes/incidents/{incident_id}/timeline",
        json={"event_type": "comment.created", "title": "Comment event"},
    )

    # Filter by assigned only
    resp = await client.get(
        f"/api/routes/incidents/{incident_id}/timeline",
        params={"event_types": "incident.assigned"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert data["items"][0]["event_type"] == "incident.assigned"

    # Filter by multiple types
    resp2 = await client.get(
        f"/api/routes/incidents/{incident_id}/timeline",
        params={"event_types": "incident.created,comment.created"},
    )
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2["total"] == 2


@pytest.mark.asyncio
async def test_list_timeline_pagination(client: AsyncClient):
    """Pagination works with limit and offset."""
    async with async_session() as db:
        incident_id = await _create_incident(db)
        await db.commit()

    # Create 3 events
    for i in range(3):
        await client.post(
            f"/api/routes/incidents/{incident_id}/timeline",
            json={"event_type": "incident.created", "title": f"Event {i}"},
        )

    # Page 1: limit=2
    page1 = await client.get(
        f"/api/routes/incidents/{incident_id}/timeline",
        params={"limit": 2, "offset": 0},
    )
    assert page1.status_code == 200
    d1 = page1.json()
    assert len(d1["items"]) == 2
    assert d1["total"] >= 3

    # Page 2: offset=2
    page2 = await client.get(
        f"/api/routes/incidents/{incident_id}/timeline",
        params={"limit": 2, "offset": 2},
    )
    assert page2.status_code == 200
    d2 = page2.json()
    assert len(d2["items"]) >= 1


@pytest.mark.asyncio
async def test_list_timeline_incident_not_found(client: AsyncClient):
    """Returns 404 for non-existent incident."""
    resp = await client.get(
        f"/api/routes/incidents/{uuid.uuid4()}/timeline",
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_record_timeline_incident_not_found(client: AsyncClient):
    """Returns 404 when recording event on non-existent incident."""
    resp = await client.post(
        f"/api/routes/incidents/{uuid.uuid4()}/timeline",
        json={"event_type": "incident.created", "title": "Test"},
    )
    assert resp.status_code == 404


# ═══════════════════════════════════════════════════════════════════════
# Tests: Auto-creation hooks
# ═══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_comment_creates_timeline_event(client: AsyncClient):
    """Creating a comment auto-creates a comment.created timeline event."""
    async with async_session() as db:
        incident_id = await _create_incident(db)
        await db.commit()

    # Create a comment
    comment_resp = await client.post(
        f"/api/routes/incidents/{incident_id}/comments",
        json={"content": "This is a timeline test comment"},
    )
    assert comment_resp.status_code == 201

    # Verify timeline has comment.created
    list_resp = await client.get(
        f"/api/routes/incidents/{incident_id}/timeline",
    )
    assert list_resp.status_code == 200
    data = list_resp.json()
    event_types = [e["event_type"] for e in data["items"]]
    assert "comment.created" in event_types


@pytest.mark.asyncio
async def test_attachment_creates_timeline_event(client: AsyncClient):
    """Uploading an attachment auto-creates an attachment.uploaded timeline event."""
    async with async_session() as db:
        incident_id = await _create_incident(db)
        await db.commit()

    # Upload a small text file
    upload_resp = await client.post(
        f"/api/routes/incidents/{incident_id}/attachments",
        files={"file": ("test.txt", b"Hello timeline!", "text/plain")},
    )
    assert upload_resp.status_code == 201

    # Verify timeline has attachment.uploaded
    list_resp = await client.get(
        f"/api/routes/incidents/{incident_id}/timeline",
    )
    assert list_resp.status_code == 200
    data = list_resp.json()
    event_types = [e["event_type"] for e in data["items"]]
    assert "attachment.uploaded" in event_types


@pytest.mark.asyncio
async def test_decision_escalate_creates_timeline_event(client: AsyncClient):
    """Escalating an incident creates an incident.escalated timeline event."""
    async with async_session() as db:
        incident_id = await _create_incident(db)
        await db.commit()

    # Record an escalate decision
    decision_resp = await client.post(
        f"/api/routes/investigation/{incident_id}/action",
        json={
            "action": "escalate",
            "analyst_id": "00000000-0000-0000-0000-000000000000",
            "reason": "Needs senior review",
        },
    )
    assert decision_resp.status_code == 201

    # Verify timeline has incident.escalated
    list_resp = await client.get(
        f"/api/routes/incidents/{incident_id}/timeline",
    )
    assert list_resp.status_code == 200
    data = list_resp.json()
    event_types = [e["event_type"] for e in data["items"]]
    assert "incident.escalated" in event_types


@pytest.mark.asyncio
async def test_decision_dismiss_creates_timeline_event(client: AsyncClient):
    """Dismissing (closing) an incident creates an incident.closed timeline event."""
    async with async_session() as db:
        incident_id = await _create_incident(db)
        await db.commit()

    # Record a dismiss decision
    decision_resp = await client.post(
        f"/api/routes/investigation/{incident_id}/action",
        json={
            "action": "dismiss",
            "analyst_id": "00000000-0000-0000-0000-000000000000",
            "reason": "False positive",
        },
    )
    assert decision_resp.status_code == 201

    list_resp = await client.get(
        f"/api/routes/incidents/{incident_id}/timeline",
    )
    assert list_resp.status_code == 200
    data = list_resp.json()
    event_types = [e["event_type"] for e in data["items"]]
    assert "incident.closed" in event_types


@pytest.mark.asyncio
async def test_decision_investigate_creates_timeline_event(client: AsyncClient):
    """Marking an incident as under investigation creates a status_changed event."""
    async with async_session() as db:
        incident_id = await _create_incident(db)
        await db.commit()

    # Record an investigate decision
    decision_resp = await client.post(
        f"/api/routes/investigation/{incident_id}/action",
        json={
            "action": "investigate",
            "analyst_id": "00000000-0000-0000-0000-000000000000",
            "reason": "Investigating further",
        },
    )
    assert decision_resp.status_code == 201

    list_resp = await client.get(
        f"/api/routes/incidents/{incident_id}/timeline",
    )
    assert list_resp.status_code == 200
    data = list_resp.json()
    event_types = [e["event_type"] for e in data["items"]]
    assert "incident.status_changed" in event_types


# ═══════════════════════════════════════════════════════════════════════
# Tests: Authorization
# ═══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_list_timeline_requires_auth():
    """Timeline endpoint returns 401 without auth."""
    from services.auth import get_current_user
    from tests.conftest import _mock_get_current_user

    # Temporarily remove auth override, then restore
    original = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides.pop(get_current_user, None)
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.get(
                f"/api/routes/incidents/{uuid.uuid4()}/timeline",
            )
            assert resp.status_code == 401
    finally:
        if original:
            app.dependency_overrides[get_current_user] = original
        else:
            app.dependency_overrides[get_current_user] = _mock_get_current_user
