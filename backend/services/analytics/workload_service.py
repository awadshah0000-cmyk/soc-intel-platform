"""Workload Analytics Service — enhanced analyst workload visibility.

Provides aggregated metrics for workforce management:

* **Open incidents per analyst** — current active load
* **Avg resolution time per analyst** — historical performance
* **SLA risk load** — how many incidents per analyst are at risk of breach
* **Workload heatmap** — severity breakdown per analyst
* **Risk indicators** — overloaded / normal / idle classification

All metrics are severity-filterable and computed in real time from the DB.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.incident import Incident
from models.user import User

logger = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────

ACTIVE_STATUSES = {"open", "under_investigation"}
RESOLVED_STATUSES = {"closed", "resolved"}

OVERLOAD_THRESHOLD = 10       # max active incidents before flagged overloaded
IDLE_THRESHOLD_HOURS = 48     # hours with no activity → idle classification
WARNING_SLA_PCT = 0.75        # 75% of SLA deadline elapsed → at risk


# ── Service ───────────────────────────────────────────────────────────


class WorkloadAnalyticsService:
    """Aggregates analyst workload and performance data."""

    def __init__(self, overload_threshold: int = OVERLOAD_THRESHOLD):
        self.overload_threshold = overload_threshold

    async def get_workload_analytics(
        self,
        db: AsyncSession,
        *,
        severity_filter: str | None = None,
        team_filter: str | None = None,
    ) -> list[dict]:
        """Compute enhanced workload analytics for all active analysts.

        Returns a list sorted by total_active descending, with each entry:
        ``{
            analyst_id, analyst_email, analyst_name, role,
            total_active, open_count, investigating_count,

            # Severity breakdown (heatmap data)
            severity_counts: {"critical": int, "high": int, ...},

            # Resolution performance
            avg_resolution_hours: float | None,
            resolved_count: int,

            # SLA risk
            active_within_sla: int,
            active_sla_at_risk: int,
            active_sla_breached: int,

            # Classification
            risk_level: "overloaded" | "normal" | "idle",
            is_overloaded: bool,
            is_idle: bool,
            last_active_at: str | None,
        }``
        """
        analysts = await self._get_active_analysts(db, team_filter)
        if not analysts:
            return []

        analyst_ids = [a.id for a in analysts]
        analyst_map = {a.id: a for a in analysts}

        # ── 1. Current incident load with severity breakdown ─────────
        heatmap = await self._compute_severity_heatmap(db, analyst_ids, severity_filter)

        # ── 2. Resolution performance ───────────────────────────────
        resolution_stats = await self._compute_resolution_stats(db, analyst_ids, severity_filter)

        # ── 3. SLA risk load ────────────────────────────────────────
        sla_risk = await self._compute_sla_risk(db, analyst_ids, severity_filter)

        # ── 4. Last activity (idle detection) ───────────────────────
        last_activity = await self._compute_last_activity(db, analyst_ids)

        # ── Assemble result ─────────────────────────────────────────
        result = []
        for aid in analyst_ids:
            user = analyst_map[aid]
            h = heatmap.get(aid, {"total_active": 0, "open_count": 0, "investigating_count": 0, "severity_counts": {}})
            r = resolution_stats.get(aid, {"avg_resolution_hours": None, "resolved_count": 0})
            sr = sla_risk.get(aid, {"within_sla": 0, "at_risk": 0, "breached": 0})
            la = last_activity.get(aid)

            total = h["total_active"]
            is_overloaded = total >= self.overload_threshold
            is_idle = self._is_idle(la)
            risk_level = "overloaded" if is_overloaded else ("idle" if is_idle else "normal")

            result.append({
                "analyst_id": aid,
                "analyst_email": user.email,
                "analyst_name": user.display_name,
                "role": user.role,
                "total_active": total,
                "open_count": h["open_count"],
                "investigating_count": h["investigating_count"],
                "severity_counts": h.get("severity_counts", {}),
                "avg_resolution_hours": r["avg_resolution_hours"],
                "resolved_count": r["resolved_count"],
                "active_within_sla": sr["within_sla"],
                "active_sla_at_risk": sr["at_risk"],
                "active_sla_breached": sr["breached"],
                "risk_level": risk_level,
                "is_overloaded": is_overloaded,
                "is_idle": is_idle,
                "last_active_at": la.isoformat() if la else None,
            })

        result.sort(key=lambda w: w["total_active"], reverse=True)
        return result

    # ── Internal: active analysts ────────────────────────────────────

    async def _get_active_analysts(
        self,
        db: AsyncSession,
        team_filter: str | None = None,
    ) -> Sequence[User]:
        """Fetch all active users with incident-handling roles."""
        stmt = (
            select(User)
            .where(
                User.role.in_(["analyst", "manager", "admin"]),
                User.is_active.is_(True),
            )
        )
        if team_filter:
            # team_filter maps to the user's role for now (extend with team column later)
            stmt = stmt.where(User.role == team_filter)

        result = await db.execute(stmt.order_by(User.created_at.asc()))
        return list(result.scalars().all())

    # ── Internal: severity heatmap ──────────────────────────────────

    async def _compute_severity_heatmap(
        self,
        db: AsyncSession,
        analyst_ids: list[str],
        severity_filter: str | None = None,
    ) -> dict[str, dict]:
        """Compute per-analyst active incident counts + severity breakdown.

        Returns ``{analyst_id: {total_active, open_count, investigating_count,
                                severity_counts: {critical: N, high: N, ...}}}``
        """
        if not analyst_ids:
            return {}

        stmt = (
            select(
                Incident.assigned_to,
                Incident.severity,
                Incident.status,
                func.count(Incident.id).label("cnt"),
            )
            .where(
                Incident.assigned_to.in_(analyst_ids),
                Incident.status.in_(ACTIVE_STATUSES),
            )
        )
        if severity_filter:
            stmt = stmt.where(Incident.severity == severity_filter)

        stmt = stmt.group_by(Incident.assigned_to, Incident.severity, Incident.status)
        result = await db.execute(stmt)
        rows = result.all()

        # Aggregate
        heatmap: dict[str, dict] = {}
        for aid in analyst_ids:
            heatmap[aid] = {
                "total_active": 0,
                "open_count": 0,
                "investigating_count": 0,
                "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            }

        for row in rows:
            aid = row.assigned_to
            sev = row.severity or "medium"
            cnt = int(row.cnt)

            h = heatmap.setdefault(aid, {
                "total_active": 0,
                "open_count": 0,
                "investigating_count": 0,
                "severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            })
            h["total_active"] += cnt
            if row.status == "open":
                h["open_count"] += cnt
            else:
                h["investigating_count"] += cnt
            if sev in h["severity_counts"]:
                h["severity_counts"][sev] += cnt

        return heatmap

    # ── Internal: resolution stats ──────────────────────────────────

    async def _compute_resolution_stats(
        self,
        db: AsyncSession,
        analyst_ids: list[str],
        severity_filter: str | None = None,
    ) -> dict[str, dict]:
        """Compute per-analyst avg resolution time and resolved count.

        Uses ``first_response_at`` → ``resolution_at`` as resolution
        duration, averaged across all resolved incidents.

        Returns ``{analyst_id: {avg_resolution_hours: float | None, resolved_count: int}}``
        """
        if not analyst_ids:
            return {}

        # We need both assigned_to and resolution_at to compute duration
        stmt = (
            select(
                Incident.assigned_to,
                (
                    func.extract("epoch", Incident.resolution_at)
                    - func.extract("epoch", Incident.first_response_at)
                ).label("duration_seconds"),
            )
            .where(
                Incident.assigned_to.in_(analyst_ids),
                Incident.status.in_(RESOLVED_STATUSES),
                Incident.resolution_at.isnot(None),
                Incident.first_response_at.isnot(None),
            )
        )
        if severity_filter:
            stmt = stmt.where(Incident.severity == severity_filter)

        result = await db.execute(stmt)
        rows = result.all()

        # Aggregate by analyst
        totals: dict[str, list[float]] = defaultdict(list)
        for row in rows:
            if row.duration_seconds is not None:
                totals[row.assigned_to].append(float(row.duration_seconds))

        stats: dict[str, dict] = {}
        for aid in analyst_ids:
            durations = totals.get(aid, [])
            if durations:
                avg_seconds = sum(durations) / len(durations)
                stats[aid] = {
                    "avg_resolution_hours": round(avg_seconds / 3600, 2),
                    "resolved_count": len(durations),
                }
            else:
                stats[aid] = {"avg_resolution_hours": None, "resolved_count": 0}

        return stats

    # ── Internal: SLA risk load ─────────────────────────────────────

    async def _compute_sla_risk(
        self,
        db: AsyncSession,
        analyst_ids: list[str],
        severity_filter: str | None = None,
    ) -> dict[str, dict]:
        """Compute SLA risk per analyst for active incidents.

        Classifies each active incident into:
        * **within_sla** — deadline not near (> 25% time remaining)
        * **at_risk** — deadline within 25% threshold
        * **breached** — SLA already breached

        Returns ``{analyst_id: {within_sla: int, at_risk: int, breached: int}}``
        """
        if not analyst_ids:
            return {}

        stmt = (
            select(
                Incident.assigned_to,
                Incident.sla_deadline_response,
                Incident.sla_deadline_resolution,
                Incident.sla_breached,
            )
            .where(
                Incident.assigned_to.in_(analyst_ids),
                Incident.status.in_(ACTIVE_STATUSES),
            )
        )
        if severity_filter:
            stmt = stmt.where(Incident.severity == severity_filter)

        result = await db.execute(stmt)
        rows = result.all()

        now = datetime.now(timezone.utc)
        risk: dict[str, dict] = {}
        for aid in analyst_ids:
        	risk[aid] = {"within_sla": 0, "at_risk": 0, "breached": 0}

        for row in rows:
            aid = row.assigned_to
            if row.sla_breached:
                risk[aid]["breached"] += 1
                continue

            # Determine the nearest deadline
            deadlines = [
                d for d in [row.sla_deadline_response, row.sla_deadline_resolution]
                if d is not None
            ]
            if not deadlines:
                risk[aid]["within_sla"] += 1
                continue

            nearest_deadline = min(deadlines)
            # Convert naive datetime (from SQLite) to aware for comparison
            if nearest_deadline.tzinfo is None:
                nearest_deadline = nearest_deadline.replace(tzinfo=timezone.utc)
            remaining = (nearest_deadline - now).total_seconds()

            if remaining <= 0:
                risk[aid]["breached"] += 1
            elif remaining < 3600:  # within 1 hour = at risk
                risk[aid]["at_risk"] += 1
            else:
                risk[aid]["within_sla"] += 1

        return risk

    # ── Internal: last activity ─────────────────────────────────────

    async def _compute_last_activity(
        self,
        db: AsyncSession,
        analyst_ids: list[str],
    ) -> dict[str, datetime | None]:
        """Find the most recent activity (updated_at) for each analyst's incidents.

        Returns ``{analyst_id: datetime | None}``.
        """
        if not analyst_ids:
            return {}

        stmt = (
            select(
                Incident.assigned_to,
                func.max(Incident.updated_at).label("last_active"),
            )
            .where(
                Incident.assigned_to.in_(analyst_ids),
                Incident.status.in_(ACTIVE_STATUSES),
            )
            .group_by(Incident.assigned_to)
        )
        result = await db.execute(stmt)
        rows = result.all()

        activity: dict[str, datetime | None] = {aid: None for aid in analyst_ids}
        for row in rows:
            if row.last_active is not None:
                activity[row.assigned_to] = row.last_active
        return activity

    @staticmethod
    def _is_idle(last_active: datetime | None) -> bool:
        """Determine if an analyst is idle (no activity in threshold hours)."""
        if last_active is None:
            return False  # no incidents → not idle (just unassigned)
        now = datetime.now(timezone.utc)
        # Make naive datetimes aware for comparison
        if last_active.tzinfo is None:
            last_active = last_active.replace(tzinfo=timezone.utc)
        elapsed = (now - last_active).total_seconds()
        return elapsed > IDLE_THRESHOLD_HOURS * 3600
