"""Pydantic schemas for Notification requests and responses."""

from datetime import datetime

from pydantic import BaseModel, Field


class NotificationResponse(BaseModel):
    """Public representation of a notification."""

    id: str
    user_id: str
    type: str
    title: str
    message: str
    related_incident_id: str | None = None
    related_comment_id: str | None = None
    is_read: bool = False
    created_at: datetime | None = None
    read_at: datetime | None = None

    model_config = {"from_attributes": True}


class NotificationListResponse(BaseModel):
    """Paginated list of notifications."""

    items: list[NotificationResponse]
    total: int
    unread_count: int
    limit: int
    offset: int


class UnreadCountResponse(BaseModel):
    """Unread notification count."""

    count: int
