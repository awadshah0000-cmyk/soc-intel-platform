"""Attachment ORM model — file evidence attached to incidents.

Supports:
* File uploads linked to incidents
* SHA-256 hash verification
* MIME type tracking
* Secure storage path management
* Soft delete via ``deleted_at``
* Size limits enforced at API/service layer
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.session import Base


class Attachment(Base):
    __tablename__ = "attachments"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    incident_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("incidents.id"), nullable=False, index=True
    )
    uploaded_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False, index=True
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_path: Mapped[str] = mapped_column(
        String(512), nullable=False, unique=True
    )
    sha256_hash: Mapped[str] = mapped_column(
        String(64), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    # ── Relationships ─────────────────────────────────────────────────────
    incident: Mapped["Incident"] = relationship(  # noqa: F821
        "Incident", back_populates="attachments"
    )
    uploader: Mapped["User"] = relationship(  # noqa: F821
        "User", back_populates="attachments"
    )
