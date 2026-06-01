"""Timeline API — chronological investigation timeline for incidents.

Routes:
* ``GET /incidents/{incident_id}/timeline`` — list events (with filtering)
* ``POST /incidents/{incident_id}/timeline`` — record a manual event (admin)
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.user import User
from schemas.timeline import TimelineEventResponse, TimelineListResponse, TimelineRecordRequest
from services.auth import get_current_user, require_role
from services.timeline import TimelineService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes", tags=["timeline"])


def _get_timeline_service() -> TimelineService:
    """FastAPI dependency for TimelineService."""
    return TimelineService()


@router.get(
    "/incidents/{incident_id}/timeline",
    response_model=TimelineListResponse,
)
async def list_timeline_events(
    request: Request,
    incident_id: str,
    event_types: str | None = Query(
        None,
        alias="event_types",
        description="Comma-separated list of event types to filter by",
    ),
    limit: int = Query(50, ge=1, le=200, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
    timeline_service: TimelineService = Depends(_get_timeline_service),
) -> TimelineListResponse:
    """List timeline events for an incident, newest first.

    Supports optional filtering by event type (comma-separated).
    """
    parsed_types: list[str] | None = None
    if event_types:
        parsed_types = [t.strip() for t in event_types.split(",") if t.strip()]

    try:
        items, total = await timeline_service.list_events(
            db,
            incident_id=incident_id,
            event_types=parsed_types,
            limit=limit,
            offset=offset,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )

    return TimelineListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        event_types=parsed_types,
    )


@router.post(
    "/incidents/{incident_id}/timeline",
    response_model=TimelineEventResponse,
    status_code=status.HTTP_201_CREATED,
)
async def record_timeline_event(
    request: Request,
    incident_id: str,
    payload: TimelineRecordRequest,
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(require_role("analyst")),
    timeline_service: TimelineService = Depends(_get_timeline_service),
) -> TimelineEventResponse:
    """Manually record a timeline event (for internal/admin use)."""
    try:
        response = await timeline_service.record_event(
            db,
            incident_id=incident_id,
            actor_id=_current_user.id,
            event_type=payload.event_type,
            title=payload.title,
            description=payload.description,
            metadata=payload.metadata,
        )
        await db.commit()
        return response
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
