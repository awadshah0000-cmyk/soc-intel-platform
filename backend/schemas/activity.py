"""Pydantic schemas for the unified Case Activity Feed.

Aggregates timeline events, comments, and attachments into a single
chronological feed with cursor-based pagination and type filtering.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ActivityItem(BaseModel):
    """A single entry in the unified activity feed.

    Normalizes events from timeline_events, comments, and attachments
    into a common shape with a ``source_type`` discriminator.
    """

    id: str
    incident_id: str
    source_type: str = Field(
        description="Discriminator: 'timeline_event' | 'comment' | 'attachment'"
    )
    source_id: str = Field(description="Original entity ID")
    event_type: str = Field(description="Original event type string")
    title: str
    description: str | None = None
    actor_id: str | None = None
    actor_display_name: str | None = None
    metadata: dict | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ActivityCursorResponse(BaseModel):
    """Cursor-paginated response for the activity feed.

    Returns ``items`` (the current page), a ``cursor`` for the next page
    (or ``None`` if exhausted), and the total count for reference.
    """

    items: list[ActivityItem]
    cursor: str | None = Field(
        description="Opaque cursor for the next page (null = no more results)"
    )
    total: int = Field(description="Total matching items (approximate)")
    limit: int
    source_types: list[str] | None = None
