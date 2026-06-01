"""SLAService — SLA policy assignment, evaluation, and breach detection.

Handles:
* Assigning SLA policy based on incident severity
* Tracking time-to-first-response and time-to-resolution
* Automatic breach detection
* Periodic SLA re-evaluation for background jobs
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from models.incident import Incident
from models.sla_breach import SLABreach
from models.sla_policy import SLAPolicy
from schemas.sla import IncidentSLAStatus, SLABreachResponse

logger = logging.getLogger(__name__)

# ── Threshold for "warning" status (80% of deadline elapsed) ─────────

WARNING_THRESHOLD = 0.8


def _ensure_aware(dt: datetime | None) -> datetime | None:
    """Ensure a datetime is timezone-aware (UTC)."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _utcnow() -> datetime:
    """Return the current UTC time as an aware datetime."""
    return datetime.now(timezone.utc)


class SLAService:
    """Service layer for SLA policy assignment, evaluation, and breach detection."""

    # ── Policy selection ────────────────────────────────────────────────

    async def assign_policy_for_incident(
        self,
        db: AsyncSession,
        incident: Incident,
    ) -> SLAPolicy | None:
        """Assign the appropriate SLA policy based on incident severity.

        Looks up the active policy matching the incident's severity level.
        If found, sets ``sla_policy_id``, ``sla_deadline_response``, and
        ``sla_deadline_resolution`` on the incident.
        """
        policy = await self._get_policy_for_severity(db, incident.severity)
        if policy is None:
            logger.warning(
                "No active SLA policy found for severity=%s incident=%s",
                incident.severity, incident.id,
            )
            return None

        now = _utcnow()
        incident.sla_policy_id = policy.id
        incident.sla_deadline_response = now + timedelta(minutes=policy.response_time_minutes)
        incident.sla_deadline_resolution = now + timedelta(minutes=policy.resolution_time_minutes)
        incident.sla_breached = False

        logger.info(
            "SLA policy '%s' assigned to incident %s (severity=%s, response=%d min, resolution=%d min)",
            policy.name, incident.id, incident.severity,
            policy.response_time_minutes, policy.resolution_time_minutes,
        )
        return policy

    async def _get_policy_for_severity(
        self,
        db: AsyncSession,
        severity: str,
    ) -> SLAPolicy | None:
        """Find the active SLA policy matching a severity level."""
        stmt = select(SLAPolicy).where(
            SLAPolicy.severity_level == severity,
            SLAPolicy.is_active.is_(True),
        )
        result = await db.execute(stmt)
        return result.scalar_one_or_none()

    # ── First-response tracking ─────────────────────────────────────────

    async def record_first_response(
        self,
        db: AsyncSession,
        incident_id: str,
        responded_at: datetime | None = None,
    ) -> Incident | None:
        """Mark the first response timestamp on an incident (only if not already set)."""
        stmt = select(Incident).where(Incident.id == incident_id)
        result = await db.execute(stmt)
        incident = result.scalar_one_or_none()
        if not incident:
            return None

        if incident.first_response_at is None:
            incident.first_response_at = responded_at or _utcnow()
            await db.flush()
            logger.info(
                "First response recorded for incident %s at %s",
                incident_id, incident.first_response_at,
            )
        return incident

    # ── Resolution tracking ─────────────────────────────────────────────

    async def record_resolution(
        self,
        db: AsyncSession,
        incident_id: str,
        resolved_at: datetime | None = None,
    ) -> Incident | None:
        """Mark the resolution timestamp when an incident is closed."""
        stmt = select(Incident).where(Incident.id == incident_id)
        result = await db.execute(stmt)
        incident = result.scalar_one_or_none()
        if not incident:
            return None

        incident.resolution_at = resolved_at or _utcnow()
        await db.flush()
        logger.info(
            "Resolution recorded for incident %s at %s",
            incident_id, incident.resolution_at,
        )
        return incident

    # ── Breach detection ────────────────────────────────────────────────

    async def evaluate_and_check_breaches(
        self,
        db: AsyncSession,
        incident: Incident,
    ) -> list[SLABreach]:
        """Evaluate SLA compliance for an incident and record any new breaches.

        Checks both response and resolution deadlines. Only records a breach
        once per breach_type per incident.
        """
        existing_breaches = await self._get_existing_breaches(db, incident.id)
        existing_types = {b.breach_type for b in existing_breaches}
        new_breaches: list[SLABreach] = []

        now = _utcnow()

        # Ensure deadlines are timezone-aware for comparison
        deadline_response = _ensure_aware(incident.sla_deadline_response)
        deadline_resolution = _ensure_aware(incident.sla_deadline_resolution)
        first_response_at = _ensure_aware(incident.first_response_at)
        resolution_at = _ensure_aware(incident.resolution_at)

        # Check response deadline
        if (
            deadline_response
            and first_response_at is None
            and "response" not in existing_types
            and now > deadline_response
        ):
            breach = await self._record_breach(
                db,
                incident_id=incident.id,
                sla_policy_id=incident.sla_policy_id,
                breach_type="response",
                breached_at=deadline_response,
                severity_snapshot=incident.severity,
            )
            new_breaches.append(breach)
            incident.sla_breached = True

        # Check resolution deadline (only if incident is still open/not resolved)
        if (
            deadline_resolution
            and resolution_at is None
            and "resolution" not in existing_types
            and now > deadline_resolution
        ):
            breach = await self._record_breach(
                db,
                incident_id=incident.id,
                sla_policy_id=incident.sla_policy_id,
                breach_type="resolution",
                breached_at=deadline_resolution,
                severity_snapshot=incident.severity,
            )
            new_breaches.append(breach)
            incident.sla_breached = True

        if new_breaches:
            await db.flush()
            for b in new_breaches:
                logger.warning(
                    "SLA breach detected: incident=%s type=%s policy=%s",
                    b.incident_id, b.breach_type, b.sla_policy_id,
                )

        return new_breaches

    async def _get_existing_breaches(
        self,
        db: AsyncSession,
        incident_id: str,
    ) -> list[SLABreach]:
        """Get all existing breaches for an incident."""
        stmt = select(SLABreach).where(SLABreach.incident_id == incident_id)
        result = await db.execute(stmt)
        return list(result.scalars().all())

    async def _record_breach(
        self,
        db: AsyncSession,
        *,
        incident_id: str,
        sla_policy_id: str | None,
        breach_type: str,
        breached_at: datetime,
        severity_snapshot: str,
    ) -> SLABreach:
        """Record a new SLA breach entry."""
        breach = SLABreach(
            incident_id=incident_id,
            sla_policy_id=sla_policy_id,
            breach_type=breach_type,
            breached_at=breached_at,
            severity_snapshot=severity_snapshot,
        )
        db.add(breach)
        await db.flush()
        await db.refresh(breach)
        return breach

    # ── SLA status query ────────────────────────────────────────────────

    async def get_incident_sla_status(
        self,
        db: AsyncSession,
        incident_id: str,
    ) -> IncidentSLAStatus | None:
        """Get the full SLA status for an incident, including remaining time."""
        stmt = (
            select(Incident)
            .options(joinedload(Incident.sla_breaches))
            .where(Incident.id == incident_id)
        )
        result = await db.execute(stmt)
        incident = result.unique().scalar_one_or_none()
        if not incident:
            return None

        policy: SLAPolicy | None = None
        if incident.sla_policy_id:
            policy_stmt = select(SLAPolicy).where(SLAPolicy.id == incident.sla_policy_id)
            policy_result = await db.execute(policy_stmt)
            policy = policy_result.scalar_one_or_none()

        breaches = incident.sla_breaches or []
        now = _utcnow()

        # Ensure deadlines are timezone-aware for comparison
        deadline_response = _ensure_aware(incident.sla_deadline_response)
        deadline_resolution = _ensure_aware(incident.sla_deadline_resolution)
        first_response_at = _ensure_aware(incident.first_response_at)
        resolution_at = _ensure_aware(incident.resolution_at)

        # Compute remaining seconds and status
        response_remaining = None
        response_status = "no_policy"
        resolution_remaining = None
        resolution_status = "no_policy"

        if deadline_response and policy:
            if first_response_at is not None:
                # Response was already provided
                response_remaining = 0
                response_status = "achieved"
            elif now > deadline_response:
                response_remaining = -1
                response_status = "breached"
            else:
                remaining = (deadline_response - now).total_seconds()
                response_remaining = int(remaining)
                total_seconds = policy.response_time_minutes * 60
                elapsed_seconds = total_seconds - remaining
                if elapsed_seconds / total_seconds >= WARNING_THRESHOLD:
                    response_status = "warning"
                else:
                    response_status = "ok"

        if deadline_resolution and policy:
            if resolution_at is not None:
                resolution_remaining = 0
                resolution_status = "achieved"
            elif now > deadline_resolution:
                resolution_remaining = -1
                resolution_status = "breached"
            else:
                remaining = (deadline_resolution - now).total_seconds()
                resolution_remaining = int(remaining)
                total_seconds = policy.resolution_time_minutes * 60
                elapsed_seconds = total_seconds - remaining
                if elapsed_seconds / total_seconds >= WARNING_THRESHOLD:
                    resolution_status = "warning"
                else:
                    resolution_status = "ok"

        return IncidentSLAStatus(
            incident_id=incident.id,
            sla_policy_id=incident.sla_policy_id,
            sla_policy_name=policy.name if policy else None,
            severity_level=incident.severity,
            response_time_minutes=policy.response_time_minutes if policy else None,
            resolution_time_minutes=policy.resolution_time_minutes if policy else None,
            deadline_response=incident.sla_deadline_response,
            deadline_resolution=incident.sla_deadline_resolution,
            first_response_at=incident.first_response_at,
            resolution_at=incident.resolution_at,
            breached=incident.sla_breached,
            breaches=[
                SLABreachResponse.model_validate(b)
                for b in breaches
            ],
            response_remaining_seconds=response_remaining,
            resolution_remaining_seconds=resolution_remaining,
            response_status=response_status,
            resolution_status=resolution_status,
        )

    # ── Batch evaluation for background jobs ────────────────────────────

    async def evaluate_all_active_incidents(
        self,
        db: AsyncSession,
        limit: int = 100,
    ) -> dict:
        """Evaluate SLA compliance for all active (non-closed) incidents.

        Returns summary stats about breaches detected.
        """
        stmt = (
            select(Incident)
            .where(
                Incident.status.in_(["open", "under_investigation", "escalated"]),
                Incident.sla_policy_id.isnot(None),
            )
            .limit(limit)
        )
        result = await db.execute(stmt)
        incidents = list(result.scalars().all())

        total_breaches = 0
        breached_incidents = 0

        for incident in incidents:
            try:
                new_breaches = await self.evaluate_and_check_breaches(db, incident)
                if new_breaches:
                    total_breaches += len(new_breaches)
                    breached_incidents += 1
            except Exception as exc:
                logger.exception(
                    "SLA evaluation failed for incident %s: %s",
                    incident.id, exc,
                )

        if total_breaches:
            await db.commit()
            logger.info(
                "SLA evaluation complete: %d incidents checked, %d new breaches across %d incidents",
                len(incidents), total_breaches, breached_incidents,
            )
        else:
            await db.commit()
            logger.info(
                "SLA evaluation complete: %d incidents checked, no new breaches",
                len(incidents),
            )

        return {
            "checked": len(incidents),
            "new_breaches": total_breaches,
            "breached_incidents": breached_incidents,
        }
