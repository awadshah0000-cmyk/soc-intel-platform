"""Pydantic schemas for Decision requests and responses."""

from datetime import datetime

from pydantic import BaseModel, Field


class DecisionCreate(BaseModel):
    """Payload for recording an analyst decision."""

    action: str = Field(..., pattern=r"^(escalate|dismiss|investigate)$")
    analyst_id: str = Field(..., max_length=100)
    reason: str | None = None


class DecisionResponse(BaseModel):
    """Public representation of a decision (immutable)."""

    id: str
    alert_id: str | None = None
    incident_id: str | None = None
    action: str
    analyst_id: str
    reason: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
