"""Activity Feed API — unified chronological feed for incident investigations.

Routes:
* ``GET /incidents/{incident_id}/activity`` — cursor-paginated unified feed
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.user import User
from schemas.activity import ActivityCursorResponse
from services.activity import ActivityService
from services.auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes", tags=["activity"])


def _get_activity_service() -> ActivityService:
    """FastAPI dependency for ActivityService."""
    return ActivityService()


# ── Source type options for the OpenAPI spec ──────────────────────────
SOURCE_TYPE_OPTIONS = ["timeline_event", "comment", "attachment"]


@router.get(
    "/incidents/{incident_id}/activity",
    response_model=ActivityCursorResponse,
)
async def list_activity(
    request: Request,
    incident_id: str,
    source_types: str | None = Query(
        None,
        alias="source_types",
        description="Comma-separated source types to include: "
        + ", ".join(SOURCE_TYPE_OPTIONS),
    ),
    cursor: str | None = Query(
        None,
        description="Opaque cursor from the previous response for cursor-based pagination",
    ),
    limit: int = Query(
        30,
        ge=1,
        le=100,
        description="Items per page (max 100)",
    ),
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
    activity_service: ActivityService = Depends(_get_activity_service),
) -> ActivityCursorResponse:
    """List activity for an incident, newest first.

    Returns a unified, cursor-paginated feed that aggregates timeline
    events, comments, and attachments into a single chronological view.

    **Source type filtering:**
    Pass ``?source_types=comment,attachment`` to only see comments and
    attachments.  Omit to include all source types.

    **Cursor pagination:**
    Pass the ``cursor`` value from the previous response to get the
    next page.  When ``cursor`` is ``null``, all results have been
    returned.

    **Real-time updates:**
    Subscribe to the ``activity.created`` WebSocket event to receive
    new items as they are created.
    """
    parsed_types: list[str] | None = None
    if source_types:
        parsed_types = [
            t.strip() for t in source_types.split(",") if t.strip()
        ]
        # Validate source types
        valid = {"timeline_event", "comment", "attachment"}
        invalid = [t for t in parsed_types if t not in valid]
        if invalid:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid source_types: {', '.join(invalid)}. "
                f"Valid options: {', '.join(sorted(valid))}",
            )

    try:
        items, next_cursor, total = await activity_service.list_activity(
            db,
            incident_id=incident_id,
            source_types=parsed_types,
            cursor=cursor,
            limit=limit,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )

    return ActivityCursorResponse(
        items=items,
        cursor=next_cursor,
        total=total,
        limit=limit,
        source_types=parsed_types,
    )
