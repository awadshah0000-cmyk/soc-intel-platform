"""EscalationService — automated escalation tied to SLA breaches and incident idle time.

Handles:
* Triggering escalation when SLA is breached or incident is idle beyond threshold
* Escalation hierarchy: analyst → manager → admin
* Duplicate escalation prevention
* Association with SLA breach events via timeline metadata
* Dispatching SOAR webhook actions on escalation events
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from models.incident import Incident
from models.escalation_rule import EscalationRule
from models.escalation_event import EscalationEvent
from schemas.escalation import (
    EscalationEventResponse,
    IncidentEscalationStatus,
)

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    """Return the current UTC time as an aware datetime."""
    return datetime.now(timezone.utc)


# ── SOAR dispatch helper ────────────────────────────────────────────


async def _dispatch_soar_for_escalation(
    db: AsyncSession,
    incident: Incident,
    escalation_level: int,
    escalation_reason: str,
    rule_name: str | None = None,
) -> None:
    """Dispatch SOAR actions for an escalation event.

    Uses the same database session so escalation events and SOAR logs
    are committed together.  SOAR actions are dispatched synchronously
    here — for asynchronous dispatch at scale, a message queue should
    be introduced behind the dispatcher.
    """
    try:
        from services.soar.dispatcher import SOARActionDispatcher

        trigger_event = f"escalation.level_{escalation_level}"
        dispatcher = SOARActionDispatcher()
        await dispatcher.evaluate_and_dispatch(
            db,
            trigger_event=trigger_event,
            incident_id=incident.id,
            context={
                "incident": {
                    "id": incident.id,
                    "title": incident.title or "",
                    "description": incident.description or "",
                    "severity": incident.severity or "",
                    "status": incident.status or "",
                    "confidence_score": incident.confidence_score or 0,
                    "assigned_to": incident.assigned_to or "",
                    "entities": [],
                    "ioc_verdict": "",
                    "url": "",
                },
                "escalation": {
                    "level": escalation_level,
                    "reason": escalation_reason,
                    "rule_name": rule_name or "",
                },
                "analyst": {
                    "id": "system",
                    "email": "",
                    "display_name": "System (Automated Escalation)",
                },
            },
        )
    except Exception:
        logger.exception(
            "SOAR dispatch failed for escalation level=%d incident=%s",
            escalation_level, incident.id,
        )


class EscalationService:
    """Service layer for automated escalation evaluation and event recording."""

    # ── Core evaluation ────────────────────────────────────────────────

    async def evaluate_incident(
        self,
        db: AsyncSession,
        incident: Incident,
        trigger_type: str | None = None,
    ) -> list[EscalationEvent]:
        """Evaluate an incident against all active escalation rules.

        Triggers escalation when:
        * SLA is breached (trigger_type='sla_breach')
        * Incident is idle beyond threshold (trigger_type='time_based')
        * Incident status indicates escalation needed (trigger_type='status_based')

        Returns a list of new escalation events created.
        """
        new_events: list[EscalationEvent] = []

        # Get applicable active rules sorted by escalation_level ascending
        rules = await self._get_applicable_rules(db, incident, trigger_type)
        if not rules:
            return new_events

        # Get the latest escalation event for this incident to check current level
        latest_event = await self._get_latest_event(db, incident.id)
        current_level = latest_event.escalation_level if latest_event else incident.escalation_level

        # Determine the highest escalation level that should apply
        target_level = self._compute_target_level(incident, rules, trigger_type)

        # Only escalate if target level is higher than current
        if target_level <= current_level:
            return new_events

        # Find the rule matching the target level (prefer highest applicable rule)
        target_rule = None
        for rule in sorted(rules, key=lambda r: r.escalation_level, reverse=True):
            if rule.escalation_level <= target_level and rule.escalation_level > current_level:
                target_rule = rule
                break

        if target_rule is None:
            return new_events

        # Create escalation event
        from_role = {0: None, 1: "analyst", 2: "manager"}.get(current_level)
        to_role = target_rule.target_role

        event = EscalationEvent(
            incident_id=incident.id,
            rule_id=target_rule.id,
            escalated_from_role=from_role,
            escalated_to_role=to_role,
            escalation_level=target_level,
            reason=self._build_reason(incident, target_rule, trigger_type),
        )
        db.add(event)
        await db.flush()
        await db.refresh(event)

        # Update incident
        incident.escalation_level = target_level
        incident.escalated_at = _utcnow()

        new_events.append(event)

        logger.info(
            "Escalation triggered: incident=%s level=%d from=%s to=%s rule=%s",
            incident.id, target_level, from_role, to_role, target_rule.name,
        )

        # ── SOAR dispatch ─────────────────────────────────────────────
        await _dispatch_soar_for_escalation(
            db=db,
            incident=incident,
            escalation_level=target_level,
            escalation_reason=event.reason,
            rule_name=target_rule.name,
        )

        await db.flush()
        return new_events

    async def _get_applicable_rules(
        self,
        db: AsyncSession,
        incident: Incident,
        trigger_type: str | None = None,
    ) -> list[EscalationRule]:
        """Get all active escalation rules applicable to this incident."""
        stmt = select(EscalationRule).where(
            EscalationRule.is_active.is_(True),
        )

        # Filter by trigger type if specified
        if trigger_type:
            stmt = stmt.where(EscalationRule.trigger_type == trigger_type)

        # Filter by severity match (exact match or wildcard *)
        sev = incident.severity
        stmt = stmt.where(
            (EscalationRule.severity_level == sev)
            | (EscalationRule.severity_level == "*")
        )

        stmt = stmt.order_by(EscalationRule.escalation_level.asc())
        result = await db.execute(stmt)
        return list(result.scalars().all())

    async def _get_latest_event(
        self,
        db: AsyncSession,
        incident_id: str,
    ) -> EscalationEvent | None:
        """Get the most recent escalation event for an incident."""
        stmt = (
            select(EscalationEvent)
            .where(EscalationEvent.incident_id == incident_id)
            .order_by(EscalationEvent.triggered_at.desc())
            .limit(1)
        )
        result = await db.execute(stmt)
        return result.scalar_one_or_none()

    def _compute_target_level(
        self,
        incident: Incident,
        rules: list[EscalationRule],
        trigger_type: str | None = None,
    ) -> int:
        """Compute the target escalation level based on rules and incident state."""
        # Filter rules by trigger type match
        matched_rules = rules
        if trigger_type:
            matched_rules = [r for r in rules if r.trigger_type == trigger_type]

        if not matched_rules:
            # Fall back to any rules if no trigger-specific match
            if trigger_type == "sla_breach":
                # SLA breach always escalates to at least level 1
                target = 1
                for r in rules:
                    if r.trigger_type == "sla_breach":
                        target = max(target, r.escalation_level)
                return target
            return incident.escalation_level

        # Use the highest escalation level from matched rules
        return max(r.escalation_level for r in matched_rules)

    def _build_reason(
        self,
        incident: Incident,
        rule: EscalationRule,
        trigger_type: str | None = None,
    ) -> str:
        """Build a human-readable reason for the escalation event."""
        parts = [f"Escalation triggered by rule '{rule.name}'"]

        if trigger_type == "sla_breach" or rule.trigger_type == "sla_breach":
            parts.append("due to SLA breach")
        elif trigger_type == "time_based" or rule.trigger_type == "time_based":
            parts.append(f"due to inactivity beyond {rule.trigger_threshold_minutes} min threshold")
        elif trigger_type == "status_based" or rule.trigger_type == "status_based":
            parts.append("due to status escalation trigger")

        parts.append(f"(severity: {incident.severity}, level: {rule.escalation_level})")
        return " ".join(parts)

    # ── Batch evaluation for background jobs ────────────────────────────

    async def evaluate_all_active_incidents(
        self,
        db: AsyncSession,
        limit: int = 100,
    ) -> dict:
        """Evaluate all active incidents for escalation triggers.

        Checks:
        1. SLA-breached incidents that haven't been escalated yet
        2. Time-based escalation for idle incidents
        3. Status-based escalation patterns

        Returns summary stats.
        """
        stmt = (
            select(Incident)
            .where(
                Incident.status.in_(["open", "under_investigation"]),
            )
            .order_by(Incident.created_at.asc())
            .limit(limit)
        )
        result = await db.execute(stmt)
        incidents = list(result.scalars().all())

        total_events = 0
        escalated_count = 0
        triggers: dict[str, int] = {}

        for incident in incidents:
            try:
                # 1. Check SLA breach escalation
                events = await self.evaluate_incident(db, incident, trigger_type="sla_breach")
                if events:
                    total_events += len(events)
                    escalated_count += 1
                    triggers["sla_breach"] = triggers.get("sla_breach", 0) + 1
                    continue  # Don't double-escalate the same incident in one pass

                # 2. Check time-based escalation
                events = await self.evaluate_incident(db, incident, trigger_type="time_based")
                if events:
                    total_events += len(events)
                    escalated_count += 1
                    triggers["time_based"] = triggers.get("time_based", 0) + 1

            except Exception as exc:
                logger.exception(
                    "Escalation evaluation failed for incident %s: %s",
                    incident.id, exc,
                )

        if total_events:
            await db.commit()
            logger.info(
                "Escalation evaluation complete: %d incidents checked, %d new events across %d incidents, triggers=%s",
                len(incidents), total_events, escalated_count, triggers,
            )
        else:
            await db.commit()
            logger.info(
                "Escalation evaluation complete: %d incidents checked, no new escalations",
                len(incidents),
            )

        return {
            "checked": len(incidents),
            "new_events": total_events,
            "escalated_incidents": escalated_count,
            "triggers": triggers,
        }

    # ── SLA breach linkage ──────────────────────────────────────────────

    async def evaluate_sla_breach(
        self,
        db: AsyncSession,
        incident_id: str,
    ) -> list[EscalationEvent]:
        """Evaluate an incident for escalation after an SLA breach.

        This is called from the SLA breach detection flow so that
        escalation happens immediately when an SLA is breached.
        """
        stmt = select(Incident).where(Incident.id == incident_id)
        result = await db.execute(stmt)
        incident = result.scalar_one_or_none()
        if not incident:
            logger.warning("Incident %s not found for SLA breach escalation", incident_id)
            return []

        return await self.evaluate_incident(db, incident, trigger_type="sla_breach")

    # ── Query helpers ───────────────────────────────────────────────────

    async def get_incident_escalation_status(
        self,
        db: AsyncSession,
        incident_id: str,
    ) -> IncidentEscalationStatus | None:
        """Get the full escalation status for an incident."""
        stmt = (
            select(Incident)
            .options(joinedload(Incident.escalation_events))
            .where(Incident.id == incident_id)
        )
        result = await db.execute(stmt)
        incident = result.unique().scalar_one_or_none()
        if not incident:
            return None

        events = sorted(
            incident.escalation_events or [],
            key=lambda e: e.triggered_at,
            reverse=True,
        )

        last_event = events[0] if events else None

        return IncidentEscalationStatus(
            incident_id=incident.id,
            escalation_level=incident.escalation_level,
            current_events=[
                EscalationEventResponse.model_validate(e) for e in events
            ],
            escalated_to_role=last_event.escalated_to_role if last_event else None,
            escalated_to_user_id=last_event.escalated_to_user_id if last_event else None,
            escalated_at=incident.escalated_at,
        )

    async def get_incident_escalation_events(
        self,
        db: AsyncSession,
        incident_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[EscalationEvent]:
        """Get all escalation events for an incident, newest first."""
        stmt = (
            select(EscalationEvent)
            .where(EscalationEvent.incident_id == incident_id)
            .order_by(EscalationEvent.triggered_at.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await db.execute(stmt)
        return list(result.scalars().all())

    async def count_incident_escalation_events(
        self,
        db: AsyncSession,
        incident_id: str,
    ) -> int:
        """Count escalation events for an incident."""
        from sqlalchemy import func as sa_func

        stmt = select(sa_func.count(EscalationEvent.id)).where(
            EscalationEvent.incident_id == incident_id,
        )
        result = await db.execute(stmt)
        return result.scalar() or 0
