"""CommentService — CRUD operations for incident comments.

Handles:
* Create / Read / Update / Soft-delete
* Authorization (author-only or admin)
* Audit logging via AuditService
* WebSocket broadcast for real-time updates
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from models.comment import Comment
from models.incident import Incident
from models.user import User
from schemas.comment import CommentCreate, CommentResponse, CommentUpdate
from services.audit.service import AuditService
from services.sla.service import SLAService
from services.timeline import TimelineService
from services.websocket.manager import manager

logger = logging.getLogger(__name__)


class CommentService:
    """Service layer for comment CRUD with audit and broadcast."""

    def __init__(self, audit_service: AuditService | None = None) -> None:
        self._audit = audit_service

    # ── Create ─────────────────────────────────────────────────────────

    async def create_comment(
        self,
        db: AsyncSession,
        *,
        incident_id: str,
        author: User,
        payload: CommentCreate,
    ) -> CommentResponse:
        """Create a new comment on an incident.

        Validates incident existence and optionally links to a parent
        comment for threaded replies.
        """
        # Validate incident exists
        stmt = select(Incident).where(Incident.id == incident_id)
        result = await db.execute(stmt)
        incident = result.scalar_one_or_none()
        if not incident:
            raise ValueError(f"Incident {incident_id} not found")

        # If this is a reply, validate parent comment exists
        if payload.parent_comment_id:
            parent_stmt = select(Comment).where(
                Comment.id == payload.parent_comment_id,
                Comment.incident_id == incident_id,
                Comment.deleted_at.is_(None),
            )
            parent_result = await db.execute(parent_stmt)
            if not parent_result.scalar_one_or_none():
                raise ValueError(f"Parent comment {payload.parent_comment_id} not found")

        comment = Comment(
            incident_id=incident_id,
            author_id=author.id,
            content=payload.content,
            parent_comment_id=payload.parent_comment_id,
        )
        db.add(comment)
        await db.flush()
        await db.refresh(comment)

        # ── Audit log ────────────────────────────────────────────────
        if self._audit:
            await self._audit.log(
                db,
                action="comment.created",
                target_type="comment",
                target_id=comment.id,
                new_value={
                    "incident_id": incident_id,
                    "content_preview": payload.content[:200],
                    "parent_comment_id": payload.parent_comment_id,
                },
                actor_id=author.id,
                actor_email=author.email,
                success=True,
            )

        # ── Mention notifications ───────────────────────────────────
        try:
            from services.notifications import NotificationService
            notif_service = NotificationService(audit_service=self._audit)
            await notif_service.notify_mentions(
                db,
                content=payload.content,
                actor=author,
                incident_id=incident_id,
                comment_id=comment.id,
            )
        except Exception:
            logger.exception("Failed to process @mentions for comment")

        # ── Record first response (SLA tracking) ────────────────────
        try:
            sla_service = SLAService()
            await sla_service.record_first_response(db, incident_id=incident_id)
            await db.flush()
        except Exception:
            logger.exception("Failed to record first response for SLA")

        # ── Timeline: record comment.created ─────────────────────────
        timeline = TimelineService()
        try:
            await timeline.record_event(
                db,
                incident_id=incident_id,
                actor_id=author.id,
                event_type="comment.created",
                title=f"Comment by {author.display_name or author.email}",
                description=payload.content[:500],
                metadata={
                    "comment_id": comment.id,
                    "parent_comment_id": payload.parent_comment_id,
                    "is_reply": payload.parent_comment_id is not None,
                },
            )
        except Exception:
            logger.exception("Failed to record timeline event for comment.created")

        # ── WebSocket broadcast ──────────────────────────────────────
        try:
            await manager.broadcast({
                "event": "comment.created",
                "comment_id": comment.id,
                "incident_id": incident_id,
                "author_id": author.id,
                "author_display_name": author.display_name,
                "parent_comment_id": payload.parent_comment_id,
                "content_preview": payload.content[:200],
                "created_at": comment.created_at.isoformat() if comment.created_at else None,
            })
        except Exception:
            logger.exception("WebSocket broadcast failed for comment.created")

        # ── Activity feed broadcast ────────────────────────────────────
        try:
            from services.activity import ActivityService
            from schemas.activity import ActivityItem as ActivityItemSchema
            activity_item = ActivityItemSchema(
                id=comment.id,
                incident_id=incident_id,
                source_type="comment",
                source_id=comment.id,
                event_type="comment.created",
                title=f"Comment by {author.display_name or author.email}",
                description=payload.content[:500],
                actor_id=author.id,
                actor_display_name=author.display_name,
                created_at=comment.created_at,
            )
            await ActivityService.broadcast_activity(incident_id, activity_item)
        except Exception:
            logger.exception("Failed to broadcast activity.created for comment")

        return _comment_to_response(comment, author)

    # ── Read ───────────────────────────────────────────────────────────

    async def list_comments(
        self,
        db: AsyncSession,
        *,
        incident_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[CommentResponse], int]:
        """List non-deleted comments for an incident, newest first."""
        # Validate incident
        stmt = select(Incident).where(Incident.id == incident_id)
        result = await db.execute(stmt)
        if not result.scalar_one_or_none():
            raise ValueError(f"Incident {incident_id} not found")

        # Count total (non-deleted)
        count_stmt = select(func.count(Comment.id)).where(
            Comment.incident_id == incident_id,
            Comment.deleted_at.is_(None),
        )
        count_result = await db.execute(count_stmt)
        total = count_result.scalar() or 0

        # Fetch page with author join
        query = (
            select(Comment)
            .options(joinedload(Comment.author))
            .where(
                Comment.incident_id == incident_id,
                Comment.deleted_at.is_(None),
            )
            .order_by(Comment.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        query_result = await db.execute(query)
        comments = list(query_result.unique().scalars().all())

        items = []
        for comment in comments:
            author = comment.author
            reply_count = await self._count_replies(db, comment.id)
            items.append(_comment_to_response(comment, author, reply_count=reply_count))

        return items, total

    async def get_comment(
        self,
        db: AsyncSession,
        *,
        comment_id: str,
    ) -> CommentResponse | None:
        """Get a single comment by ID (non-deleted only)."""
        stmt = (
            select(Comment)
            .options(joinedload(Comment.author))
            .where(Comment.id == comment_id, Comment.deleted_at.is_(None))
        )
        result = await db.execute(stmt)
        comment = result.unique().scalar_one_or_none()
        if not comment:
            return None
        reply_count = await self._count_replies(db, comment.id)
        return _comment_to_response(comment, comment.author, reply_count=reply_count)

    # ── Update ─────────────────────────────────────────────────────────

    async def update_comment(
        self,
        db: AsyncSession,
        *,
        comment_id: str,
        current_user: User,
        payload: CommentUpdate,
    ) -> CommentResponse:
        """Update a comment's content.

        Only the original author or an admin may edit.
        """
        stmt = (
            select(Comment)
            .options(joinedload(Comment.author))
            .where(Comment.id == comment_id, Comment.deleted_at.is_(None))
        )
        result = await db.execute(stmt)
        comment = result.unique().scalar_one_or_none()
        if not comment:
            raise ValueError(f"Comment {comment_id} not found")

        # Authorization check
        if comment.author_id != current_user.id and current_user.role != "admin":
            raise PermissionError("Only the author or an admin may edit this comment")

        old_content = comment.content
        comment.content = payload.content
        await db.flush()
        await db.refresh(comment)

        # ── Audit log ────────────────────────────────────────────────
        if self._audit:
            await self._audit.log(
                db,
                action="comment.updated",
                target_type="comment",
                target_id=comment.id,
                old_value={"content_preview": old_content[:200]},
                new_value={"content_preview": payload.content[:200]},
                actor_id=current_user.id,
                actor_email=current_user.email,
                success=True,
            )

        # ── Timeline: record comment.edited ──────────────────────────
        timeline = TimelineService()
        try:
            await timeline.record_event(
                db,
                incident_id=comment.incident_id,
                actor_id=current_user.id,
                event_type="comment.edited",
                title="Comment edited",
                description=payload.content[:500],
                metadata={
                    "comment_id": comment.id,
                    "previous_content_preview": old_content[:200],
                },
            )
        except Exception:
            logger.exception("Failed to record timeline event for comment.edited")

        # ── WebSocket broadcast ──────────────────────────────────────
        try:
            await manager.broadcast({
                "event": "comment.updated",
                "comment_id": comment.id,
                "incident_id": comment.incident_id,
                "author_id": comment.author_id,
                "content_preview": payload.content[:200],
                "updated_at": comment.updated_at.isoformat() if comment.updated_at else None,
            })
        except Exception:
            logger.exception("WebSocket broadcast failed for comment.updated")

        reply_count = await self._count_replies(db, comment.id)
        return _comment_to_response(comment, comment.author, reply_count=reply_count)

    # ── Delete (soft) ──────────────────────────────────────────────────

    async def delete_comment(
        self,
        db: AsyncSession,
        *,
        comment_id: str,
        current_user: User,
    ) -> None:
        """Soft-delete a comment.

        Only the original author or an admin may delete.
        The content is replaced with a placeholder to preserve thread integrity.
        """
        stmt = select(Comment).where(
            Comment.id == comment_id,
            Comment.deleted_at.is_(None),
        )
        result = await db.execute(stmt)
        comment = result.scalar_one_or_none()
        if not comment:
            raise ValueError(f"Comment {comment_id} not found or already deleted")

        # Authorization check
        if comment.author_id != current_user.id and current_user.role != "admin":
            raise PermissionError("Only the author or an admin may delete this comment")

        now = datetime.now(timezone.utc)
        comment.deleted_at = now
        comment.content = "[deleted]"
        await db.flush()

        # ── Audit log ────────────────────────────────────────────────
        if self._audit:
            await self._audit.log(
                db,
                action="comment.deleted",
                target_type="comment",
                target_id=comment.id,
                old_value={"author_id": comment.author_id},
                actor_id=current_user.id,
                actor_email=current_user.email,
                success=True,
            )

        # ── WebSocket broadcast ──────────────────────────────────────
        try:
            await manager.broadcast({
                "event": "comment.deleted",
                "comment_id": comment.id,
                "incident_id": comment.incident_id,
                "author_id": comment.author_id,
            })
        except Exception:
            logger.exception("WebSocket broadcast failed for comment.deleted")

    # ── Helpers ────────────────────────────────────────────────────────

    async def _count_replies(self, db: AsyncSession, comment_id: str) -> int:
        """Count non-deleted replies to a comment."""
        stmt = select(func.count(Comment.id)).where(
            Comment.parent_comment_id == comment_id,
            Comment.deleted_at.is_(None),
        )
        result = await db.execute(stmt)
        return result.scalar() or 0


def _comment_to_response(
    comment: Comment,
    author: User | None = None,
    reply_count: int = 0,
) -> CommentResponse:
    """Convert a Comment ORM object to a CommentResponse schema."""
    return CommentResponse(
        id=comment.id,
        incident_id=comment.incident_id,
        author_id=comment.author_id,
        author_display_name=author.display_name if author else None,
        content=comment.content,
        parent_comment_id=comment.parent_comment_id,
        is_deleted=comment.deleted_at is not None,
        reply_count=reply_count,
        created_at=comment.created_at,
        updated_at=comment.updated_at,
    )
