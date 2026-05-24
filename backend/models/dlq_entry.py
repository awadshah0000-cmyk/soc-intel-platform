"""Dead Letter Queue (DLQ) ORM model.

Stores ingestion failures so no alert is ever silently lost.

Fields:
* ``raw_payload`` — the full payload that failed to ingest (JSON)
* ``source`` — the SIEM source label
* ``error_message`` — the exception message
* ``retry_count`` — how many times this entry has been retried
* ``resolved`` — whether the failure has been manually resolved
* ``created_at`` — when the failure occurred
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from db.session import Base


class DLQEntry(Base):
    __tablename__ = "dlq_entries"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    raw_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    source: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    error_message: Mapped[str] = mapped_column(Text, nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
