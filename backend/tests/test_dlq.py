"""Tests for the Dead Letter Queue (DLQ) service."""

import pytest
from sqlalchemy import select

from models.dlq_entry import DLQEntry
from services.dlq import list_dlq_entries, record_dlq_entry, resolve_dlq_entry


@pytest.mark.asyncio
async def test_record_dlq_entry(client):
    """Recording a DLQ entry persists it to the database."""
    # We need a DB session — use the app's DB via dependency injection
    from db.session import async_session

    async with async_session() as db:
        entry = await record_dlq_entry(
            db,
            raw_payload={"source": "wazuh", "event_type": "test"},
            source="wazuh",
            error=ValueError("Test failure"),
        )
        await db.flush()

        assert entry.id is not None
        assert entry.source == "wazuh"
        assert "ValueError" in entry.error_message
        assert entry.retry_count == 0
        assert entry.resolved is False
        assert entry.raw_payload["source"] == "wazuh"


@pytest.mark.asyncio
async def test_record_dlq_entry_string_error(client):
    """DLQ entry with a string error message works."""
    from db.session import async_session

    async with async_session() as db:
        entry = await record_dlq_entry(
            db,
            raw_payload={"test": True},
            source="splunk",
            error="Connection refused",
        )
        await db.flush()

        assert "Connection refused" in entry.error_message


@pytest.mark.asyncio
async def test_list_dlq_entries_pagination(client):
    """list_dlq_entries returns paginated results."""
    from db.session import async_session

    async with async_session() as db:
        await record_dlq_entry(db, raw_payload={"a": 1}, source="wazuh", error="err1")
        await record_dlq_entry(db, raw_payload={"b": 2}, source="splunk", error="err2")
        await db.flush()

        entries, total = await list_dlq_entries(db)
        assert total >= 2
        assert len(entries) >= 2


@pytest.mark.asyncio
async def test_list_dlq_entries_filter_resolved(client):
    """list_dlq_entries filters by resolved status."""
    from db.session import async_session

    async with async_session() as db:
        entry = await record_dlq_entry(
            db, raw_payload={"x": 1}, source="generic", error="test"
        )
        await db.flush()
        entry_id = entry.id

        # The new entry should appear in unresolved results
        entries, total = await list_dlq_entries(db, resolved=False)
        assert total >= 1
        assert any(e.id == entry_id for e in entries)

        # Resolve the entry
        await resolve_dlq_entry(db, entry_id)
        await db.flush()

        # Now it should appear in resolved results
        entries, total = await list_dlq_entries(db, resolved=True)
        assert total >= 1
        assert any(e.id == entry_id for e in entries)

        # And not in unresolved results
        entries, _ = await list_dlq_entries(db, resolved=False)
        assert not any(e.id == entry_id for e in entries)


@pytest.mark.asyncio
async def test_resolve_dlq_entry(client):
    """Resolving a DLQ entry marks it as resolved."""
    from db.session import async_session

    async with async_session() as db:
        entry = await record_dlq_entry(
            db, raw_payload={"x": 1}, source="wazuh", error="test"
        )
        await db.flush()
        entry_id = entry.id

        result = await resolve_dlq_entry(db, entry_id)
        assert result is True

        # Verify it's resolved
        stmt = select(DLQEntry).where(DLQEntry.id == entry_id)
        result = await db.execute(stmt)
        updated = result.scalar_one()
        assert updated.resolved is True


@pytest.mark.asyncio
async def test_resolve_nonexistent_entry(client):
    """Resolving a non-existent entry returns False."""
    from db.session import async_session

    async with async_session() as db:
        result = await resolve_dlq_entry(db, "nonexistent-id")
        assert result is False
