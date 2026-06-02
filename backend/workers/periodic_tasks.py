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


# ═══════════════════════════════════════════════════════════════════════
# 3. Periodic SLA breach checker
# ═══════════════════════════════════════════════════════════════════════

@celery_app.task(bind=True, max_retries=2, default_retry_delay=30)
def check_sla_breaches(self) -> dict:
    """Evaluate SLA compliance for all active incidents.

    Runs every 1-5 minutes to detect SLA breaches.  Checks both
    response-time and resolution-time deadlines for all incidents
    that have an active SLA policy assigned.

    * Logs a warning for each detected breach.
    * Records a ``SLABreach`` entry per unique breach type per incident.
    * Updates ``incident.sla_breached = True`` on the incident.
    * Fires a timeline event and WebSocket notification for each breach.
    * Dispatches external notifications (Slack, Email) via NotificationService.
    """
    logger.info("Periodic SLA breach check started")

    try:
        from db.session import async_session
        from services.sla.service import SLAService
        from services.timeline import TimelineService
        from services.websocket.manager import manager

        async def _do_check() -> dict:
            async with async_session() as session:
                sla_service = SLAService()
                result = await sla_service.evaluate_all_active_incidents(
                    session, limit=200
                )

                # Fire timeline events for new breaches
                if result["new_breaches"] > 0:
                    from models.sla_breach import SLABreach
                    from sqlalchemy import select

                    from services.notification import get_notification_service

                    timeline = TimelineService()
                    notifier = get_notification_service()
                    breaches_stmt = select(SLABreach).order_by(
                        SLABreach.breached_at.desc()
                    ).limit(result["new_breaches"])
                    breaches_result = await session.execute(breaches_stmt)
                    recent_breaches = list(breaches_result.scalars().all())

                    for breach in recent_breaches:
                        try:
                            await timeline.record_event(
                                session,
                                incident_id=breach.incident_id,
                                actor_id=None,
                                event_type="sla.breached",
                                title=f"SLA {breach.breach_type} deadline missed",
                                description=(
                                    f"SLA {breach.breach_type} target was missed "
                                    f"(severity: {breach.severity_snapshot}). "
                                    f"Breached at {breach.breached_at.isoformat()}."
                                ),
                                metadata={
                                    "breach_id": breach.id,
                                    "breach_type": breach.breach_type,
                                    "severity_snapshot": breach.severity_snapshot,
                                    "sla_policy_id": breach.sla_policy_id,
                                    "breached_at": breach.breached_at.isoformat(),
                                },
                            )
                        except Exception:
                            logger.exception(
                                "Failed to record timeline event for SLA breach %s",
                                breach.id,
                            )

                        # WebSocket broadcast
                        try:
                            await manager.broadcast({
                                "event": "sla.breach.created",
                                "breach_id": breach.id,
                                "incident_id": breach.incident_id,
                                "breach_type": breach.breach_type,
                                "severity_snapshot": breach.severity_snapshot,
                                "breached_at": breach.breached_at.isoformat()
                                if breach.breached_at else None,
                            })
                        except Exception:
                            logger.exception(
                                "WebSocket broadcast failed for sla.breach.created"
                            )

                        # ── External notification (Slack/Email) ───────
                        try:
                            await notifier.notify_sla_breach(
                                session,
                                incident_id=breach.incident_id,
                                breach_type=breach.breach_type,
                                severity=breach.severity_snapshot,
                                incident_title=f"Incident {breach.incident_id[:8]}",
                                sla_policy_name=breach.sla_policy_id,
                                additional_metadata={
                                    "breach_id": breach.id,
                                    "source": "periodic_sla_check",
                                },
                            )
                        except Exception:
                            logger.exception(
                                "External notification failed for SLA breach %s",
                                breach.id,
                            )

                        # ── Trigger escalation for each new breach ───────
                        try:
                            from services.escalation.service import EscalationService
                            esc_svc = EscalationService()
                            esc_events = await esc_svc.evaluate_sla_breach(
                                session, breach.incident_id,
                            )
                            for ev in esc_events:
                                await timeline.record_event(
                                    session,
                                    incident_id=ev.incident_id,
                                    actor_id=None,
                                    event_type="escalation.triggered",
                                    title=f"Escalation triggered (level {ev.escalation_level})",
                                    description=ev.reason or "Escalation triggered by SLA breach",
                                    metadata={
                                        "escalation_event_id": ev.id,
                                        "rule_id": ev.rule_id,
                                        "escalation_level": ev.escalation_level,
                                        "escalated_to_role": ev.escalated_to_role,
                                    },
                                )
                                await manager.broadcast({
                                    "event": "escalation.triggered",
                                    "escalation_event_id": ev.id,
                                    "incident_id": ev.incident_id,
                                    "escalation_level": ev.escalation_level,
                                    "escalated_to_role": ev.escalated_to_role,
                                    "reason": ev.reason,
                                })

                                # ── Escalation external notification ────────
                                try:
                                    await notifier.notify_escalation_event(
                                        session,
                                        incident_id=ev.incident_id,
                                        incident_title=f"Incident {ev.incident_id[:8]}",
                                        escalation_level=ev.escalation_level,
                                        escalated_to_role=ev.escalated_to_role,
                                        reason=ev.reason,
                                        additional_metadata={
                                            "escalation_event_id": ev.id,
                                            "source": "sla_breach_escalation",
                                        },
                                    )
                                except Exception:
                                    logger.exception(
                                        "Escalation notification failed for event %s",
                                        ev.id,
                                    )
                        except Exception:
                            logger.exception(
                                "Escalation evaluation failed after SLA breach %s",
                                breach.id,
                            )

                await session.commit()
                return result

        return asyncio.run(_do_check())

    except Exception as exc:
        logger.exception("Periodic SLA breach check failed: %s", exc)
        return {"success": False, "checked": 0, "new_breaches": 0, "error": str(exc)}


# ═══════════════════════════════════════════════════════════════════════
# 4. Periodic escalation checker
# ═══════════════════════════════════════════════════════════════════════

@celery_app.task(bind=True, max_retries=2, default_retry_delay=30)
def check_incident_escalations(self) -> dict:
    """Evaluate all active incidents for escalation triggers.

    Runs periodically to detect:
    1. SLA-breached incidents that need escalation
    2. Idle incidents that exceeded the time-based threshold
    3. Status-based escalation patterns

    * Fires timeline events and WebSocket broadcasts for each escalation.
    * Best-effort — errors never raise.
    """
    logger.info("Periodic escalation check started")

    try:
        from db.session import async_session
        from services.escalation.service import EscalationService
        from services.timeline import TimelineService
        from services.websocket.manager import manager

        async def _do_check() -> dict:
            async with async_session() as session:
                esc_svc = EscalationService()
                result = await esc_svc.evaluate_all_active_incidents(
                    session, limit=200
                )

                # Fire timeline events and WebSocket for new escalations
                if result["new_events"] > 0:
                    from models.escalation_event import EscalationEvent
                    from sqlalchemy import select
                    from services.notification import get_notification_service

                    timeline = TimelineService()
                    notifier = get_notification_service()
                    events_stmt = select(EscalationEvent).order_by(
                        EscalationEvent.triggered_at.desc()
                    ).limit(result["new_events"])
                    events_result = await session.execute(events_stmt)
                    new_events = list(events_result.scalars().all())

                    for ev in new_events:
                        try:
                            await timeline.record_event(
                                session,
                                incident_id=ev.incident_id,
                                actor_id=None,
                                event_type="escalation.triggered",
                                title=f"Escalation triggered (level {ev.escalation_level})",
                                description=ev.reason or "Escalation triggered by automated rule",
                                metadata={
                                    "escalation_event_id": ev.id,
                                    "rule_id": ev.rule_id,
                                    "escalation_level": ev.escalation_level,
                                    "escalated_from_role": ev.escalated_from_role,
                                    "escalated_to_role": ev.escalated_to_role,
                                },
                            )
                        except Exception:
                            logger.exception(
                                "Failed to record timeline event for escalation %s",
                                ev.id,
                            )

                        try:
                            await manager.broadcast({
                                "event": "escalation.triggered",
                                "escalation_event_id": ev.id,
                                "incident_id": ev.incident_id,
                                "escalation_level": ev.escalation_level,
                                "escalated_from_role": ev.escalated_from_role,
                                "escalated_to_role": ev.escalated_to_role,
                                "reason": ev.reason,
                            })
                        except Exception:
                            logger.exception(
                                "WebSocket broadcast failed for escalation.triggered"
                            )

                        # ── External notification (Slack/Email) ────────
                        try:
                            await notifier.notify_escalation_event(
                                session,
                                incident_id=ev.incident_id,
                                incident_title=f"Incident {ev.incident_id[:8]}",
                                escalation_level=ev.escalation_level,
                                escalated_to_role=ev.escalated_to_role,
                                reason=ev.reason,
                                additional_metadata={
                                    "escalation_event_id": ev.id,
                                    "source": "periodic_escalation_check",
                                },
                            )
                        except Exception:
                            logger.exception(
                                "Escalation notification failed for event %s",
                                ev.id,
                            )

                await session.commit()
                return result

        return asyncio.run(_do_check())

    except Exception as exc:
        logger.exception("Periodic escalation check failed: %s", exc)
        return {"success": False, "checked": 0, "new_events": 0, "error": str(exc)}


# ═══════════════════════════════════════════════════════════════════════
# 5. Analyst overload detection
# ═══════════════════════════════════════════════════════════════════════

@celery_app.task(bind=True, max_retries=2, default_retry_delay=30)
def check_analyst_overload(self) -> dict:
    """Detect overloaded analysts and dispatch notifications.

    Queries the workload analytics service to find analysts whose
    active incident count exceeds the overload threshold.  For each
    overloaded analyst:
    * Sends external notifications (Slack, Email) via NotificationService.
    * Broadcasts a WebSocket ``analyst.overloaded`` event.
    * Creates in-app notifications via the NotificationService.

    Runs periodically to give managers visibility into workforce strain.
    """
    logger.info("Periodic analyst overload check started")

    try:
        from db.session import async_session
        from services.analytics.workload_service import WorkloadAnalyticsService
        from services.websocket.manager import manager
        from services.notification import get_notification_service

        async def _do_check() -> dict:
            async with async_session() as session:
                service = WorkloadAnalyticsService()
                analytics = await service.get_workload_analytics(session)

                overloaded = [a for a in analytics if a["is_overloaded"]]
                if not overloaded:
                    logger.info("Analyst overload check: no overloaded analysts")
                    return {"checked": len(analytics), "overloaded": 0, "notified": 0}

                notifier = get_notification_service()
                notified_count = 0

                for analyst in overloaded:
                    # ── External notification (Slack/Email) ──────────
                    try:
                        incident_ids = []  # We don't fetch individual IDs here
                        await notifier.notify_analyst_overloaded(
                            session,
                            analyst_id=analyst["analyst_id"],
                            analyst_name=analyst["analyst_name"] or analyst["analyst_email"],
                            current_load=analyst["total_active"],
                            overload_threshold=service.overload_threshold,
                            incident_ids=incident_ids,
                            additional_metadata={
                                "source": "periodic_overload_check",
                            },
                        )
                        notified_count += 1
                    except Exception:
                        logger.exception(
                            "Overload notification failed for analyst %s",
                            analyst["analyst_id"],
                        )

                    # ── WebSocket broadcast ──────────────────────────
                    try:
                        await manager.broadcast({
                            "event": "analyst.overloaded",
                            "analyst_id": analyst["analyst_id"],
                            "analyst_name": analyst["analyst_name"] or analyst["analyst_email"],
                            "analyst_email": analyst["analyst_email"],
                            "total_active": analyst["total_active"],
                            "overload_threshold": service.overload_threshold,
                            "severity_counts": analyst.get("severity_counts", {}),
                        })
                    except Exception:
                        logger.exception(
                            "WebSocket broadcast failed for analyst.overloaded"
                        )

                    # ── In-app notifications (for manager role users) ─
                    try:
                        from services.notifications.service import NotificationService as InAppNotificationService
                        from models.user import User
                        from sqlalchemy import select

                        # Notify managers and admins about the overload
                        mgr_stmt = select(User).where(
                            User.role.in_(["manager", "admin"]),
                            User.is_active.is_(True),
                        )
                        mgr_result = await session.execute(mgr_stmt)
                        managers = list(mgr_result.scalars().all())

                        in_app = InAppNotificationService()
                        for mgr in managers:
                            try:
                                await in_app.create_notification(
                                    session,
                                    user_id=mgr.id,
                                    type="analyst_overload",
                                    title=f"Analyst Overloaded: {analyst['analyst_name'] or analyst['analyst_email']}",
                                    message=(
                                        f"{analyst['analyst_name'] or analyst['analyst_email']} has "
                                        f"{analyst['total_active']} active incidents "
                                        f"(threshold: {service.overload_threshold}). "
                                        f"Consider reassigning some incidents."
                                    ),
                                )
                            except Exception:
                                logger.exception(
                                    "In-app notification failed for manager %s",
                                    mgr.id,
                                )
                    except Exception:
                        logger.exception(
                            "Failed to create in-app notifications for analyst overload"
                        )

                await session.commit()
                logger.info(
                    "Analyst overload check complete: %d analysts checked, %d overloaded, %d notified",
                    len(analytics), len(overloaded), notified_count,
                )
                return {
                    "checked": len(analytics),
                    "overloaded": len(overloaded),
                    "notified": notified_count,
                }

        return asyncio.run(_do_check())

    except Exception as exc:
        logger.exception("Analyst overload check failed: %s", exc)
        return {"success": False, "checked": 0, "overloaded": 0, "notified": 0, "error": str(exc)}


# ── Helpers ───────────────────────────────────────────────────────────

_VERDICT_SEVERITY = {"clean": 0, "unknown": 1, "suspicious": 2, "malicious": 3}


def _verdict_worsened(prev: str, new: str) -> bool:
    """Check if the new verdict is more severe than the previous one."""
    return _VERDICT_SEVERITY.get(new, 0) > _VERDICT_SEVERITY.get(prev, 0)
