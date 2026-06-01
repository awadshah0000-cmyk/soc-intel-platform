"""Pydantic schemas for escalation rules and events."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


# ── Escalation Rule schemas ──────────────────────────────────────────


class EscalationRuleCreate(BaseModel):
    """Payload for creating an escalation rule."""

    name: str = Field(..., max_length=100)
    description: str | None = None
    severity_level: str = Field(
        default="*",
        pattern=r"^(low|medium|high|critical|\*)$",
        description="Severity level this rule applies to (* for all)",
    )
    trigger_type: str = Field(
        ..., pattern=r"^(sla_breach|time_based|status_based)$",
    )
    trigger_threshold_minutes: int | None = Field(
        None, gt=0, description="Idle time threshold (time_based only)",
    )
    escalation_level: int = Field(
        default=1, ge=1, le=2,
        description="1=analyst→manager, 2=manager→admin",
    )
    target_role: str = Field(
        ..., pattern=r"^(analyst|manager|admin)$",
    )
    is_active: bool = Field(default=True)


class EscalationRuleUpdate(BaseModel):
    """Payload for updating an escalation rule."""

    name: str | None = Field(None, max_length=100)
    description: str | None = None
    severity_level: str | None = Field(
        None, pattern=r"^(low|medium|high|critical|\*)$",
    )
    trigger_type: str | None = Field(
        None, pattern=r"^(sla_breach|time_based|status_based)$",
    )
    trigger_threshold_minutes: int | None = Field(None, gt=0)
    escalation_level: int | None = Field(None, ge=1, le=2)
    target_role: str | None = Field(None, pattern=r"^(analyst|manager|admin)$")
    is_active: bool | None = None


class EscalationRuleResponse(BaseModel):
    """Public representation of an escalation rule."""

    id: str
    name: str
    description: str | None = None
    severity_level: str
    trigger_type: str
    trigger_threshold_minutes: int | None = None
    escalation_level: int
    target_role: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class EscalationRuleListResponse(BaseModel):
    """Paginated list of escalation rules."""

    items: list[EscalationRuleResponse]
    total: int


# ── Escalation Event schemas ─────────────────────────────────────────


class EscalationEventResponse(BaseModel):
    """Public representation of an escalation event."""

    id: str
    incident_id: str
    rule_id: str | None = None
    triggered_at: datetime
    escalated_from_role: str | None = None
    escalated_to_role: str
    escalated_to_user_id: str | None = None
    reason: str | None = None
    escalation_level: int

    model_config = {"from_attributes": True}


class EscalationEventListResponse(BaseModel):
    """Paginated list of escalation events."""

    items: list[EscalationEventResponse]
    total: int


# ── Incident escalation status ────────────────────────────────────────


class IncidentEscalationStatus(BaseModel):
    """Escalation status for a single incident."""

    incident_id: str
    escalation_level: int
    current_events: list[EscalationEventResponse] = []
    escalated_to_role: str | None = None
    escalated_to_user_id: str | None = None
    escalated_at: datetime | None = None
