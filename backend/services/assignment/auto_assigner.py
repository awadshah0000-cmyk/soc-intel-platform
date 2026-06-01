"""AutoAssigner — intelligent incident assignment automation.

Assigns incidents to analysts based on:
1. **Workload balancing** — fewest active (open + investigating) incidents first
2. **Severity awareness** — critical/high incidents prefer senior roles
3. **Skill matching** — if analysts have skill tags, match against incident type
4. **Round-robin fallback** — when workloads are equal

Also supports:
- Real-time workload queries
- Reassignment on analyst overload
- Configurable max workload threshold
"""

from __future__ import annotations

import hashlib
import logging
from collections import defaultdict
from datetime import datetime, timezone
from typing import Sequence

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.incident import Incident
from models.user import User

logger = logging.getLogger(__name__)

# ── Default thresholds ────────────────────────────────────────────────

DEFAULT_MAX_WORKLOAD = 10        # Max active incidents per analyst before flagged as overloaded
DEFAULT_SEVERITY_PREFERENCE = {
    "critical": ["admin", "manager"],
    "high": ["manager", "analyst"],
    "medium": ["analyst"],
    "low": ["analyst"],
}

SEVERITY_WEIGHTS = {
    "critical": 3,
    "high": 2,
    "medium": 1,
    "low": 0,
}

ACTIVE_STATUSES = {"open", "under_investigation"}


class AutoAssigner:
    """Handles intelligent incident assignment for the SOC platform."""

    def __init__(
        self,
        max_workload: int = DEFAULT_MAX_WORKLOAD,
        severity_preference: dict[str, list[str]] | None = None,
    ):
        self.max_workload = max_workload
        self.severity_preference = severity_preference or DEFAULT_SEVERITY_PREFERENCE

    # ── Public API ────────────────────────────────────────────────────

    async def assign_incident(
        self,
        db: AsyncSession,
        incident: Incident,
    ) -> str | None:
        """Auto-assign an incident to the best-fit analyst.

        Returns the selected ``analyst_id`` or ``None`` if no suitable
        analyst is found (e.g. all are overloaded).
        """
        if incident.assigned_to:
            logger.info("Incident %s already assigned to %s — skipping auto-assign", incident.id, incident.assigned_to)
            return incident.assigned_to

        severity = incident.severity or "medium"
        preferred_roles = self.severity_preference.get(severity, ["analyst"])

        # 1. Get active analysts
        analysts = await self._get_eligible_analysts(db, preferred_roles)
        if not analysts:
            # Fall back to ALL analysts (any role)
            analysts = await self._get_all_analysts(db)
        if not analysts:
            logger.warning("No analysts available to assign incident %s", incident.id)
            return None

        analyst_ids = [a.id for a in analysts]

        # 2. Compute current workloads (open + investigating incidents)
        workloads = await self._compute_workloads(db, analyst_ids)

        # 3. Filter out overloaded analysts
        available = {aid: w for aid, w in workloads.items() if w < self.max_workload}
        if not available:
            # All analysts overloaded — assign to the least loaded anyway
            logger.warning("All analysts overloaded — assigning incident %s to least loaded", incident.id)
            available = workloads

        # 4. Prefer analysts with matching skills (if incident has tags)
        #    Currently User model has no skill field, so this is a no-op hook
        matched = await self._match_skills(db, list(available.keys()), incident)
        if matched:
            # Among matched, pick the least loaded
            matched_workloads = {aid: available[aid] for aid in matched if aid in available}
            if matched_workloads:
                available = matched_workloads

        # 5. Pick the least-loaded analyst (break ties via round-robin)
        min_load = min(available.values())
        least_loaded = [aid for aid, w in available.items() if w == min_load]

        if len(least_loaded) == 1:
            chosen_id = least_loaded[0]
        else:
            # Round-robin among tied analysts
            chosen_id = self._round_robin_select(least_loaded, incident.id)

        # 6. Assign
        now = datetime.now(timezone.utc)
        incident.assigned_to = chosen_id
        incident.assigned_at = now

        logger.info(
            "Auto-assigned incident %s (severity=%s) to analyst %s (workload=%d)",
            incident.id, severity, chosen_id, workloads.get(chosen_id, 0),
        )
        return chosen_id

    async def get_workloads(
        self,
        db: AsyncSession,
    ) -> list[dict]:
        """Get current workload for all analysts.

        Returns a list of dicts sorted by total active incidents descending:
        ``[{analyst_id, analyst_email, analyst_name, role, open_count,
           investigating_count, total_active, is_overloaded}, ...]``
        """
        analysts = await self._get_all_analysts(db)
        if not analysts:
            return []

        analyst_ids = [a.id for a in analysts]
        workloads = await self._compute_workloads(db, analyst_ids)

        # Build analyst lookup
        analyst_map = {a.id: a for a in analysts}

        # Compute detailed breakdown
        details = await self._compute_workload_details(db, analyst_ids)

        # Enrich with user details
        result = []
        for aid in analyst_ids:
            user = analyst_map.get(aid)
            detail = details.get(aid, {"open_count": 0, "investigating_count": 0, "total_active": 0})
            total = detail["total_active"]
            result.append({
                "analyst_id": aid,
                "analyst_email": user.email if user else "unknown",
                "analyst_name": user.display_name if user else "Unknown",
                "role": user.role if user else "unknown",
                "open_count": detail["open_count"],
                "investigating_count": detail["investigating_count"],
                "total_active": total,
                "is_overloaded": total >= self.max_workload,
            })

        # Sort by total_active descending
        result.sort(key=lambda w: w["total_active"], reverse=True)
        return result

    async def reassign_incident(
        self,
        db: AsyncSession,
        incident_id: str,
        reason: str = "analyst_overloaded",
    ) -> dict | None:
        """Reassign an incident from an overloaded analyst to a less loaded one.

        Returns dict with ``{incident_id, old_assignee, new_assignee, reason}``
        or ``None`` if the incident is unassigned or no better analyst found.
        """
        stmt = select(Incident).where(Incident.id == incident_id)
        result = await db.execute(stmt)
        incident = result.scalar_one_or_none()

        if not incident:
            logger.warning("Reassign: incident %s not found", incident_id)
            return None

        old_assignee = incident.assigned_to
        if not old_assignee:
            logger.info("Reassign: incident %s is unassigned — running auto-assign", incident_id)
            new_id = await self.assign_incident(db, incident)
            if new_id:
                return {
                    "incident_id": incident_id,
                    "old_assignee": None,
                    "new_assignee": new_id,
                    "reason": reason,
                }
            return None

        # Check if the current assignee is overloaded or if a better match exists
        workloads = await self._compute_workloads(db, [old_assignee])
        current_load = workloads.get(old_assignee, 0)

        if current_load < self.max_workload and reason == "analyst_overloaded":
            logger.info(
                "Reassign: analyst %s is not overloaded (load=%d) — skipping",
                old_assignee, current_load,
            )
            return None

        # Find a less-loaded analyst
        all_analysts = await self._get_all_analysts(db)
        other_ids = [a.id for a in all_analysts if a.id != old_assignee]
        if not other_ids:
            logger.warning("Reassign: no other analysts available")
            return None

        other_workloads = await self._compute_workloads(db, other_ids)

        # Find an analyst with lower workload
        candidates = [(aid, w) for aid, w in other_workloads.items() if w < current_load]
        if not candidates:
            # Pick the least loaded even if not strictly lower
            candidates = sorted(other_workloads.items(), key=lambda x: x[1])

        if candidates:
            new_assignee = candidates[0][0]
        else:
            logger.warning("Reassign: no suitable replacement found for incident %s", incident_id)
            return None

        now = datetime.now(timezone.utc)
        incident.assigned_to = new_assignee
        incident.assigned_at = now

        logger.info(
            "Reassigned incident %s from analyst %s to %s (reason=%s)",
            incident_id, old_assignee, new_assignee, reason,
        )
        return {
            "incident_id": incident_id,
            "old_assignee": old_assignee,
            "new_assignee": new_assignee,
            "reason": reason,
        }

    # ── Internal helpers ──────────────────────────────────────────────

    async def _get_eligible_analysts(
        self,
        db: AsyncSession,
        preferred_roles: list[str],
    ) -> Sequence[User]:
        """Get active analysts whose role is in the preferred list."""
        stmt = (
            select(User)
            .where(
                User.role.in_(preferred_roles),
                User.is_active.is_(True),
            )
            .order_by(User.created_at.asc())
        )
        result = await db.execute(stmt)
        return list(result.scalars().all())

    async def _get_all_analysts(self, db: AsyncSession) -> Sequence[User]:
        """Get all active analyst/manager/admin users."""
        stmt = (
            select(User)
            .where(
                User.role.in_(["analyst", "manager", "admin"]),
                User.is_active.is_(True),
            )
            .order_by(User.created_at.asc())
        )
        result = await db.execute(stmt)
        return list(result.scalars().all())

    async def _compute_workloads(
        self,
        db: AsyncSession,
        analyst_ids: list[str],
    ) -> dict[str, int]:
        """Compute total active incident count per analyst.

        Returns ``{analyst_id: count, ...}`` where count is the number
        of open + under_investigation incidents assigned to that analyst.
        """
        if not analyst_ids:
            return {}

        stmt = (
            select(
                Incident.assigned_to,
                func.count(Incident.id).label("active_count"),
            )
            .where(
                Incident.assigned_to.in_(analyst_ids),
                Incident.status.in_(ACTIVE_STATUSES),
            )
            .group_by(Incident.assigned_to)
        )
        result = await db.execute(stmt)

        workloads: dict[str, int] = {}
        for row in result.all():
            workloads[row.assigned_to] = int(row.active_count)

        # Ensure all analysts are in the result (even those with 0)
        for aid in analyst_ids:
            if aid not in workloads:
                workloads[aid] = 0

        return workloads

    async def _compute_workload_details(
        self,
        db: AsyncSession,
        analyst_ids: list[str],
    ) -> dict[str, dict]:
        """Compute detailed workload breakdown per analyst (single query).

        Returns ``{analyst_id: {"open_count": int, "investigating_count": int, "total_active": int}}``.
        Uses a single query with CASE/SUM for efficiency.
        """
        if not analyst_ids:
            return {}

        from sqlalchemy import case as sa_case

        stmt = (
            select(
                Incident.assigned_to,
                func.sum(
                    sa_case((Incident.status == "open", 1), else_=0)
                ).label("open_count"),
                func.sum(
                    sa_case((Incident.status == "under_investigation", 1), else_=0)
                ).label("investigating_count"),
            )
            .where(
                Incident.assigned_to.in_(analyst_ids),
                Incident.status.in_(ACTIVE_STATUSES),
            )
            .group_by(Incident.assigned_to)
        )
        result = await db.execute(stmt)

        details: dict[str, dict] = {}
        for aid in analyst_ids:
            details[aid] = {"open_count": 0, "investigating_count": 0, "total_active": 0}

        for row in result.all():
            oc = int(row.open_count or 0)
            ic = int(row.investigating_count or 0)
            details[row.assigned_to] = {
                "open_count": oc,
                "investigating_count": ic,
                "total_active": oc + ic,
            }

        return details

    async def _match_skills(
        self,
        db: AsyncSession,
        analyst_ids: list[str],
        incident: Incident,
    ) -> list[str]:
        """Match analysts to incident by skill tags (not yet implemented).

        TODO: When the User model gains a ``skills`` column, implement
        filtering here so analysts whose skill tags overlap with the
        incident's type/tags are preferred.

        Currently returns ``analyst_ids`` unchanged.
        """
        return analyst_ids

    def _round_robin_select(self, candidate_ids: list[str], incident_id: str) -> str:
        """Select from tied candidates using a deterministic hash-based round-robin.

        Uses ``hashlib.md5`` for a deterministic seed across interpreter restarts
        (unlike Python's built-in ``hash()`` which is randomized by PYTHONHASHSEED).
        This ensures the same incident always gets the same assignment (idempotent),
        while distributing evenly across candidates.
        """
        sorted_ids = sorted(candidate_ids)
        # Deterministic hash: first 8 bytes of MD5 as an integer
        digest = hashlib.md5(incident_id.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:8], "big") % len(sorted_ids)
        return sorted_ids[idx]
