"""Pydantic schemas for Attachment requests and responses."""

from datetime import datetime

from pydantic import BaseModel, Field


class AttachmentResponse(BaseModel):
    """Public representation of an uploaded attachment."""

    id: str
    incident_id: str
    uploaded_by: str
    uploader_display_name: str | None = None
    filename: str
    content_type: str
    file_size: int
    sha256_hash: str
    is_deleted: bool = False
    created_at: datetime

    model_config = {"from_attributes": True}


class AttachmentListResponse(BaseModel):
    """Paginated list of attachments for an incident."""

    items: list[AttachmentResponse]
    total: int
    limit: int
    offset: int
