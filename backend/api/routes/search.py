"""Search API routes — ``GET /api/routes/search/*``.

Provides full-text search across incidents, entities, and IOC results
with composable filters and pagination.
"""

from __future__ import annotations

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.user import User
from services.auth import get_current_user
from services.search import (
    search_incidents,
    search_entities,
    search_iocs,
    get_stale_incidents,
    get_unassigned_incidents,
    get_analyst_workload,
)
from services.incidents.queue import VALID_STATUSES, VALID_SEVERITIES
from services.auth import require_role

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes/search", tags=["search"])


# ── Incident search ───────────────────────────────────────────────────


@router.get("/incidents")
async def search_incidents_endpoint(
    q: str | None = Query(None, description="Full-text search query"),
    status: str | None = Query(None, description="Filter by status"),
    severity: str | None = Query(None, description="Filter by severity"),
    assigned_to: str | None = Query(None, description="Filter by assigned analyst"),
    unassigned_only: bool = Query(False, description="Show only unassigned incidents"),
    date_from: datetime | None = Query(None, description="Start date (ISO 8601)"),
    date_to: datetime | None = Query(None, description="End date (ISO 8601)"),
    sort_by: str = Query("created_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict:
    """Search incidents with full-text query and filters."""
    incidents, total = await search_incidents(
        db,
        query=q,
        status=status,
        severity=severity,
        assigned_to=assigned_to,
        unassigned_only=unassigned_only,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_dir=sort_dir,
        limit=limit,
        offset=offset,
    )

    return {
        "items": [
            {
                "id": inc.id,
                "title": inc.title,
                "description": inc.description,
                "status": inc.status,
                "severity": inc.severity,
                "confidence_score": inc.confidence_score or 0.0,
                "assigned_to": inc.assigned_to,
                "assigned_at": inc.assigned_at.isoformat() if inc.assigned_at else None,
                "created_at": inc.created_at.isoformat() if inc.created_at else None,
                "updated_at": inc.updated_at.isoformat() if inc.updated_at else None,
            }
            for inc in incidents
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


# ── Entity search ─────────────────────────────────────────────────────


@router.get("/entities")
async def search_entities_endpoint(
    q: str | None = Query(None, description="Search query (matches entity value)"),
    entity_type: str | None = Query(None, description="Filter by entity type"),
    date_from: datetime | None = Query(None, description="Start date"),
    date_to: datetime | None = Query(None, description="End date"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict:
    """Search entities with filtering and pagination."""
    entities, total = await search_entities(
        db,
        query=q,
        entity_type=entity_type,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )

    return {
        "items": [
            {
                "id": e.id,
                "value": e.value,
                "entity_type": e.entity_type,
                "first_seen": e.first_seen.isoformat() if e.first_seen else None,
                "last_seen": e.last_seen.isoformat() if e.last_seen else None,
            }
            for e in entities
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


# ── IOC search ────────────────────────────────────────────────────────


@router.get("/iocs")
async def search_iocs_endpoint(
    q: str | None = Query(None, description="Search IOC value"),
    verdict: str | None = Query(None, description="Filter by verdict"),
    source: str | None = Query(None, description="Filter by IOC source"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict:
    """Search IOC results with filtering and pagination."""
    iocs, total = await search_iocs(
        db,
        query=q,
        verdict=verdict,
        source=source,
        limit=limit,
        offset=offset,
    )

    return {
        "items": [
            {
                "id": ioc.id,
                "ioc_value": ioc.ioc_value,
                "source": ioc.source,
                "verdict": ioc.verdict,
                "confidence": ioc.confidence,
                "alert_id": ioc.alert_id,
                "created_at": ioc.created_at.isoformat() if ioc.created_at else None,
            }
            for ioc in iocs
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


# ── Operational views ─────────────────────────────────────────────────


@router.get("/stale-incidents")
async def list_stale_incidents(
    stale_hours: int = Query(24, description="Hours without update to be considered stale"),
    status: str | None = Query(None, description="Filter by status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> dict:
    """Find stale incidents that haven't been updated in N hours."""
    incidents, total = await get_stale_incidents(
        db, stale_hours=stale_hours, status_filter=status, limit=limit, offset=offset
    )

    return {
        "items": [
            {
                "id": inc.id,
                "title": inc.title,
                "status": inc.status,
                "severity": inc.severity,
                "assigned_to": inc.assigned_to,
                "created_at": inc.created_at.isoformat() if inc.created_at else None,
                "updated_at": inc.updated_at.isoformat() if inc.updated_at else None,
            }
            for inc in incidents
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
        "stale_hours": stale_hours,
    }


@router.get("/unassigned-incidents")
async def list_unassigned_incidents(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> dict:
    """List incidents that have no analyst assigned."""
    incidents, total = await get_unassigned_incidents(db, limit=limit, offset=offset)

    return {
        "items": [
            {
                "id": inc.id,
                "title": inc.title,
                "status": inc.status,
                "severity": inc.severity,
                "created_at": inc.created_at.isoformat() if inc.created_at else None,
            }
            for inc in incidents
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/analyst-workload")
async def list_analyst_workload(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> list[dict]:
    """Get incident workload breakdown per analyst."""
    return await get_analyst_workload(db)
