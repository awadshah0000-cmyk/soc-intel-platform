"""In-app notification service — user-facing notifications for mentions, assignments, etc."""

from services.notifications.service import NotificationService
from services.notifications.mention import MentionParser

__all__ = [
    "NotificationService",
    "MentionParser",
]
