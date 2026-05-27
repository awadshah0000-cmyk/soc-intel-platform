"""Audit log query routes — ``GET /api/routes/audit``.

Provides filtered, paginated access to the immutable audit trail.
Access is restricted to ``admin`` and ``analyst`` roles (viewer role
cannot browse audit logs).
"""

from __future__ import annotations

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.user import User
from schemas.audit_log import AuditLogEntry, AuditLogListResponse
from services.audit import AuditService
from services.audit.service import get_audit_service
from services.auth import get_current_user, require_role

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes/audit", tags=["audit"])


@router.get("", response_model=AuditLogListResponse)
async def list_audit_logs(
    request: Request,
    action: str | None = Query(None, description="Filter by action type"),
    actor_id: str | None = Query(None, description="Filter by actor user ID"),
    target_type: str | None = Query(None, description="Filter by target entity type"),
    target_id: str | None = Query(None, description="Filter by target entity ID"),
    success: bool | None = Query(None, description="Filter by success/failure"),
    date_from: datetime | None = Query(None, description="Start date (ISO 8601)"),
    date_to: datetime | None = Query(None, description="End date (ISO 8601)"),
    limit: int = Query(50, ge=1, le=200, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> AuditLogListResponse:
    """Query the immutable audit log.

    Returns filtered, paginated audit entries sorted by creation time
    (newest first). Requires ``analyst`` role or higher.
    """
    audit = AuditService(request=request)
    from schemas.audit_log import AuditLogFilterParams

    filters = AuditLogFilterParams(
        action=action,
        actor_id=actor_id,
        target_type=target_type,
        target_id=target_id,
        success=success,
        date_from=date_from,
        date_to=date_to,
    )
    entries, total = await audit.list(
        db, filters=filters, limit=limit, offset=offset
    )

    return AuditLogListResponse(
        items=[AuditLogEntry.model_validate(e) for e in entries],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/target/{target_type}/{target_id}",
    response_model=AuditLogListResponse,
)
async def get_target_audit_logs(
    request: Request,
    target_type: str,
    target_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> AuditLogListResponse:
    """Get the full audit history for a specific entity (e.g., an incident)."""
    audit = AuditService(request=request)
    entries, total = await audit.get_for_target(
        db, target_type=target_type, target_id=target_id, limit=limit, offset=offset
    )

    return AuditLogListResponse(
        items=[AuditLogEntry.model_validate(e) for e in entries],
        total=total,
        limit=limit,
        offset=offset,
    )
