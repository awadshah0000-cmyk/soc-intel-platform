"""Incident triage queue — list, filter, sort, and paginate incidents.

Provides the analyst-facing queue of incidents that need attention.
Supports filtering by status/severity, sorting by multiple fields,
and pagination.
"""

from __future__ import annotations

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from models.alert import Alert
from models.entity import AlertEntityMap
from models.decision import Decision
from models.incident import Incident

# ── Sort configuration ────────────────────────────────────────────────

VALID_SORT_BY = {
    "created_at",
    "updated_at",
    "severity",
    "confidence_score",
    "alert_count",
}

VALID_SORT_DIR = {"asc", "desc"}

SEVERITY_ORDER = case(
    (Incident.severity == "critical", 0),
    (Incident.severity == "high", 1),
    (Incident.severity == "medium", 2),
    (Incident.severity == "low", 3),
    else_=4,
)

VALID_STATUSES = {"open", "under_investigation", "escalated", "closed"}
VALID_SEVERITIES = {"low", "medium", "high", "critical"}


async def list_incidents(
    db: AsyncSession,
    *,
    status: str | None = None,
    severity: str | None = None,
    search: str | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[dict], int]:
    """List incidents with filtering, sorting, and pagination.

    Returns (items, total_count) where each item is a pre-formatted
    dict with incident summary + computed fields (alert_count,
    top_severity, latest_alert_at, last_decision, entity_count).
    """
    # ── Base query — always use scalars() for clean ORM objects ─────
    base = select(Incident)
    count_base = select(func.count(Incident.id))

    if status:
        if status not in VALID_STATUSES:
            raise ValueError(
                f"Invalid status '{status}'. "
                f"Must be one of: {', '.join(sorted(VALID_STATUSES))}"
            )
        base = base.where(Incident.status == status)
        count_base = count_base.where(Incident.status == status)

    if severity:
        if severity not in VALID_SEVERITIES:
            raise ValueError(
                f"Invalid severity '{severity}'. "
                f"Must be one of: {', '.join(sorted(VALID_SEVERITIES))}"
            )
        base = base.where(Incident.severity == severity)
        count_base = count_base.where(Incident.severity == severity)

    if search:
        pattern = f"%{search}%"
        base = base.where(Incident.title.ilike(pattern))
        count_base = count_base.where(Incident.title.ilike(pattern))

    # ── Sorting ───────────────────────────────────────────────────────
    sort_by = sort_by if sort_by in VALID_SORT_BY else "created_at"
    sort_dir = sort_dir if sort_dir in VALID_SORT_DIR else "desc"

    if sort_by == "severity":
        order_col = SEVERITY_ORDER
    elif sort_by == "confidence_score":
        order_col = Incident.confidence_score
    elif sort_by == "alert_count":
        # For alert_count sorting, use a subquery in ORDER BY only
        # (without add_columns) so scalars() still returns clean models
        alert_count_subq = (
            select(Alert.incident_id, func.count(Alert.id).label("cnt"))
            .group_by(Alert.incident_id)
            .subquery()
        )
        base = base.outerjoin(
            alert_count_subq,
            Incident.id == alert_count_subq.c.incident_id,
        )
        order_col = alert_count_subq.c.cnt
    else:
        order_col = Incident.created_at

    if sort_dir == "desc":
        base = base.order_by(order_col.desc().nullslast())
    else:
        base = base.order_by(order_col.asc().nullslast())

    # ── Count total ───────────────────────────────────────────────────
    count_result = await db.execute(count_base)
    total = count_result.scalar() or 0

    if total == 0:
        return [], 0

    # ── Fetch paginated incidents (scalars = clean ORM objects) ─────
    base = (
        base
        .options(
            selectinload(Incident.alerts).load_only(
                Alert.id, Alert.severity, Alert.created_at
            ),
            selectinload(Incident.decisions).load_only(
                Decision.id, Decision.action, Decision.analyst_id,
                Decision.reason, Decision.created_at,
            ),
        )
        .offset(offset)
        .limit(limit)
    )

    result = await db.execute(base)
    incidents: list[Incident] = list(result.scalars().unique().all())

    if not incidents:
        return [], total

    # ── Compute entity counts via separate query ──────────────────────
    # Avoids add_columns which breaks scalars() output
    incident_ids = [inc.id for inc in incidents]
    entity_count_query = (
        select(
            Alert.incident_id,
            func.count(func.distinct(AlertEntityMap.entity_id)).label("entity_count"),
        )
        .join(AlertEntityMap, AlertEntityMap.alert_id == Alert.id)
        .where(Alert.incident_id.in_(incident_ids))
        .group_by(Alert.incident_id)
    )
    entity_count_result = await db.execute(entity_count_query)
    entity_counts: dict[str, int] = {
        row.incident_id: row.entity_count
        for row in entity_count_result
    }

    # ── Build response items ──────────────────────────────────────────
    items = [
        _build_incident_item(
            inc,
            entity_count=entity_counts.get(inc.id, 0),
        )
        for inc in incidents
    ]

    return items, total


def _build_incident_item(incident: Incident, entity_count: int = 0) -> dict:
    """Format a single incident into a queue item dict."""
    alerts = incident.alerts or []
    decisions = incident.decisions or []

    alert_count = len(alerts)

    # Compute top severity from linked alerts
    severity_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    top_severity = "low"
    for a in alerts:
        if a.severity and severity_rank.get(a.severity, 99) < severity_rank.get(top_severity, 99):
            top_severity = a.severity

    # Latest alert timestamp
    latest_alert_at = None
    if alerts:
        valid_times = [a.created_at for a in alerts if a.created_at]
        if valid_times:
            latest_alert_at = max(valid_times).isoformat()

    # Last decision
    last_decision = None
    if decisions:
        valid_decisions = [d for d in decisions if d.created_at]
        if valid_decisions:
            latest = max(valid_decisions, key=lambda d: d.created_at)
            last_decision = {
                "action": latest.action,
                "analyst_id": latest.analyst_id,
                "reason": latest.reason,
                "created_at": latest.created_at.isoformat() if latest.created_at else None,
            }

    return {
        "id": incident.id,
        "title": incident.title,
        "description": incident.description,
        "status": incident.status,
        "severity": incident.severity,
        "confidence_score": incident.confidence_score or 0.0,
        "alert_count": alert_count,
        "entity_count": entity_count,
        "top_severity": top_severity,
        "last_decision": last_decision,
        "latest_alert_at": latest_alert_at,
        "created_at": incident.created_at.isoformat() if incident.created_at else None,
        "updated_at": incident.updated_at.isoformat() if incident.updated_at else None,
    }
