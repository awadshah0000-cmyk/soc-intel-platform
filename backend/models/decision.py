"""Decision ORM model — immutable, append-only, timestamped."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.session import Base


class Decision(Base):
    __tablename__ = "decisions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    alert_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("alerts.id"), nullable=True, index=True
    )
    incident_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("incidents.id"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # escalate | dismiss | investigate
    analyst_id: Mapped[str] = mapped_column(String(100), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    # ── Relationships ─────────────────────────────────────────────────────
    alert: Mapped["Alert | None"] = relationship(  # noqa: F821
        "Alert", back_populates="decisions"
    )
    incident: Mapped["Incident | None"] = relationship(  # noqa: F821
        "Incident", back_populates="decisions"
    )
