"""AuditLog ORM model — append-only immutable audit trail.

Design principles:
* **Append-only**: No update or delete operations are exposed. Once written,
  an audit record is permanent.
* **Denormalized**: ``actor_email`` is stored alongside ``actor_id`` so that
  audit queries don't require a JOIN to ``users`` for common lookups.
* **JSON payloads**: ``old_value`` and ``new_value`` store the relevant
  subset of the entity before and after the mutation — not the entire object.
* **Immutable by convention**: All ``INSERT`` operations go through
  ``AuditService.log()``. Direct writes to the table are discouraged.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, String, Text, Boolean, func, Index
from sqlalchemy.orm import Mapped, mapped_column

from db.session import Base


class AuditLog(Base):
    """Immutable record of a state-changing operation."""

    __tablename__ = "audit_log"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    # ── Actor ─────────────────────────────────────────────────────────────
    actor_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, index=True
    )
    actor_email: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )

    # ── Action ────────────────────────────────────────────────────────────
    action: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True
    )
    # Examples:
    #   "incident.created", "incident.status.updated",
    #   "incident.assigned", "auth.login", "auth.register",
    #   "decision.recorded", "dlq.retried", "dlq.resolved",
    #   "entity.created", "alert.suppressed", "rbac.updated"

    # ── Target ────────────────────────────────────────────────────────────
    target_type: Mapped[str | None] = mapped_column(
        String(30), nullable=True
    )
    target_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True
    )

    # ── State diff ────────────────────────────────────────────────────────
    old_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    new_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # ── Request context ───────────────────────────────────────────────────
    ip_address: Mapped[str | None] = mapped_column(
        String(45), nullable=True
    )
    user_agent: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )

    # ── Outcome ───────────────────────────────────────────────────────────
    success: Mapped[bool] = mapped_column(Boolean, default=True)

    # ── Free-form metadata ────────────────────────────────────────────────
    freeform_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # ── Timestamp ─────────────────────────────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    # ── Composite indexes ─────────────────────────────────────────────────
    __table_args__ = (
        Index("ix_audit_target", "target_type", "target_id"),
        Index("ix_audit_actor_action", "actor_id", "action"),
    )
