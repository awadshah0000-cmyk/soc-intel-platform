"""NotificationService — in-app notification CRUD, mention dispatch, and WebSocket broadcast.

This service manages **user-facing in-app notifications** (mention alerts,
assignment notices, etc.) as opposed to the external ``NotificationService``
in ``services.notification`` which handles Slack/Email/webhook dispatch.

Design:
* ``create_notification`` persists a notification and broadcasts via WebSocket.
* ``list_notifications`` returns paginated results for the current user.
* ``mark_read`` / ``mark_all_read`` toggle read status and broadcast updates.
* Mention dispatch is handled by ``notify_mentions`` which is called from the
  comment creation flow.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models.notification import Notification
from models.user import User
from schemas.notification import NotificationResponse
from services.audit.service import AuditService
from services.websocket.manager import manager
from services.notifications.mention import MentionParser

logger = logging.getLogger(__name__)


class NotificationService:
    """Service layer for in-app notifications with broadcast."""

    def __init__(self, audit_service: AuditService | None = None) -> None:
        self._audit = audit_service

    # ── Create ─────────────────────────────────────────────────────────

    async def create_notification(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        type: str,
        title: str,
        message: str,
        related_incident_id: str | None = None,
        related_comment_id: str | None = None,
    ) -> NotificationResponse:
        """Create a new in-app notification and broadcast via WebSocket.

        Args:
            db: Database session.
            user_id: Target user ID.
            type: Notification type (e.g. ``"mention"``, ``"assignment"``).
            title: Short notification title.
            message: Notification body text.
            related_incident_id: Optional incident ID for jump-to link.
            related_comment_id: Optional comment ID for jump-to link.

        Returns:
            The created ``NotificationResponse``.
        """
        notification = Notification(
            user_id=user_id,
            type=type,
            title=title,
            message=message,
            related_incident_id=related_incident_id,
            related_comment_id=related_comment_id,
        )
        db.add(notification)
        await db.flush()
        await db.refresh(notification)

        response = _notification_to_response(notification)

        # ── WebSocket broadcast ──────────────────────────────────────
        try:
            await manager.broadcast({
                "event": "notification.created",
                "notification": response.model_dump(mode="json"),
                "user_id": user_id,
            })
        except Exception:
            logger.exception("WebSocket broadcast failed for notification.created")

        # ── Audit log ────────────────────────────────────────────────
        if self._audit:
            try:
                await self._audit.log(
                    db,
                    action="notification.created",
                    target_type="notification",
                    target_id=notification.id,
                    new_value={
                        "type": type,
                        "user_id": user_id,
                        "title": title[:200],
                        "related_incident_id": related_incident_id,
                        "related_comment_id": related_comment_id,
                    },
                    actor_id=user_id,
                    success=True,
                )
            except Exception:
                logger.exception("Failed to log audit for notification.created")

        logger.info(
            "Notification created: type=%s user=%s incident=%s",
            type, user_id, related_incident_id,
        )
        return response

    # ── List ───────────────────────────────────────────────────────────

    async def list_notifications(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        limit: int = 50,
        offset: int = 0,
        unread_only: bool = False,
    ) -> tuple[list[NotificationResponse], int, int]:
        """List notifications for a user, newest first.

        Returns ``(items, total, unread_count)``.
        """
        # Base conditions
        conditions = [Notification.user_id == user_id]
        if unread_only:
            conditions.append(Notification.is_read.is_(False))

        # Count total
        count_stmt = select(func.count(Notification.id)).where(*conditions)
        count_result = await db.execute(count_stmt)
        total = count_result.scalar() or 0

        # Count unread (unfiltered)
        unread_stmt = select(func.count(Notification.id)).where(
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
        unread_result = await db.execute(unread_stmt)
        unread_count = unread_result.scalar() or 0

        # Fetch page
        query = (
            select(Notification)
            .where(*conditions)
            .order_by(Notification.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        query_result = await db.execute(query)
        notifications = list(query_result.scalars().all())

        items = [_notification_to_response(n) for n in notifications]
        return items, total, unread_count

    async def get_unread_count(
        self,
        db: AsyncSession,
        *,
        user_id: str,
    ) -> int:
        """Get the count of unread notifications for a user."""
        stmt = select(func.count(Notification.id)).where(
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
        result = await db.execute(stmt)
        return result.scalar() or 0

    # ── Mark as read ───────────────────────────────────────────────────

    async def mark_read(
        self,
        db: AsyncSession,
        *,
        notification_id: str,
        user_id: str,
    ) -> NotificationResponse | None:
        """Mark a single notification as read.

        Only the notification owner may mark it as read.
        Returns the updated notification or ``None`` if not found.
        """
        stmt = select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
        result = await db.execute(stmt)
        notification = result.scalar_one_or_none()

        if not notification:
            return None

        if not notification.is_read:
            notification.is_read = True
            notification.read_at = datetime.now(timezone.utc)
            await db.flush()
            await db.refresh(notification)

        response = _notification_to_response(notification)

        # ── WebSocket broadcast ──────────────────────────────────────
        try:
            await manager.broadcast({
                "event": "notification.read",
                "notification_id": notification_id,
                "user_id": user_id,
            })
        except Exception:
            logger.exception("WebSocket broadcast failed for notification.read")

        return response

    async def mark_all_read(
        self,
        db: AsyncSession,
        *,
        user_id: str,
    ) -> int:
        """Mark all of a user's notifications as read.

        Returns the number of notifications updated.
        """
        now = datetime.now(timezone.utc)
        stmt = (
            update(Notification)
            .where(
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
            .values(is_read=True, read_at=now)
        )
        result = await db.execute(stmt)
        updated = result.rowcount or 0
        await db.flush()

        if updated > 0:
            # ── WebSocket broadcast ──────────────────────────────────
            try:
                await manager.broadcast({
                    "event": "notification.read-all",
                    "user_id": user_id,
                })
            except Exception:
                logger.exception("WebSocket broadcast failed for notification.read-all")

            logger.info("Marked %d notifications as read for user %s", updated, user_id)

        return updated

    # ── Mention dispatch ───────────────────────────────────────────────

    async def notify_mentions(
        self,
        db: AsyncSession,
        *,
        content: str,
        actor: User,
        incident_id: str,
        comment_id: str,
    ) -> list[NotificationResponse]:
        """Parse @mentions from content and create notifications.

        Args:
            db: Database session.
            content: Comment text to scan for @mentions.
            actor: The user who wrote the comment (will not self-notify).
            incident_id: Related incident ID.
            comment_id: Related comment ID.

        Returns:
            List of created notification responses.
        """
        mentioned_users = await MentionParser.parse_and_resolve(db, content)
        created: list[NotificationResponse] = []

        for mentioned in mentioned_users:
            # Don't notify the author of their own mention
            if mentioned.id == actor.id:
                continue

            notification = await self.create_notification(
                db,
                user_id=mentioned.id,
                type="mention",
                title=f"You were mentioned by {actor.display_name or actor.email}",
                message=content[:500],
                related_incident_id=incident_id,
                related_comment_id=comment_id,
            )
            created.append(notification)

        return created


def _notification_to_response(notification: Notification) -> NotificationResponse:
    """Convert a Notification ORM object to a NotificationResponse schema."""
    return NotificationResponse(
        id=notification.id,
        user_id=notification.user_id,
        type=notification.type,
        title=notification.title,
        message=notification.message,
        related_incident_id=notification.related_incident_id,
        related_comment_id=notification.related_comment_id,
        is_read=notification.is_read,
        created_at=notification.created_at,
        read_at=notification.read_at,
    )
