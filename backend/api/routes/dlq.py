"""DLQ API route — inspect and manage dead letter queue entries."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.user import User
from schemas.dlq import DLQEntryResponse, DLQListResponse, DLQResolveResponse
from services.auth import require_role
from services.dlq import list_dlq_entries, resolve_dlq_entry
from services.audit.service import AuditService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes/dlq", tags=["dead-letter-queue"])


@router.get("", response_model=DLQListResponse)
async def get_dlq_entries(
    resolved: bool | None = Query(None, description="Filter by resolved status"),
    limit: int = Query(50, ge=1, le=200, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> DLQListResponse:
    """List dead letter queue entries with optional filtering.

    Requires ``analyst`` role or higher.
    """
    entries, total = await list_dlq_entries(
        db, resolved=resolved, limit=limit, offset=offset
    )
    return DLQListResponse(
        items=[DLQEntryResponse.model_validate(e) for e in entries],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/{entry_id}/resolve", response_model=DLQResolveResponse)
async def resolve_entry(
    request: Request,
    entry_id: str,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> DLQResolveResponse:
    """Mark a DLQ entry as resolved (manually handled).

    Requires ``analyst`` role or higher.
    """
    ok = await resolve_dlq_entry(db, entry_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"DLQ entry {entry_id} not found")
    await db.commit()

    # ── Audit trail ─────────────────────────────────────────────────
    audit = AuditService(request=request)
    await audit.log(
        db,
        action="dlq.resolved",
        target_type="dlq_entry",
        target_id=entry_id,
        new_value={"resolved": True},
        actor_id=_user.id,
        actor_email=_user.email,
        success=True,
    )

    logger.info("DLQ entry resolved via API: %s by user %s", entry_id, _user.id)
    return DLQResolveResponse(
        id=entry_id,
        resolved=True,
        message="DLQ entry marked as resolved",
    )
