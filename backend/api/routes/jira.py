"""Jira integration API routes — link SOC incidents to Jira issues."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from db.session import get_db
from models.incident import Incident
from models.user import User
from schemas.jira import JiraLinkRequest, JiraLinkResponse, JiraStatusResponse
from services.auth.dependencies import get_current_user, require_role
from services.audit.service import AuditService
from services.jira_service import create_jira_issue, link_issue_to_incident
from services.websocket.manager import manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/jira", tags=["jira"])


@router.post("/link", response_model=JiraLinkResponse, status_code=status.HTTP_201_CREATED)
async def link_incident_to_jira(
    request: Request,
    payload: JiraLinkRequest,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> JiraLinkResponse:
    """Link an incident to a Jira issue.

    If ``jira_issue_key`` is provided in the payload, links an existing
    Jira issue. Otherwise, creates a new Jira issue via the Jira API.

    Requires ``analyst`` role or higher.
    """
    try:
        if payload.jira_issue_key:
            result = await link_issue_to_incident(
                db,
                incident_id=payload.incident_id,
                jira_key=payload.jira_issue_key,
                jira_url=payload.jira_issue_url,
            )
        else:
            result = await create_jira_issue(
                db,
                incident_id=payload.incident_id,
                project_key=payload.project_key,
                issue_type=payload.issue_type,
            )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    # ── Audit trail (before commit so it's in the same transaction) ──
    audit = AuditService(request=request)
    await audit.log(
        db,
        action="jira.issue.linked",
        target_type="incident",
        target_id=payload.incident_id,
        new_value={"jira_issue_key": result["jira_issue_key"]},
        actor_id=_user.id,
        actor_email=_user.email,
        success=True,
    )

    await db.commit()

    # ── WebSocket broadcast ──────────────────────────────────────────
    try:
        await manager.broadcast({
            "event": "jira.issue.linked",
            "incident_id": payload.incident_id,
            "jira_issue_key": result["jira_issue_key"],
            "jira_issue_url": result["jira_issue_url"],
        })
    except Exception:
        logger.exception("WebSocket broadcast failed for jira.issue.linked")

    return JiraLinkResponse(
        incident_id=payload.incident_id,
        jira_issue_key=result["jira_issue_key"],
        jira_issue_url=result["jira_issue_url"],
    )


@router.get("/status/{incident_id}", response_model=JiraStatusResponse)
async def get_jira_status(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> JiraStatusResponse:
    """Get the Jira link status for an incident."""
    stmt = select(Incident).where(Incident.id == incident_id)
    result = await db.execute(stmt)
    incident = result.scalar_one_or_none()

    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    return JiraStatusResponse(
        incident_id=incident.id,
        jira_issue_key=incident.jira_issue_key,
        jira_issue_url=incident.jira_issue_url,
    )
