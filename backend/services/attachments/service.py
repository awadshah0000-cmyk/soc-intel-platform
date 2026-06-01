"""AttachmentService — CRUD operations for incident file attachments.

Handles:
* Upload / Read / Soft-delete
* SHA-256 hash verification at upload
* MIME type validation (by extension + magic bytes)
* Size limit enforcement
* Path traversal prevention for storage
* Secure file storage on disk
* Authorization (uploader-only or admin for delete)
* Audit logging via AuditService
* WebSocket broadcast for real-time updates
"""

from __future__ import annotations

import hashlib
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from core.config import settings
from models.attachment import Attachment
from models.incident import Incident
from models.user import User
from schemas.attachment import AttachmentResponse
from services.audit.service import AuditService
from services.timeline import TimelineService
from services.websocket.manager import manager

logger = logging.getLogger(__name__)

# ── Allowed MIME types (loaded from config) ───────────────────────────
ALLOWED_MIMES: set[str] = {
    m.strip() for m in settings.allowed_mime_types.split(",") if m.strip()
}

# ── Magic-bytes MIME overrides for stricter validation ────────────────
# Maps file extensions to expected MIME types.
EXTENSION_MIME_MAP: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".csv": "text/csv",
    ".json": "application/json",
}

# Minimal magic-byte signatures for safety checks
MAGIC_SIGNATURES: dict[str, bytes] = {
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
    "image/gif": b"GIF8",
    "application/pdf": b"%PDF",
}


class AttachmentService:
    """Service layer for attachment CRUD with audit and broadcast."""

    def __init__(self, audit_service: AuditService | None = None) -> None:
        self._audit = audit_service

    # ── Upload ─────────────────────────────────────────────────────────

    async def upload_attachment(
        self,
        db: AsyncSession,
        *,
        incident_id: str,
        uploader: User,
        filename: str,
        content_type: str,
        file_data: bytes,
    ) -> AttachmentResponse:
        """Upload a file as evidence on an incident.

        Validates:
        - Incident exists
        - File size within limits (from settings)
        - MIME type is allowed
        - File extension matches declared content type
        - No path traversal in filename

        Stores the file at ``{upload_dir}/{incident_id}/{uuid}_{sanitized_filename}``.
        """
        # Validate incident exists
        stmt = select(Incident).where(Incident.id == incident_id)
        result = await db.execute(stmt)
        if not result.scalar_one_or_none():
            raise ValueError(f"Incident {incident_id} not found")

        # Validate file size
        max_bytes = settings.max_upload_size_mb * 1024 * 1024
        if len(file_data) > max_bytes:
            raise ValueError(
                f"File exceeds maximum size of {settings.max_upload_size_mb} MB "
                f"(got {len(file_data) / 1024 / 1024:.1f} MB)"
            )

        # Validate MIME type against configured allowlist
        if content_type not in ALLOWED_MIMES:
            raise ValueError(
                f"Content type '{content_type}' is not allowed. "
                f"Allowed types: {', '.join(sorted(ALLOWED_MIMES))}"
            )

        # Validate file extension matches declared content type
        ext = Path(filename).suffix.lower()
        expected_mime = EXTENSION_MIME_MAP.get(ext)
        if expected_mime and expected_mime != content_type:
            raise ValueError(
                f"File extension '{ext}' does not match content type "
                f"'{content_type}' (expected '{expected_mime}')"
            )

        # Validate magic bytes for known types
        if content_type in MAGIC_SIGNATURES:
            expected_magic = MAGIC_SIGNATURES[content_type]
            if not file_data.startswith(expected_magic):
                raise ValueError(
                    f"File content does not match expected signature "
                    f"for '{content_type}' — possible MIME mismatch"
                )

        # Sanitize filename: prevent path traversal
        safe_filename = Path(filename).name
        if safe_filename != filename:
            raise ValueError("Filename contains path separators")

        # Compute SHA-256 hash
        sha256 = hashlib.sha256(file_data).hexdigest()

        # Build storage path
        upload_dir = Path(settings.upload_dir) / incident_id
        storage_filename = f"{uuid.uuid4().hex[:16]}_{safe_filename}"
        storage_path = upload_dir / storage_filename

        # Ensure upload directory exists
        storage_path.parent.mkdir(parents=True, exist_ok=True)

        # Write file to disk
        storage_path.write_bytes(file_data)

        # Create DB record
        attachment = Attachment(
            incident_id=incident_id,
            uploaded_by=uploader.id,
            filename=safe_filename,
            content_type=content_type,
            file_size=len(file_data),
            storage_path=str(storage_path),
            sha256_hash=sha256,
        )
        db.add(attachment)
        await db.flush()
        await db.refresh(attachment)

        # ── Audit log ────────────────────────────────────────────────
        if self._audit:
            await self._audit.log(
                db,
                action="attachment.uploaded",
                target_type="attachment",
                target_id=attachment.id,
                new_value={
                    "incident_id": incident_id,
                    "filename": safe_filename,
                    "content_type": content_type,
                    "file_size": len(file_data),
                    "sha256_hash": sha256,
                },
                actor_id=uploader.id,
                actor_email=uploader.email,
                success=True,
            )

        # ── Timeline: record attachment.uploaded ─────────────────────
        timeline = TimelineService()
        try:
            await timeline.record_event(
                db,
                incident_id=incident_id,
                actor_id=uploader.id,
                event_type="attachment.uploaded",
                title=f"Attachment uploaded: {safe_filename}",
                description=f"{safe_filename} ({content_type}, {len(file_data) / 1024:.1f} KB)",
                metadata={
                    "attachment_id": attachment.id,
                    "filename": safe_filename,
                    "content_type": content_type,
                    "file_size": len(file_data),
                    "sha256_hash": sha256,
                },
            )
        except Exception:
            logger.exception("Failed to record timeline event for attachment.uploaded")

        # ── WebSocket broadcast ──────────────────────────────────────
        try:
            await manager.broadcast({
                "event": "attachment.uploaded",
                "attachment_id": attachment.id,
                "incident_id": incident_id,
                "uploaded_by": uploader.id,
                "filename": safe_filename,
                "content_type": content_type,
                "file_size": len(file_data),
                "created_at": attachment.created_at.isoformat()
                if attachment.created_at
                else None,
            })
        except Exception:
            logger.exception("WebSocket broadcast failed for attachment.uploaded")

        # ── Activity feed broadcast ────────────────────────────────────
        try:
            from services.activity import ActivityService
            from schemas.activity import ActivityItem as ActivityItemSchema
            activity_item = ActivityItemSchema(
                id=attachment.id,
                incident_id=incident_id,
                source_type="attachment",
                source_id=attachment.id,
                event_type="attachment.uploaded",
                title=f"Attachment: {safe_filename}",
                description=f"{content_type} ({len(file_data)} bytes)",
                actor_id=uploader.id,
                actor_display_name=uploader.display_name,
                created_at=attachment.created_at,
            )
            await ActivityService.broadcast_activity(incident_id, activity_item)
        except Exception:
            logger.exception("Failed to broadcast activity.created for attachment")

        return _attachment_to_response(attachment, uploader)

    # ── List ───────────────────────────────────────────────────────────

    async def list_attachments(
        self,
        db: AsyncSession,
        *,
        incident_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AttachmentResponse], int]:
        """List non-deleted attachments for an incident, newest first."""
        # Validate incident exists
        stmt = select(Incident).where(Incident.id == incident_id)
        result = await db.execute(stmt)
        if not result.scalar_one_or_none():
            raise ValueError(f"Incident {incident_id} not found")

        # Count total (non-deleted)
        count_stmt = select(func.count(Attachment.id)).where(
            Attachment.incident_id == incident_id,
            Attachment.deleted_at.is_(None),
        )
        count_result = await db.execute(count_stmt)
        total = count_result.scalar() or 0

        # Fetch page with uploader join
        query = (
            select(Attachment)
            .options(joinedload(Attachment.uploader))
            .where(
                Attachment.incident_id == incident_id,
                Attachment.deleted_at.is_(None),
            )
            .order_by(Attachment.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        query_result = await db.execute(query)
        attachments = list(query_result.unique().scalars().all())

        items = [
            _attachment_to_response(a, a.uploader) for a in attachments
        ]

        return items, total

    async def get_attachment(
        self,
        db: AsyncSession,
        *,
        attachment_id: str,
    ) -> Attachment | None:
        """Get a single attachment ORM object by ID (non-deleted only).

        Returns the ORM object so the route can access ``storage_path``
        for file serving without an extra query.
        """
        stmt = (
            select(Attachment)
            .options(joinedload(Attachment.uploader))
            .options(joinedload(Attachment.incident))
            .where(Attachment.id == attachment_id, Attachment.deleted_at.is_(None))
        )
        result = await db.execute(stmt)
        attachment = result.unique().scalar_one_or_none()
        return attachment

    # ── Delete (soft) ──────────────────────────────────────────────────

    async def delete_attachment(
        self,
        db: AsyncSession,
        *,
        attachment_id: str,
        current_user: User,
    ) -> None:
        """Soft-delete an attachment.

        Only the original uploader or an admin may delete.
        The file remains on disk; only the DB record is tombstoned.
        """
        stmt = select(Attachment).where(
            Attachment.id == attachment_id,
            Attachment.deleted_at.is_(None),
        )
        result = await db.execute(stmt)
        attachment = result.scalar_one_or_none()
        if not attachment:
            raise ValueError(
                f"Attachment {attachment_id} not found or already deleted"
            )

        # Authorization check
        if (
            attachment.uploaded_by != current_user.id
            and current_user.role != "admin"
        ):
            raise PermissionError(
                "Only the uploader or an admin may delete this attachment"
            )

        now = datetime.now(timezone.utc)
        attachment.deleted_at = now
        await db.flush()

        # ── Audit log ────────────────────────────────────────────────
        if self._audit:
            await self._audit.log(
                db,
                action="attachment.deleted",
                target_type="attachment",
                target_id=attachment.id,
                old_value={
                    "incident_id": attachment.incident_id,
                    "filename": attachment.filename,
                },
                actor_id=current_user.id,
                actor_email=current_user.email,
                success=True,
            )

        # ── WebSocket broadcast ──────────────────────────────────────
        try:
            await manager.broadcast({
                "event": "attachment.deleted",
                "attachment_id": attachment.id,
                "incident_id": attachment.incident_id,
                "uploaded_by": attachment.uploaded_by,
            })
        except Exception:
            logger.exception("WebSocket broadcast failed for attachment.deleted")

    # ── Download audit ─────────────────────────────────────────────────

    async def log_download(
        self,
        db: AsyncSession,
        *,
        attachment_id: str,
        current_user: User,
    ) -> None:
        """Log a download event to the audit trail."""
        if self._audit:
            await self._audit.log(
                db,
                action="attachment.downloaded",
                target_type="attachment",
                target_id=attachment_id,
                new_value={},
                actor_id=current_user.id,
                actor_email=current_user.email,
                success=True,
            )


def _attachment_to_response(
    attachment: Attachment,
    uploader: User | None = None,
) -> AttachmentResponse:
    """Convert an Attachment ORM object to an AttachmentResponse schema."""
    return AttachmentResponse(
        id=attachment.id,
        incident_id=attachment.incident_id,
        uploaded_by=attachment.uploaded_by,
        uploader_display_name=uploader.display_name if uploader else None,
        filename=attachment.filename,
        content_type=attachment.content_type,
        file_size=attachment.file_size,
        sha256_hash=attachment.sha256_hash,
        is_deleted=attachment.deleted_at is not None,
        created_at=attachment.created_at,
    )
