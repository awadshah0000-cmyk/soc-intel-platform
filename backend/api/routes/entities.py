"""GET /api/routes/entities — Entity registry endpoints.

Provides analyst-facing entity search, profile, timeline, and pivot.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.entity import Entity
from models.user import User

from schemas.entity import (
    EntityProfile,
    EntityResponse,
    EntitySearchResult,
    EntityTimelineResponse,
)

from services.entities.registry import (
    get_entity_by_value,
    get_entity_profile,
    get_entity_timeline,
    search_entities,
)
from services.auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes", tags=["entities"])


@router.get("/entities", response_model=EntitySearchResult)
async def list_entities(
    q: str | None = Query(None, description="Search query (matches entity value)"),
    entity_type: str | None = Query(
        None,
        description="Filter by entity type (ip, domain, username, hash, hostname)",
    ),
    limit: int = Query(20, ge=1, le=100, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> EntitySearchResult:
    """Search and filter entities across all incidents.

    Supports:
    * Full-text search on entity value (``q`` parameter)
    * Type filtering (``entity_type``)
    * Pagination via ``limit`` / ``offset``
    """
    entities, total = await search_entities(
        db,
        query=q,
        entity_type=entity_type,
        limit=limit,
        offset=offset,
    )

    return EntitySearchResult(
        items=[
            EntityResponse(
                id=e.id,
                value=e.value,
                entity_type=e.entity_type,
                first_seen=e.first_seen,
                last_seen=e.last_seen,
                tags=e.tags,
            )
            for e in entities
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/entities/{entity_id}", response_model=EntityProfile)
async def get_entity(
    entity_id: str,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> EntityProfile:
    """Get full entity profile with linked alerts and incidents.

    Returns the entity's details plus all alerts it appears in across
    all incidents, and a list of distinct incidents involving this entity.
    """
    profile = await get_entity_profile(db, entity_id)
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Entity {entity_id} not found",
        )

    alerts_data: list[dict] = []
    seen_incidents: dict[str, dict] = {}

    for alert in profile.alerts:
        alert_dict = {
            "id": alert.id,
            "source": alert.source,
            "severity": alert.severity,
            "title": alert.title,
            "fingerprint": alert.fingerprint,
            "status": alert.status,
            "confidence_score": alert.confidence_score,
            "incident_id": alert.incident_id,
            "created_at": alert.created_at.isoformat() if alert.created_at else None,
        }
        alerts_data.append(alert_dict)

        if alert.incident and alert.incident.id not in seen_incidents:
            inc = alert.incident
            seen_incidents[inc.id] = {
                "id": inc.id,
                "title": inc.title,
                "status": inc.status,
                "severity": inc.severity,
                "created_at": inc.created_at.isoformat() if inc.created_at else None,
            }

    return EntityProfile(
        id=profile.id,
        value=profile.value,
        entity_type=profile.entity_type,
        first_seen=profile.first_seen,
        last_seen=profile.last_seen,
        tags=profile.tags,
        alerts=alerts_data,
        incidents=list(seen_incidents.values()),
        alert_count=len(alerts_data),
        incident_count=len(seen_incidents),
    )


@router.get("/entities/by-value/{value}", response_model=EntityProfile)
async def get_entity_by_value_endpoint(
    value: str,
    entity_type: str = Query(
        ...,
        description="Entity type (ip, domain, username, hash, hostname)",
    ),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> EntityProfile:
    """Look up an entity by its value and type (compatibility route).

    This provides the ``GET /entities/{value}`` contract compatibility
    while maintaining the existing ``GET /entities/{entity_id}`` route.
    The ``entity_type`` query parameter is required because entity values
    are only unique within their type.
    """
    profile = await get_entity_by_value(db, value, entity_type)
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Entity value={value} type={entity_type} not found",
        )

    # Build the full profile using the same logic as get_entity
    full_profile = await get_entity_profile(db, profile.id)
    if not full_profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Entity {profile.id} not found",
        )

    alerts_data: list[dict] = []
    seen_incidents: dict[str, dict] = {}

    for alert in full_profile.alerts:
        alert_dict = {
            "id": alert.id,
            "source": alert.source,
            "severity": alert.severity,
            "title": alert.title,
            "fingerprint": alert.fingerprint,
            "status": alert.status,
            "confidence_score": alert.confidence_score,
            "incident_id": alert.incident_id,
            "created_at": alert.created_at.isoformat() if alert.created_at else None,
        }
        alerts_data.append(alert_dict)

        if alert.incident and alert.incident.id not in seen_incidents:
            inc = alert.incident
            seen_incidents[inc.id] = {
                "id": inc.id,
                "title": inc.title,
                "status": inc.status,
                "severity": inc.severity,
                "created_at": inc.created_at.isoformat() if inc.created_at else None,
            }

    return EntityProfile(
        id=full_profile.id,
        value=full_profile.value,
        entity_type=full_profile.entity_type,
        first_seen=full_profile.first_seen,
        last_seen=full_profile.last_seen,
        tags=full_profile.tags,
        alerts=alerts_data,
        incidents=list(seen_incidents.values()),
        alert_count=len(alerts_data),
        incident_count=len(seen_incidents),
    )


@router.get("/entities/{entity_id}/timeline", response_model=EntityTimelineResponse)
async def get_entity_timeline_endpoint(
    entity_id: str,
    limit: int = Query(50, ge=1, le=200, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> EntityTimelineResponse:
    """Get chronological alert timeline for an entity.

    Returns alerts involving this entity sorted by created_at descending,
    with incident context for each alert.
    """
    # Verify entity exists
    profile = await get_entity_profile(db, entity_id)
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Entity {entity_id} not found",
        )

    alerts, total = await get_entity_timeline(
        db, entity_id, limit=limit, offset=offset
    )

    return EntityTimelineResponse(
        items=[
            {
                "id": a.id,
                "source": a.source,
                "severity": a.severity,
                "title": a.title,
                "fingerprint": a.fingerprint,
                "status": a.status,
                "confidence_score": a.confidence_score,
                "incident_id": a.incident_id,
                "incident_title": a.incident.title if a.incident else None,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in alerts
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
