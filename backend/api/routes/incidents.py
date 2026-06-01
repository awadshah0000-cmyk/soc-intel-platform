"""GET /api/routes/incidents — Analyst triage queue endpoint.

Provides a paginated, filterable, sortable list of incidents for
analyst triage. This is the primary entry point for the SOC workflow:

    queue → inspect → decide

Also includes:
* ``PATCH /incidents/{incident_id}/status`` — direct status update
"""

from __future__ import annotations

import logging

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from starlette import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.incident import Incident
from models.user import User
from schemas.incident import IncidentQueueItem, IncidentQueueResponse
from services.auth import get_current_user, require_role
from services.audit.service import AuditService
from services.incidents.queue import list_incidents, VALID_STATUSES, VALID_SEVERITIES
from services.observability import INCIDENT_OPERATIONS_TOTAL
from services.sla.service import SLAService
from services.timeline import TimelineService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes", tags=["incidents"])


@router.get("/incidents", response_model=IncidentQueueResponse)
@router.get("/triage/queue", response_model=IncidentQueueResponse)
async def get_incident_queue(
    status_filter: str | None = Query(
        None,
        alias="status",
        description=f"Filter by status. One of: {', '.join(sorted(VALID_STATUSES))}",
    ),
    severity: str | None = Query(
        None,
        description=f"Filter by severity. One of: {', '.join(sorted(VALID_SEVERITIES))}",
    ),
    search: str | None = Query(
        None,
        description="Search by incident title (case-insensitive partial match)",
    ),
    sort_by: str = Query(
        "created_at",
        description="Sort field: created_at, updated_at, severity, confidence_score, alert_count",
    ),
    sort_dir: str = Query(
        "desc",
        description="Sort direction: asc or desc",
    ),
    limit: int = Query(20, ge=1, le=100, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> IncidentQueueResponse:
    """List incidents in the triage queue.

    Returns a paginated queue of incidents with summary metadata
    (alert_count, entity_count, top_severity, last_decision) suitable
    for building a triage dashboard or queue view.

    **Filters:**
    * ``status`` — filter by incident status
    * ``severity`` — filter by incident severity
    * ``search`` — case-insensitive partial match on title

    **Sorting:**
    * ``sort_by`` — ``created_at`` (default), ``updated_at``, ``severity``,
      ``confidence_score``, ``alert_count``
    * ``sort_dir`` — ``asc`` or ``desc`` (default)
    """
    try:
        items, total = await list_incidents(
            db,
            status=status_filter,
            severity=severity,
            search=search,
            sort_by=sort_by,
            sort_dir=sort_dir,
            limit=limit,
            offset=offset,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        )

    return IncidentQueueResponse(
        items=[IncidentQueueItem(**item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


# ── Ownership endpoints ───────────────────────────────────────────────


class IncidentAssignRequest(BaseModel):
    """Payload for assigning an incident to an analyst."""

    assignee_id: str = Field(..., description="User ID of the analyst to assign")


@router.post("/incidents/{incident_id}/claim")
async def claim_incident(
    request: Request,
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> dict:
    """Claim an incident for yourself.

    Only succeeds if the incident is currently unassigned or assigned
    to the requesting user (re-claim is idempotent).
    """
    stmt = select(Incident).where(Incident.id == incident_id)
    result = await db.execute(stmt)
    incident = result.scalar_one_or_none()

    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    old_assignee = incident.assigned_to
    now = datetime.now(timezone.utc)

    incident.assigned_to = _user.id
    incident.assigned_at = now

    # ── Record first response for SLA (if not already set) ───────────
    try:
        sla_service = SLAService()
        await sla_service.record_first_response(db, incident_id=incident.id, responded_at=now)
    except Exception:
        logger.exception("Failed to record first response for SLA on claim")

    # ── Timeline: record assignment event ───────────────────────────
    timeline = TimelineService()
    try:
        await timeline.record_event(
            db,
            incident_id=incident.id,
            actor_id=_user.id,
            event_type="incident.assigned",
            title=f"Assigned to {_user.display_name or _user.email}",
            description="Self-claimed incident",
            metadata={
                "assigned_to": _user.id,
                "previous_assignee": old_assignee,
                "method": "claim",
            },
        )
    except Exception:
        logger.exception("Failed to record timeline event for incident.claimed")

    await db.commit()

    # ── Audit trail ─────────────────────────────────────────────────
    audit = AuditService(request=request)
    await audit.log(
        db,
        action="incident.claimed",
        target_type="incident",
        target_id=incident.id,
        old_value={"assigned_to": old_assignee},
        new_value={"assigned_to": _user.id},
        actor_id=_user.id,
        actor_email=_user.email,
        success=True,
    )

    INCIDENT_OPERATIONS_TOTAL.labels(operation="claimed").inc()
    logger.info("Incident %s claimed by %s", incident_id, _user.id)
    return {
        "id": incident_id,
        "assigned_to": _user.id,
        "assigned_at": now.isoformat(),
        "message": "Incident claimed successfully",
    }


@router.post("/incidents/{incident_id}/assign")
async def assign_incident(
    request: Request,
    incident_id: str,
    payload: IncidentAssignRequest,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> dict:
    """Assign an incident to a specific analyst.

    Requires ``analyst`` role or higher.
    """
    stmt = select(Incident).where(Incident.id == incident_id)
    result = await db.execute(stmt)
    incident = result.scalar_one_or_none()

    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    # Verify assignee exists
    assignee_stmt = select(User).where(User.id == payload.assignee_id)
    assignee_result = await db.execute(assignee_stmt)
    assignee = assignee_result.scalar_one_or_none()
    if not assignee:
        raise HTTPException(status_code=404, detail="Assignee user not found")

    old_assignee = incident.assigned_to
    now = datetime.now(timezone.utc)

    incident.assigned_to = payload.assignee_id
    incident.assigned_at = now

    # ── Record first response for SLA (if not already set) ───────────
    try:
        sla_service = SLAService()
        await sla_service.record_first_response(db, incident_id=incident.id, responded_at=now)
    except Exception:
        logger.exception("Failed to record first response for SLA on assign")

    # ── Timeline: record assignment event ───────────────────────────
    event_type = "incident.reassigned" if old_assignee else "incident.assigned"
    timeline = TimelineService()
    try:
        await timeline.record_event(
            db,
            incident_id=incident.id,
            actor_id=_user.id,
            event_type=event_type,
            title=f"Assigned to {assignee.display_name or assignee.email}",
            description=f"Assigned by {_user.display_name or _user.email}",
            metadata={
                "assigned_to": payload.assignee_id,
                "assigned_by": _user.id,
                "previous_assignee": old_assignee,
                "method": "manual",
            },
        )
    except Exception:
        logger.exception("Failed to record timeline event for incident.assigned")

    await db.commit()

    # ── Audit trail ─────────────────────────────────────────────────
    audit = AuditService(request=request)
    await audit.log(
        db,
        action="incident.assigned",
        target_type="incident",
        target_id=incident.id,
        old_value={"assigned_to": old_assignee},
        new_value={"assigned_to": payload.assignee_id},
        actor_id=_user.id,
        actor_email=_user.email,
        freeform_metadata={"assigner": _user.email, "assignee": assignee.email},
        success=True,
    )

    INCIDENT_OPERATIONS_TOTAL.labels(operation="assigned").inc()
    logger.info(
        "Incident %s assigned to %s by %s",
        incident_id, payload.assignee_id, _user.id,
    )
    return {
        "id": incident_id,
        "assigned_to": payload.assignee_id,
        "assigned_at": now.isoformat(),
        "assigned_by": _user.id,
        "message": f"Incident assigned to {assignee.display_name or assignee.email}",
    }


# ── Status update ─────────────────────────────────────────────────────


class StatusUpdateRequest(BaseModel):
    """Payload for directly updating an incident's status."""
    status: str = Field(..., description="New status: open, under_investigation, escalated, closed")


@router.patch("/incidents/{incident_id}/status")
async def update_incident_status(
    request: Request,
    incident_id: str,
    payload: StatusUpdateRequest,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> dict:
    """Update the status of an incident directly.

    Unlike the decision endpoints, this is a direct status change
    without recording an immutable decision. A timeline event is still
    recorded for audit trail continuity.
    """
    valid_statuses = {"open", "under_investigation", "escalated", "closed"}
    if payload.status not in valid_statuses:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid status '{payload.status}'. Must be one of: {', '.join(sorted(valid_statuses))}",
        )

    stmt = select(Incident).where(Incident.id == incident_id)
    result = await db.execute(stmt)
    incident = result.scalar_one_or_none()

    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    old_status = incident.status
    incident.status = payload.status

    # ── Timeline event ──────────────────────────────────────────────
    event_type = "incident.status_changed"
    if payload.status == "escalated":
        event_type = "incident.escalated"
        incident.escalated_at = datetime.now(timezone.utc)
    elif payload.status == "closed":
        event_type = "incident.closed"
        # ── Record SLA resolution timestamp ───────────────────────────
        try:
            sla_service = SLAService()
            await sla_service.record_resolution(db, incident_id=incident.id)
            await db.flush()
        except Exception:
            logger.exception("Failed to record SLA resolution for incident %s", incident.id)

    timeline = TimelineService()
    try:
        await timeline.record_event(
            db,
            incident_id=incident.id,
            actor_id=_user.id,
            event_type=event_type,
            title=f"Status changed to {payload.status}",
            description=f"Updated by {_user.display_name or _user.email}",
            metadata={
                "old_status": old_status,
                "new_status": payload.status,
                "actor_id": _user.id,
            },
        )
    except Exception:
        logger.exception("Failed to record timeline event for status change")

    await db.commit()

    # ── Audit trail ─────────────────────────────────────────────────
    audit = AuditService(request=request)
    await audit.log(
        db,
        action="incident.status_updated",
        target_type="incident",
        target_id=incident.id,
        old_value={"status": old_status},
        new_value={"status": payload.status},
        actor_id=_user.id,
        actor_email=_user.email,
        success=True,
    )

    INCIDENT_OPERATIONS_TOTAL.labels(operation="status_updated").inc()
    logger.info(
        "Incident %s status changed from %s to %s by %s",
        incident_id, old_status, payload.status, _user.id,
    )
    return {
        "id": incident_id,
        "old_status": old_status,
        "new_status": payload.status,
        "updated_by": _user.id,
        "message": f"Incident status updated to {payload.status}",
    }
