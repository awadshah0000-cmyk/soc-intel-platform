"""Dead Letter Queue service — records and manages ingestion failures.

Preserves the full raw payload so analysts can:
* Inspect what failed and why
* Replay entries after fixing the root cause
* Track retry history
"""

from __future__ import annotations

import logging
import traceback

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models.dlq_entry import DLQEntry

logger = logging.getLogger(__name__)


async def record_dlq_entry(
    db: AsyncSession,
    *,
    raw_payload: dict,
    source: str,
    error: Exception | str,
) -> DLQEntry:
    """Persist a failed ingestion to the Dead Letter Queue.

    Args:
        db: Database session.
        raw_payload: The full payload that failed to ingest.
        source: SIEM source label (e.g. ``wazuh``, ``splunk``).
        error: The exception or error message string.

    Returns:
        The created ``DLQEntry``.
    """
    error_msg = str(error)
    if isinstance(error, Exception):
        error_msg = f"{type(error).__name__}: {error}"
        tb = traceback.format_exc()
        if tb and tb != "NoneType: None\n":
            error_msg += f"\n{tb}"

    entry = DLQEntry(
        raw_payload=raw_payload,
        source=source,
        error_message=error_msg,
        retry_count=0,
        resolved=False,
    )
    db.add(entry)
    await db.flush()

    logger.error(
        "DLQ entry created id=%s source=%s error=%s",
        entry.id, source, str(error),
    )
    return entry


async def list_dlq_entries(
    db: AsyncSession,
    *,
    resolved: bool | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[DLQEntry], int]:
    """List DLQ entries with optional filtering and pagination.

    Args:
        db: Database session.
        resolved: If set, filter by resolved status. ``None`` = all.
        limit: Max items per page (default 50, max 200).
        offset: Pagination offset.

    Returns:
        (entries, total_count).
    """
    stmt = select(DLQEntry)
    count_stmt = select(func.count(DLQEntry.id))

    if resolved is not None:
        stmt = stmt.where(DLQEntry.resolved == resolved)
        count_stmt = count_stmt.where(DLQEntry.resolved == resolved)

    count_result = await db.execute(count_stmt)
    total = count_result.scalar() or 0

    stmt = (
        stmt
        .order_by(DLQEntry.created_at.desc())
        .offset(offset)
        .limit(min(limit, 200))
    )
    result = await db.execute(stmt)
    entries = list(result.scalars().all())

    return entries, total


async def resolve_dlq_entry(db: AsyncSession, entry_id: str) -> bool:
    """Mark a DLQ entry as resolved (manually handled).

    Returns ``True`` if entry was found and updated, ``False`` otherwise.
    """
    stmt = (
        update(DLQEntry)
        .where(DLQEntry.id == entry_id)
        .values(resolved=True)
    )
    result = await db.execute(stmt)
    await db.flush()
    if result.rowcount == 0:
        logger.warning("DLQ entry not found for resolve: %s", entry_id)
        return False
    logger.info("DLQ entry resolved: %s", entry_id)
    return True
