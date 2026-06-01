"""SLA API routes — policy management and per-incident SLA status."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from db.session import get_db
from models.sla_policy import SLAPolicy
from models.user import User
from schemas.sla import (
    IncidentSLAStatus,
    SLABreachListResponse,
    SLABreachResponse,
    SLAPolicyCreate,
    SLAPolicyListResponse,
    SLAPolicyResponse,
    SLAPolicyUpdate,
)
from services.auth import get_current_user, require_role
from services.audit.service import AuditService
from services.sla.service import SLAService
from services.websocket.manager import manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes/sla", tags=["sla"])


# ── SLA Policy CRUD ──────────────────────────────────────────────────


@router.get("/policies", response_model=SLAPolicyListResponse)
async def list_sla_policies(
    active_only: bool = Query(False, description="Only return active policies"),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> SLAPolicyListResponse:
    """List all SLA policies.

    Optionally filter to active policies only.
    """
    stmt = select(SLAPolicy).order_by(
        SLAPolicy.severity_level.asc()
    )
    if active_only:
        stmt = stmt.where(SLAPolicy.is_active.is_(True))

    result = await db.execute(stmt)
    policies = list(result.scalars().all())

    return SLAPolicyListResponse(
        items=[SLAPolicyResponse.model_validate(p) for p in policies],
        total=len(policies),
    )


@router.post("/policies", response_model=SLAPolicyResponse, status_code=status.HTTP_201_CREATED)
async def create_sla_policy(
    request: Request,
    payload: SLAPolicyCreate,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("admin")),
) -> SLAPolicyResponse:
    """Create a new SLA policy.

    Requires ``admin`` role.
    """
    # Check for duplicate severity level
    existing_stmt = select(SLAPolicy).where(
        SLAPolicy.severity_level == payload.severity_level
    )
    existing_result = await db.execute(existing_stmt)
    if existing_result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"SLA policy for severity '{payload.severity_level}' already exists",
        )

    policy = SLAPolicy(
        name=payload.name,
        severity_level=payload.severity_level,
        response_time_minutes=payload.response_time_minutes,
        resolution_time_minutes=payload.resolution_time_minutes,
        is_active=payload.is_active,
    )
    db.add(policy)
    await db.flush()
    await db.refresh(policy)

    # ── Audit trail ─────────────────────────────────────────────────
    audit = AuditService(request=request)
    await audit.log(
        db,
        action="sla.policy.created",
        target_type="sla_policy",
        target_id=policy.id,
        new_value=payload.model_dump(),
        actor_id=_user.id,
        actor_email=_user.email,
        success=True,
    )

    await db.commit()

    # ── WebSocket broadcast ──────────────────────────────────────────
    try:
        await manager.broadcast({
            "event": "sla.policy.created",
            "policy_id": policy.id,
            "name": policy.name,
            "severity_level": policy.severity_level,
        })
    except Exception:
        logger.exception("WebSocket broadcast failed for sla.policy.created")

    return SLAPolicyResponse.model_validate(policy)


@router.patch("/policies/{policy_id}", response_model=SLAPolicyResponse)
async def update_sla_policy(
    request: Request,
    policy_id: str,
    payload: SLAPolicyUpdate,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("admin")),
) -> SLAPolicyResponse:
    """Update an existing SLA policy.

    Requires ``admin`` role.
    """
    stmt = select(SLAPolicy).where(SLAPolicy.id == policy_id)
    result = await db.execute(stmt)
    policy = result.scalar_one_or_none()
    if not policy:
        raise HTTPException(status_code=404, detail="SLA policy not found")

    old_values = {
        "name": policy.name,
        "response_time_minutes": policy.response_time_minutes,
        "resolution_time_minutes": policy.resolution_time_minutes,
        "is_active": policy.is_active,
    }

    if payload.name is not None:
        policy.name = payload.name
    if payload.response_time_minutes is not None:
        policy.response_time_minutes = payload.response_time_minutes
    if payload.resolution_time_minutes is not None:
        policy.resolution_time_minutes = payload.resolution_time_minutes
    if payload.is_active is not None:
        policy.is_active = payload.is_active

    await db.flush()
    await db.refresh(policy)

    # ── Audit trail ─────────────────────────────────────────────────
    audit = AuditService(request=request)
    await audit.log(
        db,
        action="sla.policy.updated",
        target_type="sla_policy",
        target_id=policy.id,
        old_value=old_values,
        new_value=payload.model_dump(exclude_none=True),
        actor_id=_user.id,
        actor_email=_user.email,
        success=True,
    )

    await db.commit()

    return SLAPolicyResponse.model_validate(policy)


# ── Incident SLA Status ──────────────────────────────────────────────


@router.get("/incidents/{incident_id}", response_model=IncidentSLAStatus)
async def get_incident_sla_status(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> IncidentSLAStatus:
    """Get SLA status for a specific incident.

    Returns deadline times, remaining seconds, breach status, and
    response/resolution status indicators.
    """
    sla_service = SLAService()
    status_result = await sla_service.get_incident_sla_status(db, incident_id)

    if status_result is None:
        raise HTTPException(status_code=404, detail="Incident not found")

    return status_result


# ── SLA Breach History ───────────────────────────────────────────────


@router.get("/breaches", response_model=SLABreachListResponse)
async def list_sla_breaches(
    incident_id: str | None = Query(None, description="Filter by incident ID"),
    breach_type: str | None = Query(
        None, description="Filter by breach type (response | resolution)"
    ),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> SLABreachListResponse:
    """List SLA breaches with optional filtering."""
    from models.sla_breach import SLABreach
    from sqlalchemy import func as sa_func

    # Build query filters
    filters = []
    if incident_id:
        filters.append(SLABreach.incident_id == incident_id)
    if breach_type:
        filters.append(SLABreach.breach_type == breach_type)

    # Fetch paginated results
    stmt = select(SLABreach).order_by(SLABreach.breached_at.desc())
    if filters:
        stmt = stmt.where(*filters)
    result = await db.execute(stmt.limit(limit).offset(offset))
    breaches = list(result.scalars().all())

    # Count total
    count_stmt = select(sa_func.count(SLABreach.id))
    if filters:
        count_stmt = count_stmt.where(*filters)
    count_result = await db.execute(count_stmt)
    total = count_result.scalar() or 0

    return SLABreachListResponse(
        items=[SLABreachResponse.model_validate(b) for b in breaches],
        total=total,
    )
