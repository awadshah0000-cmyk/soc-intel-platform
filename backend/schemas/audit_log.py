"""Pydantic schemas for AuditLog requests and responses."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class AuditLogEntry(BaseModel):
    """Single audit log entry returned by the API."""

    id: str
    actor_id: str | None = None
    actor_email: str | None = None
    action: str
    target_type: str | None = None
    target_id: str | None = None
    old_value: dict | None = None
    new_value: dict | None = None
    ip_address: str | None = None
    user_agent: str | None = None
    success: bool = True
    freeform_metadata: dict | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class AuditLogListResponse(BaseModel):
    """Paginated response for audit log queries."""

    items: list[AuditLogEntry]
    total: int
    limit: int
    offset: int


class AuditLogFilterParams(BaseModel):
    """Query parameters for filtering audit logs."""

    action: str | None = Field(None, description="Filter by action type")
    actor_id: str | None = Field(None, description="Filter by actor user ID")
    target_type: str | None = Field(None, description="Filter by target entity type")
    target_id: str | None = Field(None, description="Filter by target entity ID")
    success: bool | None = Field(None, description="Filter by success/failure")
    date_from: datetime | None = Field(None, description="Start date for range filter")
    date_to: datetime | None = Field(None, description="End date for range filter")
