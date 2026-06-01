"""Integration tests for the Attachment API — upload, list, download, delete, and validation."""

import io
import os
import shutil

import pytest
from httpx import AsyncClient

from db.session import async_session
from models.incident import Incident
from core.config import settings


# ── Helper: create an incident directly via DB ────────────────────────


async def _create_incident(client: AsyncClient) -> str:
    """Create an incident directly in the database and return its ID."""
    async with async_session() as session:
        incident = Incident(
            title="Attachment test incident",
            severity="low",
            status="open",
        )
        session.add(incident)
        await session.commit()
        await session.refresh(incident)
        return incident.id


# ── Helper: build multipart upload payload ────────────────────────────


def _make_upload_file(
    filename: str = "test.txt",
    content: bytes = b"Hello, SOC Platform!",
    content_type: str = "text/plain",
) -> dict:
    """Build a multipart form data dict for file upload."""
    return {
        "file": (filename, io.BytesIO(content), content_type),
    }


# ── Upload Tests ──────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_upload_attachment(client: AsyncClient):
    """POST /incidents/{id}/attachments uploads a file."""
    incident_id = await _create_incident(client)
    upload_data = _make_upload_file()

    resp = await client.post(
        f"/api/routes/incidents/{incident_id}/attachments",
        files=upload_data,
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["filename"] == "test.txt"
    assert body["content_type"] == "text/plain"
    assert body["file_size"] == len(b"Hello, SOC Platform!")
    assert body["incident_id"] == incident_id
    assert body["uploaded_by"] is not None
    assert body["is_deleted"] is False
    assert "id" in body
    assert "sha256_hash" in body
    assert len(body["sha256_hash"]) == 64  # SHA-256 hex digest
    assert "created_at" in body


@pytest.mark.asyncio
async def test_upload_attachment_png(client: AsyncClient):
    """POST uploads a PNG image successfully."""
    incident_id = await _create_incident(client)

    # Minimal valid PNG (1x1 pixel)
    png_data = bytes([
        0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A,  # PNG signature
        0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52,  # IHDR chunk
        0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
        0x08, 0x02, 0x00, 0x00, 0x00, 0x90, 0x77, 0x53,
        0xDE, 0x00, 0x00, 0x00, 0x0C, 0x49, 0x44, 0x41,
        0x54, 0x08, 0xD7, 0x63, 0x60, 0x60, 0x60, 0x00,
        0x00, 0x00, 0x04, 0x00, 0x01, 0x27, 0x34, 0x27,
        0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4E, 0x44,
        0xAE, 0x42, 0x60, 0x82,
    ])

    resp = await client.post(
        f"/api/routes/incidents/{incident_id}/attachments",
        files=_make_upload_file(
            filename="test.png",
            content=png_data,
            content_type="image/png",
        ),
    )
    assert resp.status_code == 201
    assert resp.json()["content_type"] == "image/png"
    assert resp.json()["file_size"] == len(png_data)


@pytest.mark.asyncio
async def test_upload_attachment_invalid_incident(client: AsyncClient):
    """POST with non-existent incident returns 400."""
    resp = await client.post(
        "/api/routes/incidents/non-existent-id/attachments",
        files=_make_upload_file(),
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_upload_attachment_no_file(client: AsyncClient):
    """POST without file field returns 422."""
    incident_id = await _create_incident(client)

    resp = await client.post(
        f"/api/routes/incidents/{incident_id}/attachments",
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_upload_attachment_disallowed_mime(client: AsyncClient):
    """POST with disallowed MIME type returns 400."""
    incident_id = await _create_incident(client)

    resp = await client.post(
        f"/api/routes/incidents/{incident_id}/attachments",
        files=_make_upload_file(
            filename="test.exe",
            content=b"dummy exe content",
            content_type="application/x-msdownload",
        ),
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_upload_attachment_too_large(client: AsyncClient):
    """POST with oversized file returns 400."""
    incident_id = await _create_incident(client)

    big_data = b"x" * ((settings.max_upload_size_mb * 1024 * 1024) + 1)
    resp = await client.post(
        f"/api/routes/incidents/{incident_id}/attachments",
        files=_make_upload_file(
            filename="big.txt",
            content=big_data,
            content_type="text/plain",
        ),
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_upload_attachment_mime_mismatch(client: AsyncClient):
    """POST with filename extension mismatching content type returns 400."""
    incident_id = await _create_incident(client)

    resp = await client.post(
        f"/api/routes/incidents/{incident_id}/attachments",
        files=_make_upload_file(
            filename="report.pdf",
            content=b"Not a real PDF at all",
            content_type="image/png",  # wrong!
        ),
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_upload_attachment_path_traversal(client: AsyncClient):
    """POST with path traversal in filename returns 400."""
    incident_id = await _create_incident(client)

    resp = await client.post(
        f"/api/routes/incidents/{incident_id}/attachments",
        files=_make_upload_file(
            filename="../../../etc/passwd",
            content=b"hack",
            content_type="text/plain",
        ),
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_upload_attachment_bad_magic_bytes(client: AsyncClient):
    """POST with PNG extension but non-PNG content returns 400."""
    incident_id = await _create_incident(client)

    resp = await client.post(
        f"/api/routes/incidents/{incident_id}/attachments",
        files=_make_upload_file(
            filename="image.png",
            content=b"This is definitely not a PNG file",
            content_type="image/png",
        ),
    )
    assert resp.status_code == 400


# ── List Tests ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_list_attachments(client: AsyncClient):
    """GET /incidents/{id}/attachments returns paginated attachments."""
    incident_id = await _create_incident(client)

    # Upload multiple files
    for i in range(3):
        await client.post(
            f"/api/routes/incidents/{incident_id}/attachments",
            files=_make_upload_file(
                filename=f"file_{i}.txt",
                content=f"Content {i}".encode(),
            ),
        )

    resp = await client.get(f"/api/routes/incidents/{incident_id}/attachments")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 3
    assert len(body["items"]) == 3
    assert body["limit"] == 50
    assert body["offset"] == 0


@pytest.mark.asyncio
async def test_list_attachments_pagination(client: AsyncClient):
    """GET /incidents/{id}/attachments respects limit and offset."""
    incident_id = await _create_incident(client)

    for i in range(5):
        await client.post(
            f"/api/routes/incidents/{incident_id}/attachments",
            files=_make_upload_file(
                filename=f"file_{i}.txt",
                content=f"Content {i}".encode(),
            ),
        )

    # Get page 1 (2 items)
    resp = await client.get(
        f"/api/routes/incidents/{incident_id}/attachments?limit=2&offset=0"
    )
    assert resp.status_code == 200
    assert len(resp.json()["items"]) == 2
    assert resp.json()["total"] == 5

    # Get page 2 (2 items)
    resp = await client.get(
        f"/api/routes/incidents/{incident_id}/attachments?limit=2&offset=2"
    )
    assert resp.status_code == 200
    assert len(resp.json()["items"]) == 2


@pytest.mark.asyncio
async def test_list_attachments_invalid_incident(client: AsyncClient):
    """GET with non-existent incident returns 404."""
    resp = await client.get("/api/routes/incidents/non-existent-id/attachments")
    assert resp.status_code == 404


# ── Download Tests ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_download_attachment(client: AsyncClient):
    """GET /attachments/{id}/download returns the file."""
    incident_id = await _create_incident(client)

    content = b"Downloadable content"
    upload_resp = await client.post(
        f"/api/routes/incidents/{incident_id}/attachments",
        files=_make_upload_file(content=content),
    )
    attachment_id = upload_resp.json()["id"]

    resp = await client.get(
        f"/api/routes/attachments/{attachment_id}/download"
    )
    assert resp.status_code == 200
    assert resp.content == content
    assert resp.headers.get("content-type", "").startswith("text/plain")
    assert resp.headers.get("x-sha256-hash") is not None


@pytest.mark.asyncio
async def test_download_attachment_not_found(client: AsyncClient):
    """GET /attachments/{id}/download with non-existent ID returns 404."""
    resp = await client.get(
        "/api/routes/attachments/non-existent-id/download"
    )
    assert resp.status_code == 404


# ── Delete Tests ──────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_delete_attachment(client: AsyncClient):
    """DELETE /attachments/{id} soft-deletes the attachment."""
    incident_id = await _create_incident(client)

    upload_resp = await client.post(
        f"/api/routes/incidents/{incident_id}/attachments",
        files=_make_upload_file(),
    )
    attachment_id = upload_resp.json()["id"]

    delete_resp = await client.delete(
        f"/api/routes/attachments/{attachment_id}"
    )
    assert delete_resp.status_code == 204

    # Verify it's gone from list
    list_resp = await client.get(
        f"/api/routes/incidents/{incident_id}/attachments"
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 0


@pytest.mark.asyncio
async def test_delete_nonexistent_attachment(client: AsyncClient):
    """DELETE with non-existent attachment returns 404."""
    resp = await client.delete("/api/routes/attachments/non-existent-id")
    assert resp.status_code == 404


# ── Authorization Tests ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_delete_attachment_forbidden_for_other_user(client: AsyncClient):
    """A different user cannot delete another user's attachment (returns 403)."""
    incident_id = await _create_incident(client)

    # Upload as the mock auth user (admin role)
    upload_resp = await client.post(
        f"/api/routes/incidents/{incident_id}/attachments",
        files=_make_upload_file(content=b"User1 file"),
    )
    assert upload_resp.status_code == 201
    attachment_id = upload_resp.json()["id"]

    # Create a different user in the DB
    from models.user import User
    from services.auth import hash_password

    async with async_session() as session:
        other_user = User(
            id="other-attachment-auth-user-id",
            email="other_attachment@test.com",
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
            f"/api/routes/attachments/{attachment_id}",
        )
        assert delete_resp.status_code == 403
    finally:
        if _original_override:
            app.dependency_overrides[get_current_user] = _original_override
        else:
            app.dependency_overrides.pop(get_current_user, None)


# ── Cleanup ───────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _cleanup_uploaded_files():
    """Clean up upload directory after each test."""
    yield
    # Remove uploaded files from test runs
    upload_dir = settings.upload_dir
    if os.path.exists(upload_dir):
        for item in os.listdir(upload_dir):
            item_path = os.path.join(upload_dir, item)
            if os.path.isdir(item_path):
                shutil.rmtree(item_path)
