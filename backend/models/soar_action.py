"""SOAR Action ORM models — configurable outbound webhook actions and execution logs.

Design:
* ``SOARAction`` — a configured webhook endpoint that fires when a trigger event occurs.
* ``SOARActionLog`` — an immutable record of each webhook dispatch attempt.
* Triggers match analyst decisions (escalate, dismiss, investigate) and
  automated escalation events (level_1, level_2, level_3).
* Variable substitution in templates uses ``{{ variable_name }}`` syntax.
* Secret values in headers are stored encrypted and redacted in logs.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.session import Base

# ── Valid trigger events ──────────────────────────────────────────────

SOAR_TRIGGER_EVENTS = {
    # Decision-driven triggers
    "decision.escalate",
    "decision.dismiss",
    "decision.investigate",
    # Escalation-driven triggers
    "escalation.level_1",
    "escalation.level_2",
    "escalation.level_3",
}

SOAR_HTTP_METHODS = {"POST", "PUT", "PATCH"}


class SOARAction(Base):
    """A configured outbound webhook action fired on matching trigger events.

    Each action defines:
    * A trigger event (when to fire)
    * A webhook URL (where to fire)
    * Authentication headers (how to authenticate)
    * A JSON body template with variable substitution (what to send)
    * Retry configuration (how many times and how long between)
    """

    __tablename__ = "soar_actions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    name: Mapped[str] = mapped_column(
        String(100), nullable=False, unique=True,
        comment="Human-readable name (e.g. 'Block IP on pfSense')",
    )
    description: Mapped[str | None] = mapped_column(
        Text, nullable=True,
        comment="Optional description of what this action does",
    )
    trigger_event: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True,
        comment="Event that triggers this action: decision.escalate, decision.dismiss, "
                "decision.investigate, escalation.level_1, escalation.level_2, "
                "escalation.level_3",
    )
    webhook_url: Mapped[str] = mapped_column(
        String(2048), nullable=False,
        comment="HTTP endpoint URL (validated at create/update time)",
    )
    http_method: Mapped[str] = mapped_column(
        String(10), nullable=False, default="POST",
        comment="HTTP method: POST, PUT, or PATCH",
    )
    headers: Mapped[dict | None] = mapped_column(
        JSON, nullable=True,
        comment="JSON object of HTTP headers. Secret values should use environment "
                "variable references like {{ env.API_KEY }}.",
    )
    template: Mapped[dict | None] = mapped_column(
        JSON, nullable=True,
        comment="JSON body template with {{ variable }} substitution. "
                "Available variables: incident.id, incident.title, incident.severity, "
                "incident.status, decision.action, decision.reason, analyst.id, "
                "analyst.email, analyst.display_name, entities, ioc_verdict, url",
    )
    max_retries: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3,
        comment="Maximum number of retry attempts (0 = fire-and-forget, no retry)",
    )
    retry_delay_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=60,
        comment="Delay in seconds before the first retry. Subsequent retries use "
                "exponential backoff (delay × 2^n) with jitter.",
    )
    timeout_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=30,
        comment="HTTP request timeout in seconds",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Soft toggle to enable/disable this action without deleting it",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # ── Relationships ─────────────────────────────────────────────────────
    logs: Mapped[list["SOARActionLog"]] = relationship(
        "SOARActionLog", back_populates="action", cascade="all, delete-orphan",
    )


class SOARActionLog(Base):
    """Immutable record of a single SOAR webhook dispatch attempt.

    Every attempt (initial + retries) is logged separately so operators
    can inspect the full execution history, including request bodies,
    response status codes, and error messages.

    Secret values in ``request_headers`` are redacted before storage.
    """

    __tablename__ = "soar_action_logs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    action_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("soar_actions.id"), nullable=False, index=True
    )
    incident_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("incidents.id"), nullable=False, index=True
    )
    trigger_event: Mapped[str] = mapped_column(
        String(50), nullable=False,
        comment="The trigger event that caused this dispatch",
    )
    webhook_url: Mapped[str] = mapped_column(
        String(2048), nullable=False,
        comment="Snapshot of the webhook URL at execution time",
    )
    http_method: Mapped[str] = mapped_column(
        String(10), nullable=False,
        comment="HTTP method used for this attempt",
    )
    request_headers: Mapped[dict | None] = mapped_column(
        JSON, nullable=True,
        comment="Request headers sent (secret values redacted)",

    )
    request_body: Mapped[dict | None] = mapped_column(
        JSON, nullable=True,
        comment="Actual JSON body sent after template substitution",
    )
    response_status: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
        comment="HTTP response status code",
    )
    response_body: Mapped[str | None] = mapped_column(
        Text, nullable=True,
        comment="First 10000 chars of the response body",
    )
    success: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
        comment="Whether the dispatch was successful (HTTP 2xx)",
    )
    attempt_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1,
        comment="Which attempt this was (1 = initial, 2+ = retry)",
    )
    error_message: Mapped[str | None] = mapped_column(
        Text, nullable=True,
        comment="Error message if the dispatch failed",
    )
    duration_ms: Mapped[int | None] = mapped_column(
        Integer, nullable=True,
        comment="Request duration in milliseconds",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    # ── Relationships ─────────────────────────────────────────────────────
    action: Mapped["SOARAction"] = relationship(
        "SOARAction", back_populates="logs"
    )
