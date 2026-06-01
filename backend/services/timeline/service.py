"""TimelineService — records and serves chronological investigation timeline events.

Supports:
* Automatic event creation for lifecycle hooks
* Filtering by event type(s)
* Pagination with total count
* WebSocket broadcast for real-time updates
"""

from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from models.incident import Incident
from models.timeline_event import TimelineEvent
from models.user import User
from schemas.timeline import TimelineEventResponse
from services.websocket.manager import manager

logger = logging.getLogger(__name__)

# ── Event type constants ──────────────────────────────────────────────
EVENT_INCIDENT_CREATED = "incident.created"
EVENT_INCIDENT_ASSIGNED = "incident.assigned"
EVENT_INCIDENT_REASSIGNED = "incident.reassigned"
EVENT_INCIDENT_STATUS_CHANGED = "incident.status_changed"
EVENT_INCIDENT_ESCALATED = "incident.escalated"
EVENT_INCIDENT_CLOSED = "incident.closed"
EVENT_COMMENT_CREATED = "comment.created"
EVENT_COMMENT_EDITED = "comment.edited"
EVENT_ATTACHMENT_UPLOADED = "attachment.uploaded"
EVENT_SLA_ASSIGNED = "sla.assigned"
EVENT_SLA_BREACHED = "sla.breached"
EVENT_SLA_UPDATED = "sla.updated"

# Human-readable labels for event types
EVENT_LABELS: dict[str, str] = {
    EVENT_INCIDENT_CREATED: "Incident Created",
    EVENT_INCIDENT_ASSIGNED: "Assigned",
    EVENT_INCIDENT_REASSIGNED: "Reassigned",
    EVENT_INCIDENT_STATUS_CHANGED: "Status Changed",
    EVENT_INCIDENT_ESCALATED: "Escalated",
    EVENT_INCIDENT_CLOSED: "Closed",
    EVENT_COMMENT_CREATED: "Comment Added",
    EVENT_COMMENT_EDITED: "Comment Edited",
    EVENT_ATTACHMENT_UPLOADED: "Attachment Uploaded",
    EVENT_SLA_ASSIGNED: "SLA Assigned",
    EVENT_SLA_BREACHED: "SLA Breached",
    EVENT_SLA_UPDATED: "SLA Updated",
}


class TimelineService:
    """Service layer for recording and querying timeline events."""

    # ── Record ────────────────────────────────────────────────────────

    async def record_event(
        self,
        db: AsyncSession,
        *,
        incident_id: str,
        actor_id: str | None = None,
        event_type: str,
        title: str,
        description: str | None = None,
        metadata: dict | None = None,
    ) -> TimelineEventResponse:
        """Record a new timeline event.

        Validates the incident exists before recording. Broadcasts the
        event via WebSocket for real-time updates.
        """
        # Validate incident exists
        stmt = select(Incident).where(Incident.id == incident_id)
        result = await db.execute(stmt)
        if not result.scalar_one_or_none():
            raise ValueError(f"Incident {incident_id} not found")

        event = TimelineEvent(
            incident_id=incident_id,
            actor_id=actor_id,
            event_type=event_type,
            title=title,
            description=description,
            event_metadata=metadata,
        )
        db.add(event)
        await db.flush()
        await db.refresh(event)

        # Load actor display name if available
        actor_display_name = None
        if actor_id:
            actor_stmt = select(User).where(User.id == actor_id)
            actor_result = await db.execute(actor_stmt)
            actor = actor_result.scalar_one_or_none()
            if actor:
                actor_display_name = actor.display_name

        # ── WebSocket broadcast ──────────────────────────────────────
        try:
            await manager.broadcast({
                "event": "timeline.event.created",
                "timeline_event": {
                    "id": event.id,
                    "incident_id": incident_id,
                    "actor_id": actor_id,
                    "actor_display_name": actor_display_name,
                    "event_type": event_type,
                    "title": title,
                    "description": description,
                    "metadata": metadata,
                    "created_at": event.created_at.isoformat()
                    if event.created_at
                    else None,
                },
            })
        except Exception:
            logger.exception("WebSocket broadcast failed for timeline.event.created")

        # ── Activity feed broadcast ────────────────────────────────────
        try:
            from services.activity import ActivityService
            from schemas.activity import ActivityItem as ActivityItemSchema
            activity_item = ActivityItemSchema(
                id=event.id,
                incident_id=incident_id,
                source_type="timeline_event",
                source_id=event.id,
                event_type=event_type,
                title=title,
                description=description,
                actor_id=actor_id,
                actor_display_name=actor_display_name,
                metadata=metadata,
                created_at=event.created_at,
            )
            await ActivityService.broadcast_activity(incident_id, activity_item)
        except Exception:
            logger.exception("Failed to broadcast activity.created for timeline event")

        return _event_to_response(event, actor_display_name)

    # ── List ──────────────────────────────────────────────────────────

    async def list_events(
        self,
        db: AsyncSession,
        *,
        incident_id: str,
        event_types: list[str] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[TimelineEventResponse], int]:
        """List timeline events for an incident, newest first.

        Supports optional filtering by event type(s) and pagination.
        """
        # Validate incident exists
        stmt = select(Incident).where(Incident.id == incident_id)
        result = await db.execute(stmt)
        if not result.scalar_one_or_none():
            raise ValueError(f"Incident {incident_id} not found")

        # Build base query
        query = select(TimelineEvent).where(
            TimelineEvent.incident_id == incident_id,
        )

        # Apply event type filter if provided
        if event_types and len(event_types) > 0:
            query = query.where(TimelineEvent.event_type.in_(event_types))

        # Count total
        count_stmt = select(func.count()).select_from(query.subquery())
        count_result = await db.execute(count_stmt)
        total = count_result.scalar() or 0

        # Fetch page with actor join
        fetch_query = (
            query
            .options(joinedload(TimelineEvent.actor))
            .order_by(TimelineEvent.created_at.desc(), TimelineEvent.id.desc())
            .offset(offset)
            .limit(limit)
        )
        fetch_result = await db.execute(fetch_query)
        events = list(fetch_result.unique().scalars().all())

        items = [
            _event_to_response(
                e,
                e.actor.display_name if e.actor else None,
            )
            for e in events
        ]

        return items, total


def _event_to_response(
    event: TimelineEvent,
    actor_display_name: str | None = None,
) -> TimelineEventResponse:
    """Convert a TimelineEvent ORM object to a TimelineEventResponse schema."""
    return TimelineEventResponse(
        id=event.id,
        incident_id=event.incident_id,
        actor_id=event.actor_id,
        actor_display_name=actor_display_name,
        event_type=event.event_type,
        title=event.title,
        description=event.description,
        metadata=event.event_metadata,
        created_at=event.created_at,
    )
