"""API routes for incident assignment automation.

Provides:
* ``GET /assignment/workload`` — analyst workload overview
* ``POST /assignment/reassign`` — trigger reassignment for an incident
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from db.session import get_db
from models.incident import Incident
from models.user import User
from services.assignment import AutoAssigner
from services.auth import get_current_user, require_role
from services.audit.service import AuditService
from services.timeline import TimelineService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes", tags=["assignment"])


# ── Schemas ───────────────────────────────────────────────────────────


class AnalystWorkloadItem(BaseModel):
    """Workload summary for a single analyst."""

    analyst_id: str
    analyst_email: str
    analyst_name: str | None = None
    role: str
    open_count: int = 0
    investigating_count: int = 0
    total_active: int = 0
    is_overloaded: bool = False


class WorkloadResponse(BaseModel):
    """Response containing all analyst workloads."""

    items: list[AnalystWorkloadItem]
    total: int
    max_workload: int


class ReassignRequest(BaseModel):
    """Payload for manual reassignment."""

    reason: str = Field(
        default="manual",
        description="Reason for reassignment: manual, analyst_overloaded, or other",
    )


class ReassignResponse(BaseModel):
    """Result of a reassignment operation."""

    incident_id: str
    old_assignee: str | None = None
    new_assignee: str | None = None
    reason: str


# ── Endpoints ─────────────────────────────────────────────────────────


@router.get("/assignment/workload", response_model=WorkloadResponse)
async def get_assignment_workload(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> WorkloadResponse:
    """Get current workload for all active analysts.

    Returns each analyst's active incident count and whether they
    are considered overloaded based on the configured threshold.
    """
    assigner = AutoAssigner()
    workloads = await assigner.get_workloads(db)

    items = [
        AnalystWorkloadItem(
            analyst_id=w["analyst_id"],
            analyst_email=w["analyst_email"],
            analyst_name=w.get("analyst_name"),
            role=w.get("role", "analyst"),
            open_count=w.get("open_count", 0),
            investigating_count=w.get("investigating_count", 0),
            total_active=w.get("total_active", 0),
            is_overloaded=w.get("is_overloaded", False),
        )
        for w in workloads
    ]

    return WorkloadResponse(
        items=items,
        total=len(items),
        max_workload=assigner.max_workload,
    )


@router.post("/assignment/reassign", response_model=ReassignResponse)
async def reassign_incident(
    request: Request,
    incident_id: str = Query(..., description="ID of the incident to reassign"),
    payload: ReassignRequest = ReassignRequest(),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("admin")),
) -> ReassignResponse:
    """Reassign an incident to a less-loaded analyst.

    Requires ``manager`` role or higher.

    If the incident is unassigned, it will be auto-assigned instead.
    If the current assignee is not overloaded and no reason is given,
    the operation is a no-op (returns current state).
    """
    assigner = AutoAssigner()
    result = await assigner.reassign_incident(db, incident_id, reason=payload.reason)

    if result is None:
        # Check if incident exists
        stmt = select(Incident).where(Incident.id == incident_id)
        exists_result = await db.execute(stmt)
        incident = exists_result.scalar_one_or_none()
        if not incident:
            raise HTTPException(status_code=404, detail="Incident not found")
        # Incident exists but no better analyst — return current state
        return ReassignResponse(
            incident_id=incident_id,
            old_assignee=incident.assigned_to,
            new_assignee=incident.assigned_to,
            reason="no_better_analyst_available",
        )

    # ── Audit trail ─────────────────────────────────────────────────
    audit = AuditService(request=request)
    await audit.log(
        db,
        action="incident.reassigned",
        target_type="incident",
        target_id=incident_id,
        old_value={"assigned_to": result["old_assignee"]},
        new_value={"assigned_to": result["new_assignee"]},
        actor_id=_user.id,
        actor_email=_user.email,
        freeform_metadata={"reason": payload.reason, "method": "auto"},
        success=True,
    )

    # Record timeline event
    timeline = TimelineService()
    try:
        await timeline.record_event(
            db,
            incident_id=incident_id,
            actor_id=_user.id,
            event_type="incident.reassigned",
            title=f"Reassigned from {result['old_assignee'] or 'unassigned'} to {result['new_assignee']}",
            description=f"Reassigned by {_user.display_name or _user.email}. Reason: {payload.reason}",
            metadata={
                "old_assignee": result["old_assignee"],
                "new_assignee": result["new_assignee"],
                "reason": payload.reason,
                "method": "auto",
            },
        )
    except Exception:
        logger.exception("Failed to record timeline event for reassignment")

    await db.commit()

    return ReassignResponse(
        incident_id=result["incident_id"],
        old_assignee=result["old_assignee"],
        new_assignee=result["new_assignee"],
        reason=payload.reason,
    )
