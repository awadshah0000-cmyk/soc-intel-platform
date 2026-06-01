"""Integration tests for the unified Case Activity Feed.

Tests cursor pagination, source type filtering, chronological ordering,
and real-time broadcast compatibility.
"""

import pytest
from httpx import AsyncClient

from db.session import async_session
from models.incident import Incident
from models.user import User
from models.comment import Comment
from models.attachment import Attachment
from models.timeline_event import TimelineEvent
from services.auth import hash_password


# ── Helpers ───────────────────────────────────────────────────────────


async def _create_incident(db) -> Incident:
    """Create an incident directly in the database."""
    incident = Incident(
        title="Activity test incident",
        severity="medium",
        status="open",
    )
    db.add(incident)
    await db.flush()
    await db.refresh(incident)
    return incident


async def _create_user(db, name: str) -> User:
    """Create a test user."""
    user = User(
        email=f"{name.lower()}@test.com",
        hashed_password=hash_password("testpass123"),
        display_name=name,
        role="analyst",
        is_active=True,
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return user


async def _create_timeline_event(
    db, incident_id: str, actor_id: str | None, event_type: str, title: str
) -> TimelineEvent:
    """Create a timeline event."""
    event = TimelineEvent(
        incident_id=incident_id,
        actor_id=actor_id,
        event_type=event_type,
        title=title,
        description=f"Test {event_type}",
    )
    db.add(event)
    await db.flush()
    await db.refresh(event)
    return event


async def _create_comment(db, incident_id: str, author_id: str, content: str) -> Comment:
    """Create a comment."""
    comment = Comment(
        incident_id=incident_id,
        author_id=author_id,
        content=content,
    )
    db.add(comment)
    await db.flush()
    await db.refresh(comment)
    return comment


async def _create_attachment(db, incident_id: str, uploader_id: str) -> Attachment:
    """Create an attachment record."""
    attachment = Attachment(
        incident_id=incident_id,
        uploaded_by=uploader_id,
        filename="test_report.pdf",
        content_type="application/pdf",
        file_size=1024,
        storage_path=f"/tmp/test_{uploader_id}.pdf",
        sha256_hash="a" * 64,
    )
    db.add(attachment)
    await db.flush()
    await db.refresh(attachment)
    return attachment


# ── Tests ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_activity_returns_all_source_types(client: AsyncClient):
    """GET /incidents/{id}/activity returns items from all source types."""
    async with async_session() as db:
        incident = await _create_incident(db)
        user = await _create_user(db, "Alice")

        # Create one item from each source type
        await _create_timeline_event(db, incident.id, user.id, "incident.created", "Incident created")
        await _create_comment(db, incident.id, user.id, "Test comment")
        await _create_attachment(db, incident.id, user.id)
        await db.commit()

    resp = await client.get(f"/api/routes/incidents/{incident.id}/activity?limit=10")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["items"]) >= 3
    assert body["total"] >= 3

    # Verify all three source types are present
    source_types = {item["source_type"] for item in body["items"]}
    assert "timeline_event" in source_types
    assert "comment" in source_types
    assert "attachment" in source_types


@pytest.mark.asyncio
async def test_activity_chronological_order(client: AsyncClient):
    """Activity items are returned in reverse chronological order."""
    async with async_session() as db:
        incident = await _create_incident(db)
        user = await _create_user(db, "Bob")
        await db.commit()

    # Make a few API calls that create items at different times
    resp1 = await client.post(
        f"/api/routes/incidents/{incident.id}/comments",
        json={"content": "First comment"},
    )
    assert resp1.status_code == 201

    resp2 = await client.post(
        f"/api/routes/incidents/{incident.id}/comments",
        json={"content": "Second comment"},
    )
    assert resp2.status_code == 201

    # Fetch activity feed
    resp = await client.get(f"/api/routes/incidents/{incident.id}/activity?limit=10")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["items"]) >= 2

    # Items should be newest first
    created_ats = [item["created_at"] for item in body["items"]]
    assert created_ats == sorted(created_ats, reverse=True), (
        "Items should be in reverse chronological order"
    )


@pytest.mark.asyncio
async def test_activity_filter_by_source_type(client: AsyncClient):
    """Filtering by source_type returns only matching items."""
    async with async_session() as db:
        incident = await _create_incident(db)
        user = await _create_user(db, "Charlie")
        await _create_timeline_event(db, incident.id, user.id, "incident.created", "Created")
        await _create_comment(db, incident.id, user.id, "A comment")
        await db.commit()

    # Filter to only comments
    resp = await client.get(
        f"/api/routes/incidents/{incident.id}/activity?source_types=comment"
    )
    assert resp.status_code == 200
    body = resp.json()
    for item in body["items"]:
        assert item["source_type"] == "comment"

    # Filter to only timeline events
    resp = await client.get(
        f"/api/routes/incidents/{incident.id}/activity?source_types=timeline_event"
    )
    assert resp.status_code == 200
    body = resp.json()
    for item in body["items"]:
        assert item["source_type"] == "timeline_event"


@pytest.mark.asyncio
async def test_activity_filter_multiple_source_types(client: AsyncClient):
    """Multiple source_types filter returns all matching types."""
    async with async_session() as db:
        incident = await _create_incident(db)
        user = await _create_user(db, "Diana")
        await _create_timeline_event(db, incident.id, user.id, "incident.assigned", "Assigned")
        await _create_comment(db, incident.id, user.id, "Review comment")
        await _create_attachment(db, incident.id, user.id)
        await db.commit()

    resp = await client.get(
        f"/api/routes/incidents/{incident.id}/activity?source_types=comment,attachment"
    )
    assert resp.status_code == 200
    body = resp.json()
    for item in body["items"]:
        assert item["source_type"] in ("comment", "attachment")


@pytest.mark.asyncio
async def test_activity_cursor_pagination(client: AsyncClient):
    """Cursor-based pagination returns different pages."""
    async with async_session() as db:
        incident = await _create_incident(db)
        user = await _create_user(db, "Eve")
        await db.commit()

    # Create several items
    for i in range(5):
        await client.post(
            f"/api/routes/incidents/{incident.id}/comments",
            json={"content": f"Comment {i}"},
        )

    # Fetch first page with small limit
    resp1 = await client.get(
        f"/api/routes/incidents/{incident.id}/activity?limit=2"
    )
    assert resp1.status_code == 200
    page1 = resp1.json()
    assert len(page1["items"]) == 2
    assert page1["cursor"] is not None, "Should have a next cursor"

    # Fetch second page
    resp2 = await client.get(
        f"/api/routes/incidents/{incident.id}/activity?limit=2&cursor={page1['cursor']}"
    )
    assert resp2.status_code == 200
    page2 = resp2.json()
    assert len(page2["items"]) == 2

    # Items should not overlap
    page1_ids = {item["id"] for item in page1["items"]}
    page2_ids = {item["id"] for item in page2["items"]}
    assert page1_ids.isdisjoint(page2_ids), "Pages should not overlap"


@pytest.mark.asyncio
async def test_activity_cursor_exhaustion(client: AsyncClient):
    """Cursor becomes None when all results are consumed."""
    async with async_session() as db:
        incident = await _create_incident(db)
        user = await _create_user(db, "Frank")
        await _create_timeline_event(db, incident.id, user.id, "incident.created", "Single event")
        await db.commit()

    resp = await client.get(
        f"/api/routes/incidents/{incident.id}/activity?limit=10"
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["cursor"] is None, "Cursor should be None when no more results"


@pytest.mark.asyncio
async def test_activity_invalid_source_type(client: AsyncClient):
    """Invalid source_type returns 422."""
    async with async_session() as db:
        incident = await _create_incident(db)
        user = await _create_user(db, "Grace")
        await _create_timeline_event(db, incident.id, user.id, "incident.created", "Test")
        await db.commit()

    resp = await client.get(
        f"/api/routes/incidents/{incident.id}/activity?source_types=invalid_type"
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_activity_empty(client: AsyncClient):
    """Incident with no activity returns empty list."""
    async with async_session() as db:
        incident = await _create_incident(db)
        await db.commit()

    resp = await client.get(f"/api/routes/incidents/{incident.id}/activity?limit=10")
    assert resp.status_code == 200
    body = resp.json()
    assert body["items"] == []
    assert body["total"] == 0
    assert body["cursor"] is None


@pytest.mark.asyncio
async def test_activity_limit_respected(client: AsyncClient):
    """The limit parameter caps the number of items returned."""
    async with async_session() as db:
        incident = await _create_incident(db)
        user = await _create_user(db, "Heidi")
        await db.commit()

    for i in range(10):
        await client.post(
            f"/api/routes/incidents/{incident.id}/comments",
            json={"content": f"Bulk comment {i}"},
        )

    resp = await client.get(
        f"/api/routes/incidents/{incident.id}/activity?limit=5"
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["items"]) == 5
    assert body["limit"] == 5
    assert body["total"] >= 10
    assert body["cursor"] is not None


@pytest.mark.asyncio
async def test_activity_broadcast_created(client: AsyncClient, monkeypatch):
    """Creating a comment triggers activity.created WS broadcast."""
    from services.websocket.manager import manager

    broadcast_calls: list[dict] = []

    async def _mock_broadcast(msg: dict, **kwargs):
        broadcast_calls.append(msg)

    monkeypatch.setattr(manager, "broadcast", _mock_broadcast)

    async with async_session() as db:
        incident = await _create_incident(db)
        user = await _create_user(db, "Ivy")
        await db.commit()

    # Create a comment via the API — this triggers broadcast
    resp = await client.post(
        f"/api/routes/incidents/{incident.id}/comments",
        json={"content": "@Ivy test mention for broadcast"},
    )
    assert resp.status_code == 201

    # Find the activity.created call
    activity_calls = [
        c for c in broadcast_calls
        if c.get("event") == "activity.created"
    ]
    assert len(activity_calls) >= 1, (
        f"Expected at least 1 activity.created broadcast, got {len(activity_calls)}. "
        f"All calls: {broadcast_calls}"
    )

    call = activity_calls[-1]
    assert call["incident_id"] == incident.id
    assert call["activity"]["source_type"] == "comment"
    assert call["activity"]["event_type"] == "comment.created"
