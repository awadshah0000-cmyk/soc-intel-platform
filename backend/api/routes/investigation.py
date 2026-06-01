"""GET /api/routes/investigation/{incident_id} — Investigation endpoint.

Single-call endpoint returning:
* incident
* linked alerts
* extracted entities with timeline
* triage score
* decisions
* AI enrichment summaries (lazy-generated on first view)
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
from schemas.auth import UserListItem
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

    # ── AI enrichment (lazy generation on first view) ─────────────────
    _ensure_ai_enrichment(incident, db)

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

    # Resolve assignee details
    assigned_to_user: UserListItem | None = None
    if incident.assigned_to:
        assignee_stmt = select(User).where(User.id == incident.assigned_to)
        assignee_result = await db.execute(assignee_stmt)
        assignee = assignee_result.scalar_one_or_none()
        if assignee:
            assigned_to_user = UserListItem(
                id=assignee.id,
                email=assignee.email,
                display_name=assignee.display_name,
                role=assignee.role,
            )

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
        assigned_to=assigned_to_user.model_dump() if assigned_to_user else None,
        assigned_at=incident.assigned_at,
        triage_score=max_score,
        triage_level=triage_level,
        created_at=incident.created_at,
        updated_at=incident.updated_at,
    )


# ── AI enrichment helper ──────────────────────────────────────────────


def _ensure_ai_enrichment(incident: Incident, db: AsyncSession) -> None:
    """Generate AI enrichment if no ``ai``-type summary exists yet.

    This is a best-effort, fire-and-forget operation.  If the incident
    already has an AI summary (generated during ingest or by a prior
    investigation view), this is a no-op.

    Otherwise, the Celery task ``enrich_ai_for_incident`` is dispatched
    to generate the summary in the background.  The result will be
    available on the **next** investigation fetch.

    If Celery dispatch fails, a warning is logged — the investigation
    response is always returned successfully regardless.
    """
    # Check if AI summary already exists
    for summary in incident.summaries:
        if summary.summary_type == "ai":
            return  # Already enriched

    # No AI summary — dispatch Celery task
    try:
        from workers.ai_tasks import enrich_ai_for_incident

        # Gather context from the first alert (best-effort)
        first_alert = incident.alerts[0] if incident.alerts else None
        entities_data = []
        ioc_verdict = None
        ioc_details = []
        triage_score = None
        triage_level = None

        if first_alert:
            entities_data = [
                {"entity_type": e.entity_type, "value": e.value}
                for e in first_alert.entities
            ]
            if first_alert.ioc_results:
                verdicts = [r.verdict for r in first_alert.ioc_results if r.verdict]
                ioc_verdict = max(set(verdicts), key=verdicts.count) if verdicts else None
                ioc_details = [
                    {
                        "ioc_value": r.ioc_value,
                        "consensus_verdict": r.verdict,
                        "consensus_confidence": r.confidence,
                    }
                    for r in first_alert.ioc_results
                ]
            if first_alert.confidence_score is not None:
                triage_score = first_alert.confidence_score
                if triage_score >= 80:
                    triage_level = "critical"
                elif triage_score >= 55:
                    triage_level = "high"
                elif triage_score >= 25:
                    triage_level = "medium"
                else:
                    triage_level = "low"

        enrich_ai_for_incident.delay(
            incident_id=incident.id,
            alert_id=first_alert.id if first_alert else None,
            source=first_alert.source if first_alert else None,
            severity=incident.severity,
            title=incident.title,
            event_type=first_alert.source if first_alert else None,
            entities=entities_data,
            ioc_verdict=ioc_verdict,
            ioc_details=ioc_details,
            incident_status=incident.status,
            incident_alert_count=len(incident.alerts),
            triage_score=triage_score,
            triage_level=triage_level,
        )
        logger.debug(
            "Dispatched Celery AI enrichment for incident=%s", incident.id,
        )
    except Exception:
        logger.exception(
            "Failed to dispatch AI enrichment for incident=%s",
            incident.id,
        )
