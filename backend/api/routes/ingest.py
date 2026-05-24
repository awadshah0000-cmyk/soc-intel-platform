"""POST /api/routes/ingest — Ingestion endpoint.

Full pipeline:
1. Validate input via Pydantic
2. Normalize payload
3. Extract entities
4. Generate fingerprint
5. Correlate with existing incidents
6. Compute triage score
7. Persist alert + entities + incident
8. Return created alert

Failures are recorded in the Dead Letter Queue (DLQ) to ensure
no alerts are silently lost.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.alert import Alert
from models.user import User
from models.entity import AlertEntityMap, Entity
from models.incident import Incident
from schemas.alert import AlertDetail

from models.ioc import IOCResult

from services import (
    compute_triage_score,
    correlate_for_incident,
    build_fingerprint,
    extract_entities,
    normalize_event,
    ioc_checker_pipeline,
)
from services.dlq import record_dlq_entry
from services.scoring import ScoreInput
from services.auth import get_current_user, require_role
from api.routes.realtime import broadcast_alert_created

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes", tags=["ingestion"])


# ── Request schema ─────────────────────────────────────────────────────


class IngestPayload(BaseModel):
    """Accepted payload for the ingestion endpoint.

    This is RBAC-ready: the ``analyst_id`` field enables future
    attribution when auth middleware is added.
    """

    source: str = Field(
        ..., max_length=100, description="SIEM source (wazuh, splunk, elastic, qradar, generic)"
    )
    event_type: str = Field(
        ..., max_length=100, description="Type of security event"
    )
    severity: str = Field(
        "medium",
        pattern=r"^(low|medium|high|critical)$",
        description="Event severity level",
    )
    title: str | None = Field(None, max_length=500)
    raw_event: dict | None = Field(
        None, description="Raw SIEM payload (stored verbatim)"
    )


# ── Response schema ────────────────────────────────────────────────────


class IngestResponse(BaseModel):
    """Response returned after successful ingestion."""

    alert_id: str
    incident_id: str | None = None
    fingerprint: str
    priority_score: float | None = None
    triage_level: str | None = None
    entity_count: int = 0
    is_new_incident: bool = False

    model_config = {"json_schema_extra": {"example": {
        "alert_id": "uuid-...",
        "incident_id": "uuid-...",
        "fingerprint": "abc123...",
        "priority_score": 45.0,
        "triage_level": "medium",
        "entity_count": 3,
        "is_new_incident": True,
    }}}


# ── Endpoint ────────────────────────────────────────────────────────────


@router.post("/ingest", response_model=IngestResponse, status_code=201)
async def ingest_alert(
    payload: IngestPayload,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> IngestResponse:
    """Ingest a SIEM alert through the full operational pipeline.

    Returns the created alert ID, incident assignment, fingerprint, and
    triage score.

    On failure, the payload is recorded in the Dead Letter Queue.
    """
    try:
        return await _ingest_pipeline(payload, db)
    except Exception as exc:
        logger.exception("Ingestion failed for source=%s", payload.source)
        try:
            await record_dlq_entry(
                db,
                raw_payload=payload.model_dump(),
                source=payload.source,
                error=exc,
            )
            await db.commit()
        except Exception as dlq_err:
            logger.exception("Failed to record DLQ entry: %s", dlq_err)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Ingestion failed: {exc}",
        )
async def _ingest_pipeline(payload: IngestPayload, db: AsyncSession) -> IngestResponse:
    """Internal ingest pipeline — extracted so DLQ wrapping is clean."""
    # ── Step 1: Normalize ─────────────────────────────────────────────
    normalized = normalize_event(payload.model_dump())
    logger.info("Normalized event source=%s type=%s", normalized.source, normalized.event_type)

    # ── Step 2: Extract entities ──────────────────────────────────────
    extracted = extract_entities(normalized)
    logger.info("Extracted %d entities", len(extracted))

    # ── Step 3: Generate fingerprint ──────────────────────────────────
    fingerprint = build_fingerprint(normalized)
    logger.info("Generated fingerprint=%s", fingerprint)

    # ── Step 4: Persist entities (deduplicated) ───────────────────────
    entity_orm_map: list[Entity] = []
    for ext in extracted:
        stmt = select(Entity).where(
            Entity.value == ext.value,
            Entity.entity_type == ext.entity_type,
        ).limit(1)
        result = await db.execute(stmt)
        existing = result.scalar_one_or_none()

        if existing:
            # Update last_seen
            existing.last_seen = ext.last_seen or datetime.now(timezone.utc)
            entity_orm_map.append(existing)
        else:
            new_entity = Entity(
                value=ext.value,
                entity_type=ext.entity_type,
                first_seen=ext.first_seen or datetime.now(timezone.utc),
                last_seen=ext.last_seen or datetime.now(timezone.utc),
            )
            db.add(new_entity)
            entity_orm_map.append(new_entity)

    await db.flush()

    # ── Step 5: Create the Alert ──────────────────────────────────────
    alert = Alert(
        source=normalized.source,
        severity=normalized.severity,
        title=normalized.title,
        description=normalized.title,
        raw_data=normalized.raw_event,
        fingerprint=fingerprint,
        confidence_score=0.0,
    )
    db.add(alert)
    await db.flush()

    # ── Step 6: Link entities to alert ────────────────────────────────
    for ent in entity_orm_map:
        link = AlertEntityMap(alert_id=alert.id, entity_id=ent.id)
        db.add(link)

    await db.flush()

    # ── Step 7: Correlate with incidents ──────────────────────────────
    entity_ids = [e.id for e in entity_orm_map]
    correlation = await correlate_for_incident(
        db,
        fingerprint=fingerprint,
        entity_ids=entity_ids,
        event_timestamp=normalized.timestamp,
    )

    is_new_incident = correlation.is_new_incident
    incident: Incident | None = correlation.matched_incident

    if correlation.is_new_incident:
        # Create a new incident
        incident = Incident(
            title=normalized.title or f"Alert from {normalized.source}",
            severity=normalized.severity,
            description=normalized.title,
            status="open",
        )
        db.add(incident)
        await db.flush()
        logger.info("Created new incident id=%s", incident.id)

    # Link alert to incident
    alert.incident_id = incident.id
    alert.incident = incident

    # ── Step 8: IOC enrichment pipeline ───────────────────────────────
    ip_addresses = [e.value for e in entity_orm_map if e.entity_type == "ip"]
    hashes = [e.value for e in entity_orm_map if e.entity_type == "hash"]
    domains = [e.value for e in entity_orm_map if e.entity_type == "domain"]
    hostnames = [e.value for e in entity_orm_map if e.entity_type == "hostname"]

    ioc_results_list, ioc_verdict, ioc_confidence = await ioc_checker_pipeline(
        ip_addresses=ip_addresses,
        hashes=hashes,
        domains=domains,
        hostnames=hostnames,
    )

    # Persist IOC results
    has_malicious_ioc = ioc_verdict in ("malicious", "suspicious")
    for result in ioc_results_list:
        for source_result in result.source_results:
            ioc_record = IOCResult(
                alert_id=alert.id,
                ioc_value=result.ioc_value,
                source=source_result.source,
                verdict=source_result.verdict,
                confidence=source_result.confidence,
                raw_data=source_result.raw_data,
            )
            db.add(ioc_record)

    await db.flush()

    # ── Step 9: Compute triage score ──────────────────────────────────
    count_stmt = select(func.count(Alert.id)).where(Alert.incident_id == incident.id)
    count_result = await db.execute(count_stmt)
    alert_count = count_result.scalar() or 1

    scoring_input = ScoreInput(
        severity=normalized.severity,
        repeated_entity_count=len(extracted),
        ioc_present=has_malicious_ioc,
        event_frequency_last_hour=alert_count,
        incident_alert_count=alert_count,
    )
    score = compute_triage_score(scoring_input)
    alert.confidence_score = score.priority_score

    await db.commit()
    await db.refresh(alert)

    logger.info(
        "Ingested alert",
        extra={
            "event": "ingest.complete",
            "alert_id": alert.id,
            "incident_id": incident.id,
            "source": normalized.source,
            "severity": normalized.severity,
            "score": score.priority_score,
            "triage_level": score.triage_level,
            "ioc_verdict": ioc_verdict,
            "entity_count": len(extracted),
        },
    )

    # ── Step 10: Broadcast via WebSocket (fire-and-forget) ──────────
    try:
        await broadcast_alert_created(
            alert_id=alert.id,
            incident_id=incident.id,
            source=normalized.source,
            severity=normalized.severity,
            fingerprint=fingerprint,
            priority_score=score.priority_score,
            triage_level=score.triage_level,
            entity_count=len(extracted),
            is_new_incident=is_new_incident,
        )
    except Exception:
        logger.exception("WebSocket broadcast failed — alert still persisted")

    return IngestResponse(
        alert_id=alert.id,
        incident_id=incident.id,
        fingerprint=fingerprint,
        priority_score=score.priority_score,
        triage_level=score.triage_level,
        entity_count=len(extracted),
        is_new_incident=is_new_incident,
    )
