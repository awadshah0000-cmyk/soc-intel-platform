"""Notification service — Slack, Email, and generic webhook integrations."""

from services.notification.service import (
    NotificationService,
    get_notification_service,
    init_notification_service,
)

__all__ = [
    "NotificationService",
    "get_notification_service",
    "init_notification_service",
]
