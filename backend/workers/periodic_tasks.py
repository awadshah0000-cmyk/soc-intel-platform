"""Celery Beat periodic tasks — stale-incident cleanup and scheduled IOC re-checks.

These tasks are registered in ``celery_app.conf.beat_schedule`` and run on
a configurable interval (see ``celery_app.py``).

* **Stale-incident cleanup**: marks incidents that haven't been updated in
  ``STALE_HOURS`` as ``"stale"`` so analysts can prioritise active cases.
* **Scheduled IOC re-check**: re-evaluates recently observed IOC values
  against threat intel sources and updates the cache.  If a verdict
  changes for the worse a notification is dispatched.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, func, update, distinct

from workers.celery_app import celery_app

logger = logging.getLogger(__name__)

# ── Configuration defaults (can be overridden in celery_app.py Beat schedule) ──

STALE_HOURS = 24         # Incidents untouched for this many hours → stale
IOC_RECHECK_HOURS = 6    # Only re-check IOC values seen within this window
STALE_LIMIT_PER_RUN = 200  # Max incidents to mark per execution


# ═══════════════════════════════════════════════════════════════════════
# 1. Stale-incident cleanup
# ═══════════════════════════════════════════════════════════════════════

@celery_app.task(bind=True, max_retries=2, default_retry_delay=30)
def cleanup_stale_incidents(self) -> dict:
    """Mark ``open`` / ``under_investigation`` incidents as ``stale``.

    Incidents are considered stale when their ``updated_at`` is older than
    ``STALE_HOURS`` (default 24 h).  The task logs how many were affected
    so operators have visibility into the automated grooming.

    * Runs on the configured Celery Beat schedule (default every 30 min).
    * Best-effort — errors are logged and never raised.
    * Only updates a batch of ``STALE_LIMIT_PER_RUN`` per execution to
      avoid long-running transactions.
    """
    logger.info("Stale-incident cleanup started (threshold=%d h, limit=%d)", STALE_HOURS, STALE_LIMIT_PER_RUN)

    try:
        from db.session import async_session
        from models.incident import Incident

        async def _do_cleanup() -> int:
            async with async_session() as session:
                # Build cutoff timestamp
                cutoff = datetime.now(timezone.utc) - timedelta(hours=STALE_HOURS)

                # Select stale incidents
                stmt = (
                    select(Incident.id)
                    .where(
                        Incident.updated_at < cutoff,
                        Incident.status.in_(["open", "under_investigation"]),
                    )
                    .limit(STALE_LIMIT_PER_RUN)
                )
                result = await session.execute(stmt)
                stale_ids = [row[0] for row in result.all()]

                if not stale_ids:
                    logger.info("Stale-incident cleanup: no incidents to mark")
                    return 0

                # Batch update status to "stale"
                update_stmt = (
                    update(Incident)
                    .where(Incident.id.in_(stale_ids))
                    .values(status="stale", updated_at=func.now())
                )
                await session.execute(update_stmt)
                await session.commit()

                logger.info(
                    "Stale-incident cleanup: marked %d incidents as stale",
                    len(stale_ids),
                )
                return len(stale_ids)

        count = asyncio.run(_do_cleanup())
        return {"success": True, "marked_stale": count, "threshold_hours": STALE_HOURS}

    except Exception as exc:
        logger.exception("Stale-incident cleanup failed: %s", exc)
        return {"success": False, "marked_stale": 0, "error": str(exc)}


# ═══════════════════════════════════════════════════════════════════════
# 2. Scheduled IOC re-check
# ═══════════════════════════════════════════════════════════════════════

@celery_app.task(bind=True, max_retries=2, default_retry_delay=60)
def scheduled_ioc_recheck(self) -> dict:
    """Re-check recently observed IOC values against threat intel sources.

    Queries distinct IOC values from the ``ioc_results`` table that were
    first observed in the last ``IOC_RECHECK_HOURS``, then calls the
    async IOC checker pipeline for each value.  Results are written into
    the IOC cache (Redis / in-memory) so subsequent ingest events and
    UI queries benefit from the fresh data immediately.

    If any IOC's verdict has worsened (clean → suspicious/malicious) the
    task logs the change at ``WARNING`` level so operators can investigate.

    * Runs on the configured Celery Beat schedule (default every 60 min).
    * Best-effort — errors never raise.
    """
    logger.info("Scheduled IOC re-check started (window=%d h)", IOC_RECHECK_HOURS)

    try:
        from db.session import async_session
        from models.ioc import IOCResult
        from services.ioc.checker import check_single_ioc

        async def _do_recheck() -> dict:
            async with async_session() as session:
                # Query distinct IOC values seen in the recent window
                cutoff = datetime.now(timezone.utc) - timedelta(hours=IOC_RECHECK_HOURS)
                stmt = (
                    select(distinct(IOCResult.ioc_value))
                    .where(IOCResult.created_at >= cutoff)
                )
                result = await session.execute(stmt)
                ioc_values = [row[0] for row in result.all()]

                if not ioc_values:
                    logger.info("Scheduled IOC re-check: no recent IOC values to check")
                    return {"success": True, "checked": 0, "changed": 0}

            # Re-check each IOC value (all sources, sequentially)
            changes: list[dict] = []
            for ioc_value in ioc_values:
                try:
                    consensus = await check_single_ioc(ioc_value)
                    new_verdict = consensus.consensus_verdict

                    # Find previous verdict for this IOC value from DB
                    prev_stmt = (
                        select(IOCResult.verdict)
                        .where(IOCResult.ioc_value == ioc_value)
                        .order_by(IOCResult.created_at.desc())
                        .limit(1)
                    )
                    prev_result = await session.execute(prev_stmt)
                    prev_row = prev_result.first()
                    prev_verdict = prev_row[0] if prev_row else "unknown"

                    # Log if verdict worsened
                    if _verdict_worsened(prev_verdict, new_verdict):
                        logger.warning(
                            "IOC verdict worsened: value=%s prev=%s new=%s confidence=%s",
                            ioc_value, prev_verdict, new_verdict,
                            consensus.consensus_confidence,
                        )
                        changes.append({
                            "ioc_value": ioc_value,
                            "prev_verdict": prev_verdict,
                            "new_verdict": new_verdict,
                            "confidence": consensus.consensus_confidence,
                            "sources_checked": consensus.sources_checked,
                            "malicious_count": consensus.malicious_count,
                            "suspicious_count": consensus.suspicious_count,
                        })

                except Exception as exc:
                    logger.warning(
                        "Scheduled IOC re-check failed for %s: %s",
                        ioc_value, exc,
                    )

            # Cache is already updated by check_single_ioc (via set_cached_result)
            logger.info(
                "Scheduled IOC re-check complete: %d values checked, %d changes detected",
                len(ioc_values), len(changes),
            )
            return {
                "success": True,
                "checked": len(ioc_values),
                "changed": len(changes),
                "changes": changes,
            }

        return asyncio.run(_do_recheck())

    except Exception as exc:
        logger.exception("Scheduled IOC re-check failed: %s", exc)
        return {"success": False, "checked": 0, "changed": 0, "error": str(exc)}


# ── Helpers ───────────────────────────────────────────────────────────

_VERDICT_SEVERITY = {"clean": 0, "unknown": 1, "suspicious": 2, "malicious": 3}


def _verdict_worsened(prev: str, new: str) -> bool:
    """Check if the new verdict is more severe than the previous one."""
    return _VERDICT_SEVERITY.get(new, 0) > _VERDICT_SEVERITY.get(prev, 0)
