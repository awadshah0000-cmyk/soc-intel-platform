"""SLA Breach ORM model — records when an SLA target is missed for an incident."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.session import Base


class SLABreach(Base):
    __tablename__ = "sla_breaches"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    incident_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("incidents.id"), nullable=False, index=True
    )
    sla_policy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("sla_policies.id"), nullable=False, index=True
    )
    breach_type: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="response or resolution"
    )
    breached_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    severity_snapshot: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="Incident severity at time of breach"
    )

    # ── Relationships ─────────────────────────────────────────────────────
    incident: Mapped["Incident"] = relationship(  # noqa: F821
        "Incident", back_populates="sla_breaches"
    )
    sla_policy: Mapped["SLAPolicy"] = relationship(  # noqa: F821
        "SLAPolicy"
    )
