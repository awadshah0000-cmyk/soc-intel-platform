"""Incident ORM model."""

from __future__ import annotations

import uuid
from datetime import datetime

from typing import Optional

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.session import Base


class Incident(Base):
    __tablename__ = "incidents"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default="open", index=True
    )
    severity: Mapped[str] = mapped_column(
        String(20), default="medium", index=True
    )
    confidence_score: Mapped[float | None] = mapped_column(
        Float, nullable=True, default=0.0
    )
    tags: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # ── Ownership & SLA ──────────────────────────────────────────────────
    assigned_to: Mapped[str | None] = mapped_column(
        String(36), nullable=True, index=True
    )
    assigned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    escalated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    first_response_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
        comment="Timestamp of first analyst response/comment"
    )
    resolution_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
        comment="Timestamp when incident was resolved (closed)"
    )
    sla_policy_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("sla_policies.id"), nullable=True, index=True
    )
    sla_deadline_response: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
        comment="Deadline for first response per SLA policy"
    )
    sla_deadline_resolution: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
        comment="Deadline for resolution per SLA policy"
    )
    sla_breached: Mapped[bool] = mapped_column(
        default=False, server_default="0", nullable=False,
        comment="Whether any SLA has been breached for this incident"
    )

    # ── External integrations ────────────────────────────────────────────
    jira_issue_key: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
        comment="Jira issue key (e.g. SEC-123)"
    )
    jira_issue_url: Mapped[str | None] = mapped_column(
        String(500), nullable=True,
        comment="Full URL to the Jira issue"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # ── Relationships ─────────────────────────────────────────────────────
    alerts: Mapped[list["Alert"]] = relationship(  # noqa: F821
        "Alert", back_populates="incident"
    )
    summaries: Mapped[list["IncidentSummary"]] = relationship(  # noqa: F821
        "IncidentSummary", back_populates="incident", cascade="all, delete-orphan"
    )
    decisions: Mapped[list["Decision"]] = relationship(  # noqa: F821
        "Decision", back_populates="incident", cascade="all, delete-orphan"
    )
    comments: Mapped[list["Comment"]] = relationship(  # noqa: F821
        "Comment", back_populates="incident", cascade="all, delete-orphan"
    )
    attachments: Mapped[list["Attachment"]] = relationship(  # noqa: F821
        "Attachment", back_populates="incident", cascade="all, delete-orphan"
    )
    timeline_events: Mapped[list["TimelineEvent"]] = relationship(  # noqa: F821
        "TimelineEvent", back_populates="incident", cascade="all, delete-orphan"
    )
    sla_breaches: Mapped[list["SLABreach"]] = relationship(  # noqa: F821
        "SLABreach", back_populates="incident", cascade="all, delete-orphan"
    )
    sla_policy: Mapped[Optional["SLAPolicy"]] = relationship(  # noqa: F821
        "SLAPolicy"
    )

    # ── Escalation ────────────────────────────────────────────────────────
    escalation_level: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False,
        comment="Current escalation level: 0=none, 1=analyst→manager, 2=manager→admin"
    )
    escalation_events: Mapped[list["EscalationEvent"]] = relationship(  # noqa: F821
        "EscalationEvent", back_populates="incident", cascade="all, delete-orphan"
    )


class IncidentSummary(Base):
    __tablename__ = "incident_summaries"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    incident_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("incidents.id"), nullable=False, index=True
    )
    summary_type: Mapped[str] = mapped_column(String(20), nullable=False)  # ai | human
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # ── Relationships ─────────────────────────────────────────────────────
    incident: Mapped["Incident"] = relationship(
        "Incident", back_populates="summaries"
    )
