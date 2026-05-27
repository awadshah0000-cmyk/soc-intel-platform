"""NotificationLog ORM model — tracks sent notifications for dedup, throttling, and audit.

Design:
* Every notification dispatch is recorded here.
* Dedup: (event_type, target_id, time_window) — prevents notification storms.
* Audit: log provides full history of what was sent, to whom, and whether it
  succeeded or failed.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from db.session import Base


class NotificationLog(Base):
    """Record of a single notification dispatch attempt."""

    __tablename__ = "notification_log"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    # ── Event context ─────────────────────────────────────────────────────
    event_type: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True
    )
    # Examples:
    #   "incident.critical", "incident.escalated", "incident.stale",
    #   "ingestion.failure", "ioc.high_confidence", "ai.failure",
    #   "system.health_degraded"

    target_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

    # ── Provider info ─────────────────────────────────────────────────────
    provider: Mapped[str] = mapped_column(
        String(20), nullable=False, index=True
    )  # "slack", "email", "webhook"

    channel: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )  # Slack channel, email address, webhook URL

    # ── Content ───────────────────────────────────────────────────────────
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ── Outcome ───────────────────────────────────────────────────────────
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ── Free-form metadata ────────────────────────────────────────────────
    freeform_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # ── Timestamps ────────────────────────────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
