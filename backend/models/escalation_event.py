"""EscalationEvent ORM model — records when an incident is escalated."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.session import Base


class EscalationEvent(Base):
    __tablename__ = "escalation_events"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    incident_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("incidents.id"), nullable=False, index=True
    )
    rule_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("escalation_rules.id"), nullable=True, index=True
    )
    triggered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    escalated_from_role: Mapped[str | None] = mapped_column(
        String(20), nullable=True,
        comment="Role the escalation originated from",
    )
    escalated_to_role: Mapped[str] = mapped_column(
        String(20), nullable=False,
        comment="Role the incident was escalated to",
    )
    escalated_to_user_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True,
        comment="Specific user the incident was escalated to (if known)",
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    escalation_level: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1,
        comment="Current escalation level after this event",
    )

    # ── Relationships ─────────────────────────────────────────────────────
    incident: Mapped["Incident"] = relationship(  # noqa: F821
        "Incident", back_populates="escalation_events"
    )
    rule: Mapped["EscalationRule"] = relationship(  # noqa: F821
        "EscalationRule"
    )
