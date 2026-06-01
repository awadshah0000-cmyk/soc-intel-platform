"""Pydantic schemas for Incident requests and responses."""

from datetime import datetime

from pydantic import BaseModel, Field


class IncidentCreate(BaseModel):
    """Payload for creating an incident (typically automated)."""

    title: str = Field(..., max_length=500)
    description: str | None = None
    severity: str = Field(default="medium", pattern=r"^(low|medium|high|critical)$")


class IncidentResponse(BaseModel):
    """Public representation of an incident."""

    id: str
    title: str
    description: str | None = None
    status: str
    severity: str
    confidence_score: float | None = 0.0
    alert_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class IncidentQueueItem(BaseModel):
    """Summary of an incident for the analyst triage queue."""

    id: str
    title: str
    description: str | None = None
    status: str
    severity: str
    confidence_score: float = 0.0
    alert_count: int = 0
    entity_count: int = 0
    top_severity: str | None = None
    last_decision: dict | None = None
    latest_alert_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class IncidentQueueResponse(BaseModel):
    """Paginated response for the incident triage queue."""

    items: list[IncidentQueueItem]
    total: int
    limit: int
    offset: int


class IncidentDetail(IncidentResponse):
    """Full incident detail including related alerts, entities, and decisions."""

    tags: dict | None = None
    alerts: list[dict] = []
    entities: list[dict] = []
    summaries: list[dict] = []
    decisions: list[dict] = []
    assigned_to: dict | None = None
    assigned_at: datetime | None = None
    triage_score: float | None = None
    triage_level: str | None = None
