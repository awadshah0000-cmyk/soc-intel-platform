"""Attachment CRUD API — file evidence on incidents.

Routes:
* ``POST /incidents/{incident_id}/attachments`` — upload a file
* ``GET /incidents/{incident_id}/attachments`` — list attachments
* ``GET /attachments/{attachment_id}/download`` — download a file
* ``DELETE /attachments/{attachment_id}`` — soft-delete an attachment
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.user import User
from schemas.attachment import AttachmentListResponse, AttachmentResponse
from services.auth import get_current_user
from services.audit.service import get_audit_service, AuditService
from services.attachments import AttachmentService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes", tags=["attachments"])


def _get_attachment_service(
    audit: AuditService = Depends(get_audit_service),
) -> AttachmentService:
    """FastAPI dependency for AttachmentService."""
    return AttachmentService(audit_service=audit)


@router.post(
    "/incidents/{incident_id}/attachments",
    response_model=AttachmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_attachment(
    request: Request,
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    attachment_service: AttachmentService = Depends(_get_attachment_service),
) -> AttachmentResponse:
    """Upload a file as evidence on an incident.

    Expects ``multipart/form-data`` with a single file field named ``file``.
    Validates file size, MIME type, and content hash before storing.
    """
    # Parse the uploaded file from the request
    form = await request.form()
    file_field = form.get("file")
    if file_field is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No file provided — expected a 'file' field in multipart form data",
        )

    # Read file metadata and content
    filename = getattr(file_field, "filename", None) or "unnamed"
    content_type = getattr(file_field, "content_type", None) or "application/octet-stream"
    file_data = await file_field.read()

    try:
        response = await attachment_service.upload_attachment(
            db,
            incident_id=incident_id,
            uploader=current_user,
            filename=filename,
            content_type=content_type,
            file_data=file_data,
        )
        await db.commit()
        return response
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.get(
    "/incidents/{incident_id}/attachments",
    response_model=AttachmentListResponse,
)
async def list_attachments(
    request: Request,
    incident_id: str,
    limit: int = Query(50, ge=1, le=200, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    attachment_service: AttachmentService = Depends(_get_attachment_service),
) -> AttachmentListResponse:
    """List non-deleted attachments for an incident, newest first."""
    try:
        items, total = await attachment_service.list_attachments(
            db,
            incident_id=incident_id,
            limit=limit,
            offset=offset,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )

    return AttachmentListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/attachments/{attachment_id}/download",
    status_code=status.HTTP_200_OK,
)
async def download_attachment(
    request: Request,
    attachment_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    attachment_service: AttachmentService = Depends(_get_attachment_service),
):
    """Download an attachment file.

    Returns the file as a ``FileResponse`` with the original filename
    for content-disposition. Logs the download to the audit trail.
    """
    attachment = await attachment_service.get_attachment(
        db,
        attachment_id=attachment_id,
    )
    if not attachment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Attachment {attachment_id} not found",
        )

    storage_path = Path(attachment.storage_path)
    if not storage_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Attachment file not found on disk",
        )

    # Log download to audit trail
    try:
        await attachment_service.log_download(
            db,
            attachment_id=attachment_id,
            current_user=current_user,
        )
        await db.commit()
    except Exception:
        logger.exception("Failed to log download audit event")

    return FileResponse(
        path=str(storage_path),
        media_type=attachment.content_type,
        filename=attachment.filename,
        headers={
            "X-SHA256-Hash": attachment.sha256_hash,
        },
    )


@router.delete(
    "/attachments/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
)
async def delete_attachment(
    request: Request,
    attachment_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    attachment_service: AttachmentService = Depends(_get_attachment_service),
) -> None:
    """Soft-delete an attachment.

    Only the original uploader or an admin may delete.
    The file remains on disk; the DB record is tombstoned.
    """
    try:
        await attachment_service.delete_attachment(
            db,
            attachment_id=attachment_id,
            current_user=current_user,
        )
        await db.commit()
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except PermissionError as e:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(e),
        )
