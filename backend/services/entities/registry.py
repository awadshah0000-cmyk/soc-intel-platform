"""Entity registry — query, search, and pivot on entities.

Provides analyst-facing queries for:
* Searching entities by value or type
* Getting a full entity profile with linked alerts and incidents
* Entity timeline (chronological alert history)
"""

from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from models.alert import Alert
from models.entity import AlertEntityMap, Entity
from models.incident import Incident

logger = logging.getLogger(__name__)

# ── Search ─────────────────────────────────────────────────────────────


async def search_entities(
    db: AsyncSession,
    *,
    query: str | None = None,
    entity_type: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Entity], int]:
    """Search entities by value prefix and/or filter by type.

    Returns (entities, total_count) for pagination.
    """
    stmt = select(Entity)
    count_stmt = select(func.count(Entity.id))

    if query:
        stmt = stmt.where(Entity.value.ilike(f"%{query}%"))
        count_stmt = count_stmt.where(Entity.value.ilike(f"%{query}%"))
    if entity_type:
        stmt = stmt.where(Entity.entity_type == entity_type)
        count_stmt = count_stmt.where(Entity.entity_type == entity_type)

    # Get total count
    count_result = await db.execute(count_stmt)
    total = count_result.scalar() or 0

    # Fetch paginated results
    stmt = stmt.order_by(Entity.last_seen.desc().nullslast()).offset(offset).limit(limit)
    result = await db.execute(stmt)
    entities = list(result.scalars().all())

    return entities, total


# ── Profile ────────────────────────────────────────────────────────────


async def get_entity_profile(
    db: AsyncSession,
    entity_id: str,
) -> Entity | None:
    """Fetch a single entity with its linked alerts (eager-loaded)."""
    stmt = (
        select(Entity)
        .where(Entity.id == entity_id)
        .options(
            selectinload(Entity.alerts).selectinload(Alert.incident),
        )
    )
    result = await db.execute(stmt)
    return result.unique().scalar_one_or_none()


async def get_entity_by_value(
    db: AsyncSession,
    value: str,
    entity_type: str,
) -> Entity | None:
    """Fetch a single entity by its value + type."""
    stmt = select(Entity).where(
        Entity.value == value,
        Entity.entity_type == entity_type,
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


# ── Timeline ───────────────────────────────────────────────────────────


async def get_entity_timeline(
    db: AsyncSession,
    entity_id: str,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Alert], int]:
    """Get chronological alert history for an entity.

    Returns (alerts, total_count) sorted by created_at descending.
    """
    stmt = (
        select(Alert)
        .join(AlertEntityMap, AlertEntityMap.alert_id == Alert.id)
        .where(AlertEntityMap.entity_id == entity_id)
        .options(selectinload(Alert.incident))
    )
    count_stmt = (
        select(func.count(Alert.id))
        .join(AlertEntityMap, AlertEntityMap.alert_id == Alert.id)
        .where(AlertEntityMap.entity_id == entity_id)
    )

    count_result = await db.execute(count_stmt)
    total = count_result.scalar() or 0

    stmt = (
        stmt.order_by(Alert.created_at.desc().nullslast())
        .offset(offset)
        .limit(limit)
    )
    result = await db.execute(stmt)
    alerts = list(result.scalars().all())

    return alerts, total


# ── Incidents involving an entity ──────────────────────────────────────


async def get_entity_incidents(
    db: AsyncSession,
    entity_id: str,
) -> tuple[list[Incident], int]:
    """Get all distinct incidents involving this entity."""
    stmt = (
        select(Incident)
        .join(Alert, Alert.incident_id == Incident.id)
        .join(AlertEntityMap, AlertEntityMap.alert_id == Alert.id)
        .where(AlertEntityMap.entity_id == entity_id)
        .distinct()
        .order_by(Incident.created_at.desc().nullslast())
    )
    result = await db.execute(stmt)
    incidents = list(result.scalars().all())
    return incidents, len(incidents)
