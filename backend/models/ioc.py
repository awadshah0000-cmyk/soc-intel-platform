"""IOC Result ORM model — stores verdicts from threat intel sources."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.session import Base


class IOCResult(Base):
    __tablename__ = "ioc_results"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    alert_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("alerts.id"), nullable=False, index=True
    )
    ioc_value: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    source: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # virustotal | abuseipdb | otx | urlscan
    verdict: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unknown"
    )  # malicious | suspicious | clean | unknown
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # ── Relationships ─────────────────────────────────────────────────────
    alert: Mapped["Alert"] = relationship(  # noqa: F821
        "Alert", back_populates="ioc_results"
    )
