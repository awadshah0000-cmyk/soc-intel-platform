"""Integration tests for the Comments API — CRUD, permissions, and validation."""

import pytest
from httpx import AsyncClient

from db.session import async_session
from models.incident import Incident


# ── Helper: create an incident directly via DB ────────────────────────


async def _create_incident(client: AsyncClient) -> str:
    """Create an incident directly in the database and return its ID."""
    async with async_session() as session:
        incident = Incident(
            title="Comment test incident",
            severity="low",
            status="open",
        )
        session.add(incident)
        await session.commit()
        await session.refresh(incident)
        return incident.id


# ── CRUD Tests ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_create_comment(client: AsyncClient):
    """POST /incidents/{id}/comments creates a comment."""
    incident_id = await _create_incident(client)

    resp = await client.post(
        f"/api/routes/incidents/{incident_id}/comments",
        json={"content": "This is a test comment"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["content"] == "This is a test comment"
    assert body["incident_id"] == incident_id
    assert body["author_id"] is not None
    assert body["parent_comment_id"] is None
    assert body["is_deleted"] is False
    assert "created_at" in body
    assert "id" in body


@pytest.mark.asyncio
async def test_create_reply(client: AsyncClient):
    """POST /incidents/{id}/comments with parent_comment_id creates a reply."""
    incident_id = await _create_incident(client)

    # Create parent comment
    parent_resp = await client.post(
        f"/api/routes/incidents/{incident_id}/comments",
        json={"content": "Parent comment"},
    )
    assert parent_resp.status_code == 201
    parent_id = parent_resp.json()["id"]

    # Create reply
    reply_resp = await client.post(
        f"/api/routes/incidents/{incident_id}/comments",
        json={"content": "Reply to parent", "parent_comment_id": parent_id},
    )
    assert reply_resp.status_code == 201
    assert reply_resp.json()["parent_comment_id"] == parent_id


@pytest.mark.asyncio
async def test_create_comment_invalid_incident(client: AsyncClient):
    """POST with non-existent incident returns 404."""
    resp = await client.post(
        "/api/routes/incidents/non-existent-id/comments",
        json={"content": "This should fail"},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_create_comment_empty_content(client: AsyncClient):
    """POST with empty content returns 422."""
    incident_id = await _create_incident(client)

    resp = await client.post(
        f"/api/routes/incidents/{incident_id}/comments",
        json={"content": ""},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_reply_to_nonexistent_parent(client: AsyncClient):
    """POST with invalid parent_comment_id returns 404."""
    incident_id = await _create_incident(client)

    resp = await client.post(
        f"/api/routes/incidents/{incident_id}/comments",
        json={"content": "Reply", "parent_comment_id": "non-existent-parent"},
    )
    assert resp.status_code == 404


# ── List Tests ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_list_comments(client: AsyncClient):
    """GET /incidents/{id}/comments returns paginated comments."""
    incident_id = await _create_incident(client)

    # Create multiple comments
    for i in range(3):
        await client.post(
            f"/api/routes/incidents/{incident_id}/comments",
            json={"content": f"Comment {i}"},
        )

    resp = await client.get(f"/api/routes/incidents/{incident_id}/comments")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 3
    assert len(body["items"]) == 3
    assert body["limit"] == 50
    assert body["offset"] == 0


@pytest.mark.asyncio
async def test_list_comments_pagination(client: AsyncClient):
    """GET /incidents/{id}/comments respects limit and offset."""
    incident_id = await _create_incident(client)

    for i in range(5):
        await client.post(
            f"/api/routes/incidents/{incident_id}/comments",
            json={"content": f"Comment {i}"},
        )

    # Get page 1 (2 items)
    resp = await client.get(
        f"/api/routes/incidents/{incident_id}/comments?limit=2&offset=0"
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["items"]) == 2
    assert body["total"] == 5

    # Get page 2 (2 items)
    resp = await client.get(
        f"/api/routes/incidents/{incident_id}/comments?limit=2&offset=2"
    )
    assert resp.status_code == 200
    assert len(resp.json()["items"]) == 2


@pytest.mark.asyncio
async def test_list_comments_invalid_incident(client: AsyncClient):
    """GET with non-existent incident returns 404."""
    resp = await client.get("/api/routes/incidents/non-existent-id/comments")
    assert resp.status_code == 404


# ── Update Tests ──────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_update_comment(client: AsyncClient):
    """PATCH /comments/{id} updates content."""
    incident_id = await _create_incident(client)

    create_resp = await client.post(
        f"/api/routes/incidents/{incident_id}/comments",
        json={"content": "Original content"},
    )
    comment_id = create_resp.json()["id"]

    update_resp = await client.patch(
        f"/api/routes/comments/{comment_id}",
        json={"content": "Updated content"},
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["content"] == "Updated content"


@pytest.mark.asyncio
async def test_update_nonexistent_comment(client: AsyncClient):
    """PATCH with non-existent comment returns 404."""
    resp = await client.patch(
        "/api/routes/comments/non-existent-id",
        json={"content": "Updated"},
    )
    assert resp.status_code == 404


# ── Delete Tests ──────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_delete_comment(client: AsyncClient):
    """DELETE /comments/{id} soft-deletes the comment."""
    incident_id = await _create_incident(client)

    create_resp = await client.post(
        f"/api/routes/incidents/{incident_id}/comments",
        json={"content": "To be deleted"},
    )
    comment_id = create_resp.json()["id"]

    delete_resp = await client.delete(f"/api/routes/comments/{comment_id}")
    assert delete_resp.status_code == 204

    # Verify it's gone from list
    list_resp = await client.get(f"/api/routes/incidents/{incident_id}/comments")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 0


@pytest.mark.asyncio
async def test_delete_nonexistent_comment(client: AsyncClient):
    """DELETE with non-existent comment returns 404."""
    resp = await client.delete("/api/routes/comments/non-existent-id")
    assert resp.status_code == 404


# ── Authorization Tests ───────────────────────────────────────────────

# These tests verify that only the comment author or an admin can edit/delete.
# Auth dependency is overridden per-test to simulate a different user.


@pytest.mark.asyncio
async def test_update_comment_forbidden_for_other_user(client: AsyncClient):
    """A different user cannot edit another user's comment (returns 403)."""
    incident_id = await _create_incident(client)

    # Create comment as the mock auth user (admin role)
    create_resp = await client.post(
        f"/api/routes/incidents/{incident_id}/comments",
        json={"content": "Comment by user1"},
    )
    assert create_resp.status_code == 201
    comment_id = create_resp.json()["id"]

    # Create a different user in the DB to test authorization
    from models.user import User
    from services.auth import hash_password

    async with async_session() as session:
        other_user = User(
            id="other-auth-test-user-id",
            email="other@test.com",
            hashed_password=hash_password("testpass123"),
            display_name="Other User",
            role="analyst",
            is_active=True,
        )
        session.add(other_user)
        await session.commit()

    # Override auth to return this other user for the request
    from app.main import app
    from services.auth import get_current_user

    _original_override = app.dependency_overrides.get(get_current_user)

    async def _mock_other_user():
        return other_user

    app.dependency_overrides[get_current_user] = _mock_other_user

    try:
        update_resp = await client.patch(
            f"/api/routes/comments/{comment_id}",
            json={"content": "Hacked content"},
        )
        assert update_resp.status_code == 403
    finally:
        if _original_override:
            app.dependency_overrides[get_current_user] = _original_override
        else:
            app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_delete_comment_forbidden_for_other_user(client: AsyncClient):
    """A different user cannot delete another user's comment (returns 403)."""
    incident_id = await _create_incident(client)

    # Create comment as the mock auth user
    create_resp = await client.post(
        f"/api/routes/incidents/{incident_id}/comments",
        json={"content": "User1 comment"},
    )
    assert create_resp.status_code == 201
    comment_id = create_resp.json()["id"]

    # Create a different user in DB
    from models.user import User
    from services.auth import hash_password

    async with async_session() as session:
        other_user = User(
            id="other-auth-del-user-id",
            email="otherdel@test.com",
            hashed_password=hash_password("testpass123"),
            display_name="Other User",
            role="analyst",
            is_active=True,
        )
        session.add(other_user)
        await session.commit()

    # Override auth to return this other user
    from app.main import app
    from services.auth import get_current_user

    _original_override = app.dependency_overrides.get(get_current_user)

    async def _mock_other_user():
        return other_user

    app.dependency_overrides[get_current_user] = _mock_other_user

    try:
        delete_resp = await client.delete(
            f"/api/routes/comments/{comment_id}",
        )
        assert delete_resp.status_code == 403
    finally:
        if _original_override:
            app.dependency_overrides[get_current_user] = _original_override
        else:
            app.dependency_overrides.pop(get_current_user, None)


# ── Edge Cases ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_comment_has_reply_count(client: AsyncClient):
    """Comment response includes reply_count."""
    incident_id = await _create_incident(client)

    # Create parent
    parent_resp = await client.post(
        f"/api/routes/incidents/{incident_id}/comments",
        json={"content": "Parent"},
    )
    parent_id = parent_resp.json()["id"]

    # Create reply
    await client.post(
        f"/api/routes/incidents/{incident_id}/comments",
        json={"content": "Reply", "parent_comment_id": parent_id},
    )

    # Get parent comment via listing — it should show reply_count=1
    list_resp = await client.get(f"/api/routes/incidents/{incident_id}/comments")
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    # Find the parent comment
    parent = next(i for i in items if i["id"] == parent_id)
    assert parent["reply_count"] == 1
