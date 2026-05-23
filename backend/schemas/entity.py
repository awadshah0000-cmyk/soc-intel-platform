"""Pydantic schemas for Entity requests and responses."""

from datetime import datetime

from pydantic import BaseModel


class EntityResponse(BaseModel):
    """Public representation of an entity."""

    id: str
    value: str
    entity_type: str
    first_seen: datetime
    last_seen: datetime
    tags: dict | None = None

    model_config = {"from_attributes": True}


class EntitySearchResult(BaseModel):
    """Paginated search result wrapper."""

    items: list[EntityResponse]
    total: int
    limit: int
    offset: int


class EntityProfile(EntityResponse):
    """Full entity profile including linked alerts and incidents."""

    alerts: list[dict] = []
    incidents: list[dict] = []
    alert_count: int = 0
    incident_count: int = 0


class EntityTimelineResponse(BaseModel):
    """Paginated timeline of alerts involving an entity."""

    items: list[dict]
    total: int
    limit: int
    offset: int
