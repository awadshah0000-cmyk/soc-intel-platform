"""EscalationRule ORM model — defines escalation policies triggered by SLA breaches or incident idle time."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from db.session import Base


class EscalationRule(Base):
    __tablename__ = "escalation_rules"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    severity_level: Mapped[str] = mapped_column(
        String(20), nullable=False, index=True, comment="Target severity (low/medium/high/critical) or * for all"
    )
    trigger_type: Mapped[str] = mapped_column(
        String(20), nullable=False, index=True,
        comment="sla_breach | time_based | status_based",
    )
    trigger_threshold_minutes: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
        comment="Idle time threshold in minutes (time_based only)",
    )
    escalation_level: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1,
        comment="1=analyst→manager, 2=manager→admin",
    )
    target_role: Mapped[str] = mapped_column(
        String(20), nullable=False,
        comment="Role to escalate to: analyst | manager | admin",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
