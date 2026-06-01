"""SLA Policy ORM model — defines response/resolution time targets per severity level."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from db.session import Base


class SLAPolicy(Base):
    __tablename__ = "sla_policies"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    severity_level: Mapped[str] = mapped_column(
        String(20), nullable=False, unique=True, index=True
    )
    response_time_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="Target time to first response in minutes"
    )
    resolution_time_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="Target time to resolution in minutes"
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
