"""Escalation API routes — rule management and per-incident escalation status."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select, func as sa_func
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from db.session import get_db
from models.escalation_rule import EscalationRule
from models.user import User
from schemas.escalation import (
    EscalationEventListResponse,
    EscalationEventResponse,
    EscalationRuleCreate,
    EscalationRuleListResponse,
    EscalationRuleResponse,
    EscalationRuleUpdate,
    IncidentEscalationStatus,
)
from services.auth import get_current_user, require_role
from services.audit.service import AuditService
from services.escalation.service import EscalationService
from services.websocket.manager import manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes/escalation", tags=["escalation"])


# ── Escalation Rule CRUD ─────────────────────────────────────────────


@router.get("/rules", response_model=EscalationRuleListResponse)
async def list_escalation_rules(
    active_only: bool = Query(False, description="Only return active rules"),
    trigger_type: str | None = Query(
        None, description="Filter by trigger type (sla_breach | time_based | status_based)"
    ),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> EscalationRuleListResponse:
    """List all escalation rules with optional filters."""
    stmt = select(EscalationRule).order_by(
        EscalationRule.severity_level.asc(),
        EscalationRule.escalation_level.asc(),
    )

    if active_only:
        stmt = stmt.where(EscalationRule.is_active.is_(True))
    if trigger_type:
        stmt = stmt.where(EscalationRule.trigger_type == trigger_type)

    result = await db.execute(stmt)
    rules = list(result.scalars().all())

    return EscalationRuleListResponse(
        items=[EscalationRuleResponse.model_validate(r) for r in rules],
        total=len(rules),
    )


@router.post("/rules", response_model=EscalationRuleResponse, status_code=status.HTTP_201_CREATED)
async def create_escalation_rule(
    request: Request,
    payload: EscalationRuleCreate,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("admin")),
) -> EscalationRuleResponse:
    """Create a new escalation rule.

    Requires ``admin`` role.
    """
    rule = EscalationRule(
        name=payload.name,
        description=payload.description,
        severity_level=payload.severity_level,
        trigger_type=payload.trigger_type,
        trigger_threshold_minutes=payload.trigger_threshold_minutes,
        escalation_level=payload.escalation_level,
        target_role=payload.target_role,
        is_active=payload.is_active,
    )
    db.add(rule)
    await db.flush()
    await db.refresh(rule)

    # ── Audit trail ─────────────────────────────────────────────────
    audit = AuditService(request=request)
    await audit.log(
        db,
        action="escalation.rule.created",
        target_type="escalation_rule",
        target_id=rule.id,
        new_value=payload.model_dump(),
        actor_id=_user.id,
        actor_email=_user.email,
        success=True,
    )

    await db.commit()

    # ── WebSocket broadcast ──────────────────────────────────────────
    try:
        await manager.broadcast({
            "event": "escalation.rule.created",
            "rule_id": rule.id,
            "name": rule.name,
            "trigger_type": rule.trigger_type,
        })
    except Exception:
        logger.exception("WebSocket broadcast failed for escalation.rule.created")

    return EscalationRuleResponse.model_validate(rule)


@router.patch("/rules/{rule_id}", response_model=EscalationRuleResponse)
async def update_escalation_rule(
    request: Request,
    rule_id: str,
    payload: EscalationRuleUpdate,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("admin")),
) -> EscalationRuleResponse:
    """Update an existing escalation rule.

    Requires ``admin`` role.
    """
    stmt = select(EscalationRule).where(EscalationRule.id == rule_id)
    result = await db.execute(stmt)
    rule = result.scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="Escalation rule not found")

    old_values = {
        "name": rule.name,
        "severity_level": rule.severity_level,
        "trigger_type": rule.trigger_type,
        "trigger_threshold_minutes": rule.trigger_threshold_minutes,
        "escalation_level": rule.escalation_level,
        "target_role": rule.target_role,
        "is_active": rule.is_active,
    }

    if payload.name is not None:
        rule.name = payload.name
    if payload.description is not None:
        rule.description = payload.description
    if payload.severity_level is not None:
        rule.severity_level = payload.severity_level
    if payload.trigger_type is not None:
        rule.trigger_type = payload.trigger_type
    if payload.trigger_threshold_minutes is not None:
        rule.trigger_threshold_minutes = payload.trigger_threshold_minutes
    if payload.escalation_level is not None:
        rule.escalation_level = payload.escalation_level
    if payload.target_role is not None:
        rule.target_role = payload.target_role
    if payload.is_active is not None:
        rule.is_active = payload.is_active

    await db.flush()
    await db.refresh(rule)

    # ── Audit trail ─────────────────────────────────────────────────
    audit = AuditService(request=request)
    await audit.log(
        db,
        action="escalation.rule.updated",
        target_type="escalation_rule",
        target_id=rule.id,
        old_value=old_values,
        new_value=payload.model_dump(exclude_none=True),
        actor_id=_user.id,
        actor_email=_user.email,
        success=True,
    )

    await db.commit()

    return EscalationRuleResponse.model_validate(rule)


# ── Incident Escalation Status ───────────────────────────────────────


@router.get("/incidents/{incident_id}", response_model=IncidentEscalationStatus)
async def get_incident_escalation_status(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> IncidentEscalationStatus:
    """Get the escalation status for a specific incident.

    Returns current escalation level and history of escalation events.
    """
    svc = EscalationService()
    status_result = await svc.get_incident_escalation_status(db, incident_id)

    if status_result is None:
        raise HTTPException(status_code=404, detail="Incident not found")

    return status_result


# ── Escalation Event History ──────────────────────────────────────────


@router.get("/events", response_model=EscalationEventListResponse)
async def list_escalation_events(
    incident_id: str | None = Query(None, description="Filter by incident ID"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> EscalationEventListResponse:
    """List escalation events with optional incident filtering."""
    from models.escalation_event import EscalationEvent

    filters = []
    if incident_id:
        filters.append(EscalationEvent.incident_id == incident_id)

    stmt = select(EscalationEvent).order_by(EscalationEvent.triggered_at.desc())
    if filters:
        stmt = stmt.where(*filters)

    result = await db.execute(stmt.limit(limit).offset(offset))
    events = list(result.scalars().all())

    count_stmt = select(sa_func.count(EscalationEvent.id))
    if filters:
        count_stmt = count_stmt.where(*filters)
    count_result = await db.execute(count_stmt)
    total = count_result.scalar() or 0

    return EscalationEventListResponse(
        items=[EscalationEventResponse.model_validate(e) for e in events],
        total=total,
    )
