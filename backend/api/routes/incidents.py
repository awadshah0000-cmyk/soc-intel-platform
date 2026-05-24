"""GET /api/routes/incidents — Analyst triage queue endpoint.

Provides a paginated, filterable, sortable list of incidents for
analyst triage. This is the primary entry point for the SOC workflow:

    queue → inspect → decide
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from starlette import status
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.user import User
from schemas.incident import IncidentQueueItem, IncidentQueueResponse
from services.auth import get_current_user
from services.incidents.queue import list_incidents, VALID_STATUSES, VALID_SEVERITIES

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
