"""Pydantic schemas for TimelineEvent requests and responses."""

from datetime import datetime

from pydantic import BaseModel, Field


class TimelineEventResponse(BaseModel):
    """Public representation of a single timeline event."""

    id: str
    incident_id: str
    actor_id: str | None = None
    actor_display_name: str | None = None
    event_type: str
    title: str
    description: str | None = None
    metadata: dict | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class TimelineListResponse(BaseModel):
    """Paginated list of timeline events for an incident."""

    items: list[TimelineEventResponse]
    total: int
    limit: int
    offset: int
    event_types: list[str] | None = None


class TimelineRecordRequest(BaseModel):
    """Payload for manually recording a timeline event (admin/internal)."""

    event_type: str = Field(..., max_length=50, description="Machine-readable event type")
    title: str = Field(..., max_length=500, description="Short event title")
    description: str | None = Field(None, description="Optional event detail")
    metadata: dict | None = Field(None, description="Optional structured data")
