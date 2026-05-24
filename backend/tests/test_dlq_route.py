"""Tests for the Dead Letter Queue API route."""

from __future__ import annotations

import pytest


pytestmark = pytest.mark.asyncio


class TestDLQRoute:
    """Integration tests for GET/POST /api/routes/dlq."""

    async def test_list_empty(self, client):
        """Listing DLQ returns 200 with proper response shape."""
        resp = await client.get("/api/routes/dlq")
        assert resp.status_code == 200
        body = resp.json()
        assert "items" in body
        assert isinstance(body["items"], list)
        assert "total" in body
        assert isinstance(body["total"], int)
        assert "limit" in body
        assert "offset" in body

    async def test_list_with_entry(self, client):
        """DLQ entries created via service are visible via API."""
        from db.session import async_session
        from services.dlq import record_dlq_entry

        async with async_session() as session:
            entry = await record_dlq_entry(
                session,
                raw_payload={"test": True},
                source="test-source",
                error="Simulated failure",
            )
            await session.commit()
            entry_id = entry.id

        resp = await client.get("/api/routes/dlq")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] >= 1
        # Find our specific entry in items
        matches = [i for i in body["items"] if i["id"] == entry_id]
        assert len(matches) == 1
        item = matches[0]
        assert item["source"] == "test-source"
        assert item["error_message"] == "Simulated failure"
        assert item["resolved"] is False
        assert item["raw_payload"] == {"test": True}

    async def test_list_pagination(self, client):
        """Pagination parameters work on DLQ list."""
        resp = await client.get("/api/routes/dlq?limit=10&offset=0")
        assert resp.status_code == 200
        body = resp.json()
        assert body["limit"] == 10
        assert body["offset"] == 0

    async def test_list_filter_resolved(self, client):
        """Filtering by resolved status works — returns proper shape."""
        resp = await client.get("/api/routes/dlq?resolved=true")
        assert resp.status_code == 200
        body = resp.json()
        assert "items" in body
        assert "total" in body
        # All returned items should have resolved=True
        for item in body["items"]:
            assert item["resolved"] is True

        resp = await client.get("/api/routes/dlq?resolved=false")
        assert resp.status_code == 200
        body2 = resp.json()
        # All returned items should have resolved=False
        for item in body2["items"]:
            assert item["resolved"] is False

    async def test_resolve_nonexistent(self, client):
        """Resolving a non-existent entry returns 404."""
        resp = await client.post("/api/routes/dlq/0000-0000/resolve")
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    async def test_resolve_entry(self, client):
        """Resolve a DLQ entry via the API."""
        # Create a DLQ entry directly via the service
        from db.session import async_session
        from services.dlq import record_dlq_entry

        async with async_session() as session:
            entry = await record_dlq_entry(
                session,
                raw_payload={"test": True},
                source="test",
                error="Test error",
            )
            await session.commit()
            entry_id = entry.id

        # Resolve via API
        resp = await client.post(f"/api/routes/dlq/{entry_id}/resolve")
        assert resp.status_code == 200
        body = resp.json()
        assert body["resolved"] is True
        assert body["id"] == entry_id

    async def test_resolve_already_resolved(self, client):
        """Resolving an already-resolved entry succeeds (idempotent)."""
        from db.session import async_session
        from services.dlq import record_dlq_entry, resolve_dlq_entry

        async with async_session() as session:
            entry = await record_dlq_entry(
                session,
                raw_payload={"test": True},
                source="test",
                error="Test error",
            )
            await session.commit()
            entry_id = entry.id

        # Resolve via API (first time)
        resp = await client.post(f"/api/routes/dlq/{entry_id}/resolve")
        assert resp.status_code == 200

        # Resolve again (should still succeed)
        resp = await client.post(f"/api/routes/dlq/{entry_id}/resolve")
        assert resp.status_code == 200
        body = resp.json()
        assert body["resolved"] is True
