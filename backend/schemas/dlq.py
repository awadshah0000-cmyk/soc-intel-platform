"""Pydantic schemas for Dead Letter Queue API."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class DLQEntryResponse(BaseModel):
    """DLQ entry as returned by the API."""

    id: str
    raw_payload: dict
    source: str
    error_message: str
    retry_count: int = 0
    resolved: bool = False
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class DLQListResponse(BaseModel):
    """Paginated DLQ entry list."""

    items: list[DLQEntryResponse]
    total: int
    limit: int
    offset: int


class DLQResolveResponse(BaseModel):
    """Response after resolving a DLQ entry."""

    id: str
    resolved: bool
    message: str
