"""Pydantic schemas for SLA policies and breaches."""

from datetime import datetime

from pydantic import BaseModel, Field


# ── SLA Policy schemas ────────────────────────────────────────────────


class SLAPolicyCreate(BaseModel):
    """Payload for creating an SLA policy."""

    name: str = Field(..., max_length=100)
    severity_level: str = Field(
        ..., pattern=r"^(low|medium|high|critical)$",
        description="Severity level this policy applies to",
    )
    response_time_minutes: int = Field(..., gt=0, description="Target response time in minutes")
    resolution_time_minutes: int = Field(..., gt=0, description="Target resolution time in minutes")
    is_active: bool = Field(default=True)


class SLAPolicyUpdate(BaseModel):
    """Payload for updating an SLA policy."""

    name: str | None = Field(None, max_length=100)
    response_time_minutes: int | None = Field(None, gt=0)
    resolution_time_minutes: int | None = Field(None, gt=0)
    is_active: bool | None = None


class SLAPolicyResponse(BaseModel):
    """Public representation of an SLA policy."""

    id: str
    name: str
    severity_level: str
    response_time_minutes: int
    resolution_time_minutes: int
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class SLAPolicyListResponse(BaseModel):
    """Paginated list of SLA policies."""

    items: list[SLAPolicyResponse]
    total: int


# ── SLA Breach schemas ───────────────────────────────────────────────


class SLABreachResponse(BaseModel):
    """Public representation of an SLA breach."""

    id: str
    incident_id: str
    sla_policy_id: str
    breach_type: str
    breached_at: datetime
    severity_snapshot: str

    model_config = {"from_attributes": True}


class SLABreachListResponse(BaseModel):
    """Paginated list of SLA breaches."""

    items: list[SLABreachResponse]
    total: int


# ── Incident SLA status schemas ──────────────────────────────────────


class IncidentSLAStatus(BaseModel):
    """SLA status for a single incident."""

    incident_id: str
    sla_policy_id: str | None = None
    sla_policy_name: str | None = None
    severity_level: str | None = None
    response_time_minutes: int | None = None
    resolution_time_minutes: int | None = None
    deadline_response: datetime | None = None
    deadline_resolution: datetime | None = None
    first_response_at: datetime | None = None
    resolution_at: datetime | None = None
    breached: bool = False
    breaches: list[SLABreachResponse] = []
    response_remaining_seconds: int | None = Field(
        None, description="Seconds remaining until response SLA deadline (-1 if breached, null if no policy)"
    )
    resolution_remaining_seconds: int | None = Field(
        None, description="Seconds remaining until resolution SLA deadline (-1 if breached, null if no policy)"
    )
    response_status: str = Field(
        default="no_policy",
        description="ok | warning | breached | achieved | no_policy",
    )
    resolution_status: str = Field(
        default="no_policy",
        description="ok | warning | breached | achieved | no_policy",
    )
