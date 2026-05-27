"""AuditService — centralized immutable audit trail for the SOC platform.

Design:
* ``AuditService`` is instantiated once per request via FastAPI dependency.
* The request middleware populates ``request.state.audit_context`` with
  IP address and user agent before the route handler runs.
* Route handlers call ``audit.log(...)`` at mutation points, and the
  service picks up request context automatically.
* Query methods provide filtered, paginated access for audit investigation.
"""

from __future__ import annotations

import logging
from datetime import datetime

from fastapi import Request
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.audit_log import AuditLog
from schemas.audit_log import AuditLogFilterParams

logger = logging.getLogger(__name__)


class AuditService:
    """Centralized audit logging service.

    Usage in a route handler::

        @router.post("/incidents/{id}/status")
        async def update_status(
            request: Request,
            audit: AuditService = Depends(get_audit_service),
            ...
        ):
            old_status = incident.status
            incident.status = new_status
            await audit.log(
                action="incident.status.updated",
                target_type="incident",
                target_id=incident.id,
                old_value={"status": old_status},
                new_value={"status": new_status},
                actor_id=current_user.id,
                actor_email=current_user.email,
            )
    """

    def __init__(self, request: Request | None = None) -> None:
        self._request = request

    # ── Public API ─────────────────────────────────────────────────────

    async def log(
        self,
        db: AsyncSession,
        *,
        action: str,
        target_type: str | None = None,
        target_id: str | None = None,
        old_value: dict | None = None,
        new_value: dict | None = None,
        actor_id: str | None = None,
        actor_email: str | None = None,
        success: bool = True,
        freeform_metadata: dict | None = None,
    ) -> AuditLog:
        """Record an immutable audit entry.

        Args:
            db: Active database session.
            action: Machine-readable action name (e.g. ``"incident.status.updated"``).
            target_type: Entity type being mutated (e.g. ``"incident"``).
            target_id: Entity ID being mutated.
            old_value: Subset of the entity state before the mutation.
            new_value: Subset of the entity state after the mutation.
            actor_id: User ID who performed the action.
            actor_email: User email (denormalized for query convenience).
            success: Whether the operation succeeded.
            freeform_metadata: Free-form additional context.

        Returns:
            The persisted ``AuditLog`` record.
        """
        # Harvest request context if available
        ip_address = None
        user_agent = None
        if self._request is not None:
            ctx = getattr(self._request.state, "audit_context", None) or {}
            ip_address = ctx.get("ip_address") or self._request.client.host if self._request.client else None
            user_agent = ctx.get("user_agent") or self._request.headers.get("user-agent")

            # If actor was not explicitly provided, try to get from auth
            if actor_id is None:
                user = getattr(self._request.state, "user", None)
                if user is not None:
                    actor_id = getattr(user, "id", None)
                    actor_email = getattr(user, "email", None)

        entry = AuditLog(
            actor_id=actor_id,
            actor_email=actor_email,
            action=action,
            target_type=target_type,
            target_id=target_id,
            old_value=old_value,
            new_value=new_value,
            ip_address=ip_address,
            user_agent=user_agent,
            success=success,
            freeform_metadata=freeform_metadata,
        )
        db.add(entry)
        await db.flush()

        logger.debug(
            "Audit: %s target=%s/%s actor=%s success=%s",
            action, target_type, target_id, actor_id, success,
        )
        return entry

    async def list(
        self,
        db: AsyncSession,
        *,
        filters: AuditLogFilterParams | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AuditLog], int]:
        """Query audit logs with optional filters.

        Returns (entries, total_count).
        """
        stmt = select(AuditLog)

        if filters is not None:
            if filters.action:
                stmt = stmt.where(AuditLog.action == filters.action)
            if filters.actor_id:
                stmt = stmt.where(AuditLog.actor_id == filters.actor_id)
            if filters.target_type:
                stmt = stmt.where(AuditLog.target_type == filters.target_type)
            if filters.target_id:
                stmt = stmt.where(AuditLog.target_id == filters.target_id)
            if filters.success is not None:
                stmt = stmt.where(AuditLog.success == filters.success)
            if filters.date_from:
                stmt = stmt.where(AuditLog.created_at >= filters.date_from)
            if filters.date_to:
                stmt = stmt.where(AuditLog.created_at <= filters.date_to)

        # Count
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total_result = await db.execute(count_stmt)
        total = total_result.scalar() or 0

        # Fetch page
        stmt = stmt.order_by(desc(AuditLog.created_at)).offset(offset).limit(limit)
        result = await db.execute(stmt)
        entries = list(result.scalars().all())

        return entries, total

    async def get_for_target(
        self,
        db: AsyncSession,
        *,
        target_type: str,
        target_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AuditLog], int]:
        """Get audit history for a specific entity."""
        return await self.list(
            db,
            filters=AuditLogFilterParams(target_type=target_type, target_id=target_id),
            limit=limit,
            offset=offset,
        )

    async def get_for_user(
        self,
        db: AsyncSession,
        *,
        actor_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AuditLog], int]:
        """Get audit history for a specific user."""
        return await self.list(
            db,
            filters=AuditLogFilterParams(actor_id=actor_id),
            limit=limit,
            offset=offset,
        )


# ── FastAPI dependency ─────────────────────────────────────────────────


async def get_audit_service(request: Request) -> AuditService:
    """FastAPI dependency that yields an ``AuditService`` scoped to the request.

    Usage::

        @router.post("/something")
        async def handler(audit: AuditService = Depends(get_audit_service)):
            ...
    """
    return AuditService(request=request)
