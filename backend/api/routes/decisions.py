"""POST /api/routes/investigation/{incident_id}/action — Decision endpoint.

Records immutable analyst decisions on incidents.

Actions:
* escalate   → marks incident as escalated
* dismiss    → marks incident as closed
* investigate → marks incident as under investigation
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.decision import Decision
from models.incident import Incident
from models.user import User
from schemas.decision import DecisionCreate, DecisionResponse
from services.auth import require_role
from services.audit.service import AuditService
from services.notification import get_notification_service
from services.timeline import TimelineService
from core.config import settings
from services.ratelimit import limiter
from services.observability import INCIDENT_OPERATIONS_TOTAL

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes", tags=["decisions"])

# ── Valid transitions ──────────────────────────────────────────────────

_INCIDENT_ACTION_MAP: dict[str, str] = {
    "escalate": "escalated",
    "dismiss": "closed",
    "investigate": "under_investigation",
}


@router.post(
    "/investigation/{incident_id}/action",
    response_model=DecisionResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(settings.rate_limit_ingest)
async def record_decision(
    request: Request,
    incident_id: str,
    decision: DecisionCreate,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> DecisionResponse:
    """Record an immutable analyst decision on an incident.

    **Actions:**
    * ``escalate`` — promote the incident for senior review
    * ``dismiss`` — close the incident as non-threatening
    * ``investigate`` — mark as actively worked

    Once recorded, decisions are **append-only** and cannot be
    modified or deleted.
    """
    # ── Validate incident exists ─────────────────────────────────────
    stmt = select(Incident).where(Incident.id == incident_id)
    result = await db.execute(stmt)
    incident = result.scalar_one_or_none()

    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident {incident_id} not found",
        )

    # ── Validate action ──────────────────────────────────────────────
    new_status = _INCIDENT_ACTION_MAP.get(decision.action)
    if new_status is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid action '{decision.action}'. Must be one of: escalate, dismiss, investigate",
        )

    # ── Record decision (immutable, append-only) ─────────────────────
    old_status = incident.status
    dec = Decision(
        incident_id=incident.id,
        action=decision.action,
        analyst_id=decision.analyst_id,
        reason=decision.reason,
    )
    db.add(dec)

    # ── Update incident status ───────────────────────────────────────
    incident.status = new_status

    # ── Timeline: record status transition (BEFORE commit, same txn) ─
    timeline = TimelineService()
    try:
        event_type_map = {
            "escalate": "incident.escalated",
            "dismiss": "incident.closed",
            "investigate": "incident.status_changed",
        }
        tl_event_type = event_type_map.get(decision.action, "incident.status_changed")
        tl_title_map = {
            "escalate": "Incident escalated",
            "dismiss": "Incident closed",
            "investigate": "Status changed to Under Investigation",
        }
        await timeline.record_event(
            db,
            incident_id=incident.id,
            actor_id=_user.id,
            event_type=tl_event_type,
            title=tl_title_map.get(decision.action, f"Status changed to {new_status}"),
            description=decision.reason,
            metadata={
                "action": decision.action,
                "old_status": old_status,
                "new_status": new_status,
                "analyst_id": _user.id,
            },
        )
    except Exception:
        logger.exception("Failed to record timeline event for %s", decision.action)

    # ── Commit everything atomically ─────────────────────────────────
    await db.commit()
    await db.refresh(dec)

    # ── Audit trail ─────────────────────────────────────────────────────
    audit = AuditService(request=request)
    await audit.log(
        db,
        action="decision.recorded",
        target_type="incident",
        target_id=incident.id,
        old_value={"status": old_status},
        new_value={"status": new_status, "action": decision.action, "reason": decision.reason},
        actor_id=_user.id,
        actor_email=_user.email,
        success=True,
    )

    # ── Notification trigger ─────────────────────────────────────────────
    try:
        if decision.action == "escalate":
            notifier = get_notification_service()
            await notifier.notify_escalation(
                db,
                incident_id=incident.id,
                title=incident.title,
                action=decision.action,
                reason=decision.reason,
                analyst=_user.display_name or _user.email,
            )
    except Exception:
        logger.exception("Escalation notification failed (best-effort)")

    # ── SOAR dispatch ────────────────────────────────────────────────────
    import os as _os

    def _build_soar_context() -> dict:
        """Build the SOAR dispatch context dict from incident and user state."""
        return {
            "incident": {
                "id": incident.id,
                "title": incident.title,
                "description": incident.description,
                "severity": incident.severity,
                "status": incident.status,
                "confidence_score": incident.confidence_score,
                "assigned_to": incident.assigned_to or "",
                "entities": [],
                "ioc_verdict": "",
                "url": "",
            },
            "decision": {
                "action": decision.action,
                "reason": decision.reason,
                "analyst_id": _user.id,
            },
            "analyst": {
                "id": _user.id,
                "email": _user.email,
                "display_name": _user.display_name or _user.email,
            },
        }

    if _os.environ.get("SOC_TESTING") == "true":
        # Run synchronously in tests to avoid SQLite ``database is locked``
        try:
            from services.soar.dispatcher import SOARActionDispatcher
            from db.session import async_session as _new_session
            async with _new_session() as soar_session:
                try:
                    dispatcher = SOARActionDispatcher()
                    await dispatcher.evaluate_and_dispatch(
                        soar_session,
                        trigger_event=f"decision.{decision.action}",
                        incident_id=incident.id,
                        context=_build_soar_context(),
                    )
                    await soar_session.commit()
                except Exception:
                    await soar_session.rollback()
                    logger.exception("SOAR dispatch failed for decision %s", decision.action)
        except Exception:
            logger.exception("Failed to dispatch SOAR for decision")
    else:
        # Fire-and-forget in production
        try:
            import asyncio
            from db.session import async_session as _new_session
            from services.soar.dispatcher import SOARActionDispatcher

            # Capture shared context at call time (before dispatch)
            _soar_ctx = _build_soar_context()

            async def _fire_soar():
                async with _new_session() as soar_session:
                    try:
                        dispatcher = SOARActionDispatcher()
                        await dispatcher.evaluate_and_dispatch(
                            soar_session,
                            trigger_event=f"decision.{decision.action}",
                            incident_id=incident.id,
                            context=_soar_ctx,
                        )
                        await soar_session.commit()
                    except Exception:
                        logger.exception("SOAR background dispatch failed for decision %s", decision.action)
                        await soar_session.rollback()

            asyncio.create_task(_fire_soar())
        except Exception:
            logger.exception("Failed to schedule SOAR dispatch for decision")

    # ── Record operation metric ────────────────────────────────────────
    if decision.action == "escalate":
        INCIDENT_OPERATIONS_TOTAL.labels(operation="escalated").inc()
    INCIDENT_OPERATIONS_TOTAL.labels(operation="decision_recorded").inc()

    logger.info(
        "Decision recorded",
        extra={
            "event": "decision.recorded",
            "incident_id": incident_id,
            "action": decision.action,
            "analyst_id": decision.analyst_id,
        },
    )

    return DecisionResponse(
        id=dec.id,
        alert_id=dec.alert_id,
        incident_id=dec.incident_id,
        action=dec.action,
        analyst_id=dec.analyst_id,
        reason=dec.reason,
        created_at=dec.created_at,
    )
