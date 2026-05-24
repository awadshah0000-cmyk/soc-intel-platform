"""GET /api/routes/investigation/{incident_id} — Investigation endpoint.

Single-call endpoint returning:
* incident
* linked alerts
* extracted entities with timeline
* triage score
* decisions
* enrichment placeholders
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from db.session import get_db
from models.alert import Alert
from models.user import User
from models.decision import Decision
from models.entity import AlertEntityMap, Entity
from models.incident import Incident, IncidentSummary

from schemas.incident import IncidentDetail
from services.auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes", tags=["investigation"])


@router.get("/investigation/{incident_id}", response_model=IncidentDetail)
async def get_investigation(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> IncidentDetail:
    """Retrieve full investigation context for a given incident.

    Returns incident detail with linked alerts, entities, decisions,
    summaries, and computed triage metadata — all in a single call.
    """
    # ── Fetch incident with relationships ─────────────────────────────
    stmt = (
        select(Incident)
        .where(Incident.id == incident_id)
        .options(
            selectinload(Incident.alerts).joinedload(Alert.entities),
            selectinload(Incident.alerts).joinedload(Alert.ioc_results),
            selectinload(Incident.alerts).joinedload(Alert.decisions),
            selectinload(Incident.decisions),
            selectinload(Incident.summaries),
        )
    )
    result = await db.execute(stmt)
    incident = result.unique().scalar_one_or_none()

    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident {incident_id} not found",
        )

    # ── Build response ─────────────────────────────────────────────────
    alerts_data: list[dict] = []
    all_entities: dict[str, dict] = {}

    for alert in incident.alerts:
        alert_dict = {
            "id": alert.id,
            "source": alert.source,
            "severity": alert.severity,
            "title": alert.title,
            "fingerprint": alert.fingerprint,
            "status": alert.status,
            "confidence_score": alert.confidence_score,
            "created_at": alert.created_at.isoformat() if alert.created_at else None,
        }
        alerts_data.append(alert_dict)

        # Collect entities from this alert
        for entity in alert.entities:
            if entity.value not in all_entities:
                all_entities[entity.value] = {
                    "id": entity.id,
                    "value": entity.value,
                    "entity_type": entity.entity_type,
                    "first_seen": entity.first_seen.isoformat() if entity.first_seen else None,
                    "last_seen": entity.last_seen.isoformat() if entity.last_seen else None,
                    "alert_ids": [],
                }
            all_entities[entity.value]["alert_ids"].append(alert.id)

    # Build entities list
    entities_data = sorted(all_entities.values(), key=lambda e: e["value"])

    # Compute an aggregate triage score from the highest-scoring alert
    max_score = max(
        (a.confidence_score or 0.0 for a in incident.alerts),
        default=0.0,
    )
    triage_level = "low"
    if max_score >= 80:
        triage_level = "critical"
    elif max_score >= 55:
        triage_level = "high"
    elif max_score >= 25:
        triage_level = "medium"

    return IncidentDetail(
        id=incident.id,
        title=incident.title,
        description=incident.description,
        status=incident.status,
        severity=incident.severity,
        confidence_score=incident.confidence_score,
        alert_count=len(incident.alerts),
        tags=incident.tags,
        alerts=alerts_data,
        entities=entities_data,
        summaries=[
            {
                "id": s.id,
                "summary_type": s.summary_type,
                "content": s.content,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in incident.summaries
        ],
        decisions=[
            {
                "id": d.id,
                "action": d.action,
                "analyst_id": d.analyst_id,
                "reason": d.reason,
                "created_at": d.created_at.isoformat() if d.created_at else None,
            }
            for d in incident.decisions
        ],
        triage_score=max_score,
        triage_level=triage_level,
        created_at=incident.created_at,
        updated_at=incident.updated_at,
    )
