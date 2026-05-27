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
from services.observability import DLQ_ENTRIES_TOTAL, DLQ_RESOLVED_TOTAL, DLQ_SIZE

logger = logging.getLogger(__name__)

# Maximum number of automatic retry attempts before an entry is
# flagged for manual review.
MAX_RETRY_COUNT = 3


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

    # ── Metrics ───────────────────────────────────────────────────────
    DLQ_ENTRIES_TOTAL.labels(source=source).inc()
    DLQ_SIZE.inc()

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
    DLQ_RESOLVED_TOTAL.labels(method="manual").inc()
    DLQ_SIZE.dec()
    logger.info("DLQ entry resolved: %s", entry_id)
    return True


async def retry_dlq_entry(
    db: AsyncSession,
    entry_id: str,
    reingest_callback=None,
) -> tuple[bool, str]:
    """Retry a DLQ entry by re-ingesting its payload.

    Increments ``retry_count``.  If ``retry_count`` exceeds
    ``MAX_RETRY_COUNT`` the entry is automatically marked as
    resolved (requiring manual review).

    Args:
        db: Database session.
        entry_id: The DLQ entry to retry.
        reingest_callback: Optional async callable that takes
            ``raw_payload`` and returns ``(success, message)``.
            If ``None``, only the count is incremented.

    Returns:
        ``(success, message)``.
    """
    stmt = select(DLQEntry).where(DLQEntry.id == entry_id)
    result = await db.execute(stmt)
    entry = result.scalar_one_or_none()

    if not entry:
        return False, f"DLQ entry {entry_id} not found"

    if entry.resolved:
        return False, f"DLQ entry {entry_id} is already resolved"

    new_count = entry.retry_count + 1

    if reingest_callback:
        try:
            success, message = await reingest_callback(entry.raw_payload)
            if not success:
                DLQ_RESOLVED_TOTAL.labels(method="retry_failed").inc()
                # Mark resolved on success
                stmt_update = (
                    update(DLQEntry)
                    .where(DLQEntry.id == entry_id)
                    .values(retry_count=new_count, resolved=True)
                )
                await db.execute(stmt_update)
                await db.flush()
                DLQ_RESOLVED_TOTAL.labels(method="retry_success").inc()
                DLQ_SIZE.dec()
                logger.info(
                    "DLQ retry succeeded id=%s retry_count=%d",
                    entry_id, new_count,
                )
                return True, f"Retry {new_count} succeeded: {message}"
            else:
                logger.warning(
                    "DLQ retry failed id=%s retry_count=%d: %s",
                    entry_id, new_count, message,
                )
        except Exception as exc:
            message = f"Retry callback raised: {exc}"
            logger.exception("DLQ retry callback error id=%s", entry_id)
            new_count -= 1  # Don't count callback errors as retries
            return False, message

    # Update retry count and auto-resolve if over limit
    auto_resolve = new_count >= MAX_RETRY_COUNT
    stmt_update = (
        update(DLQEntry)
        .where(DLQEntry.id == entry_id)
        .values(retry_count=new_count, resolved=auto_resolve)
    )
    await db.execute(stmt_update)
    await db.flush()

    if auto_resolve:
        DLQ_RESOLVED_TOTAL.labels(method="auto").inc()
        DLQ_SIZE.dec()

    status = "auto-resolved (max retries exceeded)" if auto_resolve else f"retry_count={new_count}"
    logger.info("DLQ retry recorded id=%s %s", entry_id, status)
    return True, f"Retry recorded: {status}"
