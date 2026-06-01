"""ActivityService — unified chronological activity feed for incident investigations.

Aggregates timeline events, comments, and attachments into a single
reverse-chronological feed using a SQL UNION ALL approach.  No new
table is needed — the feed is a live query across existing tables.

Supports:
* Cursor-based pagination (cursor = ``{created_at_iso}::{id}``)
* Filtering by source type (timeline_event, comment, attachment)
* WebSocket broadcast for real-time feed updates
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from sqlalchemy import Text, select, text, func
from sqlalchemy.ext.asyncio import AsyncSession

from schemas.activity import ActivityItem

logger = logging.getLogger(__name__)

# ── Source type constants ─────────────────────────────────────────────

SOURCE_TIMELINE = "timeline_event"
SOURCE_COMMENT = "comment"
SOURCE_ATTACHMENT = "attachment"

ALL_SOURCES = [SOURCE_TIMELINE, SOURCE_COMMENT, SOURCE_ATTACHMENT]


class ActivityService:
    """Service layer for the unified case activity feed.

    Uses a raw UNION ALL query that normalises records from
    ``timeline_events``, ``comments``, and ``attachments`` into a
    common shape.  This avoids data duplication and keeps the feed
    automatically consistent with the source tables.
    """

    # ── Public API ────────────────────────────────────────────────────

    async def list_activity(
        self,
        db: AsyncSession,
        *,
        incident_id: str,
        source_types: list[str] | None = None,
        cursor: str | None = None,
        limit: int = 30,
    ) -> tuple[list[ActivityItem], str | None, int]:
        """List activity items for an incident, newest first.

        Args:
            db: Database session.
            incident_id: Target incident ID.
            source_types: Optional filter — only include these source types.
            cursor: Opaque cursor for cursor-based pagination.
            limit: Max items to return (max 100).

        Returns:
            ``(items, next_cursor, total)`` where ``next_cursor`` is
            ``None`` when all results have been returned.
        """
        if not source_types:
            source_types = ALL_SOURCES

        limit = min(limit, 100)

        total = await self._count_activity(db, incident_id, source_types)
        items = await self._query_activity(
            db, incident_id, source_types, cursor, limit + 1,
        )

        # Determine next cursor (fetch limit+1 to detect if more)
        has_more = len(items) > limit
        if has_more:
            items = items[:limit]
            last = items[-1]
            next_cursor = self._make_cursor(last.created_at, last.id)
        else:
            next_cursor = None

        return items, next_cursor, total

    # ── WebSocket broadcast helper ────────────────────────────────────

    @staticmethod
    async def broadcast_activity(
        incident_id: str,
        item: ActivityItem,
    ) -> None:
        """Broadcast a new activity item via WebSocket.

        Call this from services (comments, attachments, timeline)
        after creating a record so that connected clients receive
        the item in real time.
        """
        try:
            from services.websocket.manager import manager
            await manager.broadcast({
                "event": "activity.created",
                "incident_id": incident_id,
                "activity": item.model_dump(mode="json"),
            })
        except Exception:
            logger.exception("WebSocket broadcast failed for activity.created")

    # ── Internal: query builder ───────────────────────────────────────

    async def _query_activity(
        self,
        db: AsyncSession,
        incident_id: str,
        source_types: list[str],
        cursor: str | None,
        fetch_limit: int,
    ) -> list[ActivityItem]:
        """Execute the UNION ALL query and return raw results."""
        cursor_ts, cursor_id = self._parse_cursor(cursor)

        # Build the UNION ALL sub-queries for each requested source
        union_parts: list[str] = []
        params: dict[str, object] = {
            "incident_id": incident_id,
            "fetch_limit": fetch_limit,
        }

        if SOURCE_TIMELINE in source_types:
            union_parts.append(f"""
                SELECT
                    te.id AS id,
                    te.incident_id AS incident_id,
                    '{SOURCE_TIMELINE}' AS source_type,
                    te.id AS source_id,
                    te.event_type AS event_type,
                    te.title AS title,
                    COALESCE(te.description, '') AS description,
                    te.actor_id AS actor_id,
                    COALESCE(u.display_name, '') AS actor_display_name,
                    COALESCE(te.metadata, '{{}}') AS metadata_json,
                    te.created_at AS created_at
                FROM timeline_events te
                LEFT JOIN users u ON u.id = te.actor_id
                WHERE te.incident_id = :incident_id
            """)

        if SOURCE_COMMENT in source_types:
            union_parts.append(f"""
                SELECT
                    c.id AS id,
                    c.incident_id AS incident_id,
                    '{SOURCE_COMMENT}' AS source_type,
                    c.id AS source_id,
                    'comment.created' AS event_type,
                    'Comment by ' || COALESCE(u.display_name, '') AS title,
                    c.content AS description,
                    c.author_id AS actor_id,
                    COALESCE(u.display_name, '') AS actor_display_name,
                    '{{}}' AS metadata_json,
                    c.created_at AS created_at
                FROM comments c
                LEFT JOIN users u ON u.id = c.author_id
                WHERE c.incident_id = :incident_id
                  AND c.deleted_at IS NULL
            """)

        if SOURCE_ATTACHMENT in source_types:
            union_parts.append(f"""
                SELECT
                    a.id AS id,
                    a.incident_id AS incident_id,
                    '{SOURCE_ATTACHMENT}' AS source_type,
                    a.id AS source_id,
                    'attachment.uploaded' AS event_type,
                    'Attachment: ' || a.filename AS title,
                    a.content_type || ' (' || CAST(a.file_size AS TEXT) || ' bytes)' AS description,
                    a.uploaded_by AS actor_id,
                    COALESCE(u.display_name, '') AS actor_display_name,
                    '{{}}' AS metadata_json,
                    a.created_at AS created_at
                FROM attachments a
                LEFT JOIN users u ON u.id = a.uploaded_by
                WHERE a.incident_id = :incident_id
                  AND a.deleted_at IS NULL
            """)

        if not union_parts:
            return []

        union_sql = " UNION ALL ".join(union_parts)

        # Apply cursor-based pagination
        where_clause = ""
        if cursor_ts is not None and cursor_id is not None:
            params["cursor_ts"] = cursor_ts
            params["cursor_id"] = cursor_id
            where_clause = (
                "WHERE (created_at < :cursor_ts "
                "OR (created_at = :cursor_ts AND id < :cursor_id))"
            )

        full_sql = f"""
            SELECT * FROM (
                {union_sql}
            ) AS activity
            {where_clause}
            ORDER BY created_at DESC, id DESC
            LIMIT :fetch_limit
        """

        result = await db.execute(text(full_sql), params)
        rows = result.fetchall()

        items: list[ActivityItem] = []
        for row in rows:
            metadata: dict = {}
            raw = row._mapping.get("metadata_json")
            if raw and raw != "{}":
                try:
                    metadata = json.loads(raw) if isinstance(raw, str) else (raw or {})
                except (json.JSONDecodeError, TypeError):
                    metadata = {}

            created_at = row._mapping.get("created_at")
            if isinstance(created_at, str):
                try:
                    created_at = datetime.fromisoformat(created_at)
                except ValueError:
                    created_at = datetime.now(timezone.utc)

            items.append(ActivityItem(
                id=row._mapping["id"],
                incident_id=row._mapping["incident_id"],
                source_type=row._mapping["source_type"],
                source_id=row._mapping["source_id"],
                event_type=row._mapping["event_type"],
                title=row._mapping["title"],
                description=row._mapping.get("description") or None,
                actor_id=row._mapping.get("actor_id") or None,
                actor_display_name=row._mapping.get("actor_display_name") or None,
                metadata=metadata or None,
                created_at=created_at,
            ))

        return items

    async def _count_activity(
        self,
        db: AsyncSession,
        incident_id: str,
        source_types: list[str],
    ) -> int:
        """Count total activity items matching the filters."""
        total = 0

        if SOURCE_TIMELINE in source_types:
            r = await db.execute(
                select(func.count()).select_from(
                    text("timeline_events")
                ).where(text("incident_id = :incident_id")),
                {"incident_id": incident_id},
            )
            total += r.scalar() or 0

        if SOURCE_COMMENT in source_types:
            r = await db.execute(
                select(func.count()).select_from(
                    text("comments")
                ).where(
                    text("incident_id = :incident_id AND deleted_at IS NULL")
                ),
                {"incident_id": incident_id},
            )
            total += r.scalar() or 0

        if SOURCE_ATTACHMENT in source_types:
            r = await db.execute(
                select(func.count()).select_from(
                    text("attachments")
                ).where(
                    text("incident_id = :incident_id AND deleted_at IS NULL")
                ),
                {"incident_id": incident_id},
            )
            total += r.scalar() or 0

        return total

    # ── Cursor helpers ────────────────────────────────────────────────

    @staticmethod
    def _make_cursor(created_at: datetime, entity_id: str) -> str:
        """Encode a cursor string from a datetime and ID."""
        ts = created_at.isoformat() if hasattr(created_at, "isoformat") else str(created_at)
        return f"{ts}::{entity_id}"

    @staticmethod
    def _parse_cursor(
        cursor: str | None,
    ) -> tuple[datetime | None, str | None]:
        """Decode a cursor into ``(created_at, id)``."""
        if not cursor:
            return None, None
        try:
            parts = cursor.split("::", 1)
            if len(parts) != 2:
                return None, None
            ts = datetime.fromisoformat(parts[0])
            return ts, parts[1]
        except (ValueError, TypeError):
            return None, None
