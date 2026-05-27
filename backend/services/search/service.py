"""Search service — full-text search across incidents, entities, alerts, and IOCs.

Design:
* Uses PostgreSQL ``to_tsvector`` / ``to_tsquery`` for full-text search
  when PostgreSQL is the backend, with SQLite ``LIKE`` fallback for dev.
* All queries are paginated via ``limit`` / ``offset``.
* Filters are composable (status, severity, entity_type, date range, etc.).
"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from models.alert import Alert
from models.entity import Entity
from models.incident import Incident
from models.ioc import IOCResult
from models.incident import Incident as _Incident

logger = logging.getLogger(__name__)


# ── PostgreSQL full-text search helpers ───────────────────────────────


def _ts_query(pattern: str) -> str:
    """Build a tsquery from a user search pattern."""
    # Escape and split into terms for prefix matching
    terms = pattern.strip().replace("'", "''").split()
    return " & ".join(f"'{t}':*" for t in terms) if terms else "'':*"


# ── Incident search ───────────────────────────────────────────────────


async def search_incidents(
    db: AsyncSession,
    *,
    query: str | None = None,
    status: str | None = None,
    severity: str | None = None,
    assigned_to: str | None = None,
    unassigned_only: bool = False,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Incident], int]:
    """Search incidents with full-text, filters, and pagination.

    Returns (incidents, total_count).
    """
    stmt = select(Incident)
    count_stmt = select(func.count(Incident.id))

    if query:
        # Use ILIKE for cross-DB compatibility (tsvector when on PG)
        pattern = f"%{query}%"
        where_clause = or_(
            Incident.title.ilike(pattern),
            Incident.description.ilike(pattern),
        )
        stmt = stmt.where(where_clause)
        count_stmt = count_stmt.where(where_clause)

    if status:
        stmt = stmt.where(Incident.status == status)
        count_stmt = count_stmt.where(Incident.status == status)

    if severity:
        stmt = stmt.where(Incident.severity == severity)
        count_stmt = count_stmt.where(Incident.severity == severity)

    if assigned_to:
        stmt = stmt.where(Incident.assigned_to == assigned_to)
        count_stmt = count_stmt.where(Incident.assigned_to == assigned_to)

    if unassigned_only:
        stmt = stmt.where(Incident.assigned_to.is_(None))
        count_stmt = count_stmt.where(Incident.assigned_to.is_(None))

    if date_from:
        stmt = stmt.where(Incident.created_at >= date_from)
        count_stmt = count_stmt.where(Incident.created_at >= date_from)

    if date_to:
        stmt = stmt.where(Incident.created_at <= date_to)
        count_stmt = count_stmt.where(Incident.created_at <= date_to)

    # Count
    count_result = await db.execute(count_stmt)
    total = count_result.scalar() or 0

    if total == 0:
        return [], 0

    # Sort
    sort_col = getattr(Incident, sort_by, Incident.created_at)
    order = sort_col.desc().nullslast() if sort_dir == "desc" else sort_col.asc().nullslast()
    stmt = stmt.order_by(order).offset(offset).limit(limit)

    result = await db.execute(stmt)
    incidents = list(result.scalars().all())

    return incidents, total


# ── Entity search ─────────────────────────────────────────────────────


async def search_entities(
    db: AsyncSession,
    *,
    query: str | None = None,
    entity_type: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Entity], int]:
    """Search entities with filtering and pagination.

    Returns (entities, total_count).
    """
    stmt = select(Entity)
    count_stmt = select(func.count(Entity.id))

    if query:
        pattern = f"%{query}%"
        where_clause = Entity.value.ilike(pattern)
        stmt = stmt.where(where_clause)
        count_stmt = count_stmt.where(where_clause)

    if entity_type:
        stmt = stmt.where(Entity.entity_type == entity_type)
        count_stmt = count_stmt.where(Entity.entity_type == entity_type)

    if date_from:
        stmt = stmt.where(Entity.last_seen >= date_from)
        count_stmt = count_stmt.where(Entity.last_seen >= date_from)

    if date_to:
        stmt = stmt.where(Entity.last_seen <= date_to)
        count_stmt = count_stmt.where(Entity.last_seen <= date_to)

    # Count
    count_result = await db.execute(count_stmt)
    total = count_result.scalar() or 0

    if total == 0:
        return [], 0

    stmt = stmt.order_by(Entity.last_seen.desc().nullslast()).offset(offset).limit(limit)

    result = await db.execute(stmt)
    entities = list(result.scalars().all())

    return entities, total


# ── IOC search ────────────────────────────────────────────────────────


async def search_iocs(
    db: AsyncSession,
    *,
    query: str | None = None,
    verdict: str | None = None,
    source: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[IOCResult], int]:
    """Search IOC results with filtering and pagination.

    Returns (iocs, total_count).
    """
    stmt = select(IOCResult)
    count_stmt = select(func.count(IOCResult.id))

    if query:
        pattern = f"%{query}%"
        where_clause = IOCResult.ioc_value.ilike(pattern)
        stmt = stmt.where(where_clause)
        count_stmt = count_stmt.where(where_clause)

    if verdict:
        stmt = stmt.where(IOCResult.verdict == verdict)
        count_stmt = count_stmt.where(IOCResult.verdict == verdict)

    if source:
        stmt = stmt.where(IOCResult.source == source)
        count_stmt = count_stmt.where(IOCResult.source == source)

    count_result = await db.execute(count_stmt)
    total = count_result.scalar() or 0

    if total == 0:
        return [], 0

    stmt = stmt.order_by(IOCResult.created_at.desc().nullslast()).offset(offset).limit(limit)

    result = await db.execute(stmt)
    iocs = list(result.scalars().all())

    return iocs, total


# ── Stale/unowned incidents ──────────────────────────────────────────


async def get_stale_incidents(
    db: AsyncSession,
    *,
    stale_hours: int = 24,
    status_filter: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Incident], int]:
    """Find incidents that haven't been updated in ``stale_hours``.

    Returns (incidents, total_count).
    """
    cutoff = func.now() - text(f"INTERVAL '{stale_hours} hours'")

    stmt = (
        select(Incident)
        .where(
            Incident.updated_at < cutoff,
            Incident.status.in_(["open", "under_investigation"]),
        )
    )
    count_stmt = (
        select(func.count(Incident.id))
        .where(
            Incident.updated_at < cutoff,
            Incident.status.in_(["open", "under_investigation"]),
        )
    )

    if status_filter:
        stmt = stmt.where(Incident.status == status_filter)
        count_stmt = count_stmt.where(Incident.status == status_filter)

    count_result = await db.execute(count_stmt)
    total = count_result.scalar() or 0

    if total == 0:
        return [], 0

    stmt = stmt.order_by(Incident.updated_at.asc()).offset(offset).limit(limit)

    result = await db.execute(stmt)
    incidents = list(result.scalars().all())

    return incidents, total


async def get_unassigned_incidents(
    db: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Incident], int]:
    """Find incidents with no analyst assigned."""
    stmt = (
        select(Incident)
        .where(
            Incident.assigned_to.is_(None),
            Incident.status.in_(["open", "under_investigation"]),
        )
        .order_by(Incident.created_at.asc())
    )
    count_stmt = (
        select(func.count(Incident.id))
        .where(
            Incident.assigned_to.is_(None),
            Incident.status.in_(["open", "under_investigation"]),
        )
    )

    count_result = await db.execute(count_stmt)
    total = count_result.scalar() or 0

    if total == 0:
        return [], 0

    stmt = stmt.offset(offset).limit(limit)
    result = await db.execute(stmt)
    incidents = list(result.scalars().all())

    return incidents, total


# ── Analyst workload ──────────────────────────────────────────────────


async def get_analyst_workload(
    db: AsyncSession,
    *,
    status_filter: str | None = None,
) -> list[dict]:
    """Get incident counts per analyst for workload visibility.

    Returns [{"analyst_id": str, "analyst_email": str, "open_count": int,
              "investigating_count": int, "total_count": int}, ...].
    """
    from models.user import User

    stmt = (
        select(
            Incident.assigned_to,
            func.count(Incident.id).label("total"),
            func.sum(
                case((Incident.status == "open", 1), else_=0)
            ).label("open_count"),
            func.sum(
                case((Incident.status == "under_investigation", 1), else_=0)
            ).label("investigating_count"),
        )
        .where(Incident.assigned_to.isnot(None))
        .group_by(Incident.assigned_to)
    )

    if status_filter:
        stmt = stmt.where(Incident.status == status_filter)

    result = await db.execute(stmt)
    rows = result.all()

    # Enrich with user email
    workload = []
    for row in rows:
        user_stmt = select(User).where(User.id == row.assigned_to)
        user_result = await db.execute(user_stmt)
        user = user_result.scalar_one_or_none()

        workload.append({
            "analyst_id": row.assigned_to,
            "analyst_email": user.email if user else "unknown",
            "analyst_name": user.display_name if user else "Unknown",
            "open_count": int(row.open_count or 0),
            "investigating_count": int(row.investigating_count or 0),
            "total_count": int(row.total or 0),
        })

    return sorted(workload, key=lambda w: w["total_count"], reverse=True)


# ── Helper for case statement (needed in workload query) ─────────────

from sqlalchemy import case as _case

# Re-export for clarity
case = _case
