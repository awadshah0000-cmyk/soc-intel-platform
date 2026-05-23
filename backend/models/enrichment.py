"""Enrichment ORM models — stores IOC and AI enrichment results."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.session import Base


class EnrichedAlert(Base):
    __tablename__ = "enriched_alerts"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    alert_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("alerts.id"), nullable=False, index=True
    )
    enrichment_type: Mapped[str] = mapped_column(
        String(30), nullable=False, index=True
    )  # ioc | ai | correlation
    data: Mapped[dict] = mapped_column(JSON, nullable=False)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # ── Relationships ─────────────────────────────────────────────────────
    alert: Mapped["Alert"] = relationship(  # noqa: F821
        "Alert", back_populates="enrichments"
    )
