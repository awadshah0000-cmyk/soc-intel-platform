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


class EntityProfile(EntityResponse):
    """Full entity profile including linked alerts and incidents."""

    alerts: list[dict] = []
    incident_count: int = 0
