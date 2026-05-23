"""Pydantic schemas for Alert requests and responses."""

from datetime import datetime

from pydantic import BaseModel, Field


class AlertCreate(BaseModel):
    """Payload for ingesting a new alert."""

    source: str = Field(..., max_length=100, description="Alert source (e.g. splunk, wazuh)")
    severity: str = Field(..., pattern=r"^(low|medium|high|critical)$")
    title: str | None = Field(None, max_length=500)
    description: str | None = None
    raw_data: dict | None = None


class AlertResponse(BaseModel):
    """Public representation of an alert (returned in list/queue views)."""

    id: str
    source: str
    severity: str
    title: str | None = None
    fingerprint: str | None = None
    status: str
    confidence_score: float | None = 0.0
    incident_id: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AlertDetail(AlertResponse):
    """Full alert detail including description, enrichments, IOC results."""

    description: str | None = None
    raw_data: dict | None = None
    enrichments: list[dict] = []
    ioc_results: list[dict] = []
    entities: list[dict] = []
