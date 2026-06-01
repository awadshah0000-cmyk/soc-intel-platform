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
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status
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
from services.correlation.correlator import release_correlation_lock
from services.dlq import record_dlq_entry
from services.scoring import ScoreInput
from services.auth import get_current_user, require_role
from api.routes.realtime import broadcast_alert_created
from core.config import settings
from services.ratelimit import limiter
from services.notification import get_notification_service
from services.timeline import TimelineService
from services.sla.service import SLAService
from services.assignment import AutoAssigner
from services.observability import (
    INGEST_ALERTS_TOTAL,
    INGEST_DURATION_SECONDS,
    INGEST_NEW_INCIDENTS_TOTAL,
    PIPELINE_STEP_DURATION_SECONDS,
    track_duration,
)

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
@limiter.limit(settings.rate_limit_ingest)
async def ingest_alert(
    request: Request,
    payload: IngestPayload = Body(),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> IngestResponse:
    """Ingest a SIEM alert through the full operational pipeline.

    Returns the created alert ID, incident assignment, fingerprint, and
    triage score.

    On failure, the payload is recorded in the Dead Letter Queue.
    """
    ingest_start = time.monotonic()
    result: IngestResponse | None = None
    try:
        result = await _ingest_pipeline(payload, db)
        INGEST_ALERTS_TOTAL.labels(
            source=payload.source, severity=payload.severity, result="success"
        ).inc()
        return result
    except HTTPException:
        INGEST_ALERTS_TOTAL.labels(
            source=payload.source, severity=payload.severity, result="error"
        ).inc()
        raise
    except Exception as exc:
        INGEST_ALERTS_TOTAL.labels(
            source=payload.source, severity=payload.severity, result="error"
        ).inc()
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
    finally:
        # Record duration regardless of success/failure
        INGEST_DURATION_SECONDS.labels(source=payload.source).observe(
            time.monotonic() - ingest_start
        )
async def _ingest_pipeline(payload: IngestPayload, db: AsyncSession) -> IngestResponse:
    """Internal ingest pipeline — extracted so DLQ wrapping is clean."""
    # ── Step 1: Normalize ─────────────────────────────────────────────
    async with track_duration(PIPELINE_STEP_DURATION_SECONDS, {"step": "normalization"}):
        normalized = normalize_event(payload.model_dump())
    logger.info("Normalized event source=%s type=%s", normalized.source, normalized.event_type)

    # ── Step 2: Extract entities ──────────────────────────────────────
    async with track_duration(PIPELINE_STEP_DURATION_SECONDS, {"step": "entity_extraction"}):
        extracted = extract_entities(normalized)
    logger.info("Extracted %d entities", len(extracted))

    # ── Step 3: Generate fingerprint ──────────────────────────────────
    async with track_duration(PIPELINE_STEP_DURATION_SECONDS, {"step": "fingerprint"}):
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

    # ══ Lock acquisition + critical section under try/finally ═══════
    # The try/finally ensures the correlation lock is released on BOTH
    # success and failure, preventing deadlocks on the fingerprint.
    #
    # The correlation call (which acquires the lock) is INSIDE the try
    # so that if it raises after acquiring the lock, the finally block
    # still runs release_correlation_lock().
    try:
        # ── Step 7: Correlate with incidents ─────────────────────────
        async with track_duration(PIPELINE_STEP_DURATION_SECONDS, {"step": "correlation"}):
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
            INGEST_NEW_INCIDENTS_TOTAL.labels(severity=normalized.severity).inc()
            logger.info("Created new incident id=%s", incident.id)

            # ── Assign SLA policy based on severity ───────────────────
            sla_service = SLAService()
            try:
                await sla_service.assign_policy_for_incident(db, incident)
                await db.flush()
            except Exception:
                logger.exception("Failed to assign SLA policy for new incident %s", incident.id)

            # ── Auto-assign to best-fit analyst ───────────────────────
            assigner = AutoAssigner()
            try:
                assigned_to = await assigner.assign_incident(db, incident)
                if assigned_to:
                    await db.flush()
                    logger.info(
                        "Auto-assigned new incident %s to analyst %s",
                        incident.id, assigned_to,
                    )
            except Exception:
                logger.exception("Failed to auto-assign incident %s", incident.id)

        # Link alert to incident
        alert.incident_id = incident.id
        alert.incident = incident

        # ── Step 8: IOC enrichment pipeline ───────────────────────────
        async with track_duration(PIPELINE_STEP_DURATION_SECONDS, {"step": "ioc"}):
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

        # ── Step 9: Compute triage score ──────────────────────────────
        async with track_duration(PIPELINE_STEP_DURATION_SECONDS, {"step": "scoring"}):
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

        # ── Timeline: record incident.created ────────────────────────
        timeline = TimelineService()
        try:
            await timeline.record_event(
                db,
                incident_id=incident.id,
                actor_id=None,
                event_type="incident.created",
                title=f"Incident created via {normalized.source} alert",
                description=normalized.title,
                metadata={
                    "source": normalized.source,
                    "severity": normalized.severity,
                    "alert_id": alert.id,
                    "fingerprint": fingerprint,
                    "score": score.priority_score,
                    "triage_level": score.triage_level,
                },
            )
        except Exception:
            logger.exception("Failed to record timeline event for incident.created")

        await db.commit()
    finally:
        # Release the correlation lock on both success and failure.
        # PostgreSQL advisory locks auto-release on commit/rollback;
        # SQLite in-process locks must be explicitly released here.
        release_correlation_lock(db, fingerprint)
    # ══ Lock released ══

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

    # ── Step 10: Dispatch Celery AI enrichment (fire-and-forget) ──────
    async with track_duration(PIPELINE_STEP_DURATION_SECONDS, {"step": "ai_enrichment"}):
        try:
            from workers.ai_tasks import enrich_ai_for_incident

            enrich_ai_for_incident.delay(
                incident_id=incident.id,
                alert_id=alert.id,
                source=normalized.source,
                severity=normalized.severity,
                title=normalized.title,
                event_type=normalized.event_type,
                entities=[{"entity_type": e.entity_type, "value": e.value} for e in extracted],
                ioc_verdict=ioc_verdict,
                ioc_details=[
                    {
                        "ioc_value": r.ioc_value,
                        "consensus_verdict": r.consensus_verdict,
                        "consensus_confidence": r.consensus_confidence,
                    }
                    for r in ioc_results_list
                ],
                incident_status=incident.status,
                incident_alert_count=alert_count,
                triage_score=score.priority_score,
                triage_level=score.triage_level,
            )
        except Exception:
            logger.exception("Celery AI enrichment dispatch failed — alert still persisted")

    # ── Step 11: Dispatch Celery IOC enrichment (fire-and-forget) ──────
    async with track_duration(PIPELINE_STEP_DURATION_SECONDS, {"step": "celery_dispatch"}):
        try:
            from workers.ioc_tasks import enrich_iocs_for_alert

            enrich_iocs_for_alert.delay(
                alert_id=alert.id,
                ip_addresses=ip_addresses,
                hashes=hashes,
                domains=domains,
                hostnames=hostnames,
            )
        except Exception:
            logger.exception("Celery IOC dispatch failed — IOC results from sync path are available")

    # ── Step 12: Broadcast via WebSocket (fire-and-forget) ──────────
    async with track_duration(PIPELINE_STEP_DURATION_SECONDS, {"step": "ws_broadcast"}):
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

    # ── Notification triggers (best-effort, fire-and-forget) ──────────
    async with track_duration(PIPELINE_STEP_DURATION_SECONDS, {"step": "notification"}):
        try:
            notifier = get_notification_service()
            if is_new_incident and score.triage_level == "critical":
                await notifier.notify_critical_incident(
                    db,
                    incident_id=incident.id,
                    title=normalized.title or "",
                    severity=normalized.severity,
                    score=score.priority_score,
                    entity_count=len(extracted),
                )
            if ioc_verdict == "malicious":
                for r in ioc_results_list:
                    if r.consensus_verdict == "malicious" and r.consensus_confidence and r.consensus_confidence > 0.7:
                        await notifier.notify_ioc_high_confidence(
                            db,
                            ioc_value=r.ioc_value,
                            verdict=r.consensus_verdict,
                            confidence=r.consensus_confidence,
                            incident_id=incident.id,
                        )
        except Exception:
            logger.exception("Notification dispatch failed (best-effort)")

    return IngestResponse(
        alert_id=alert.id,
        incident_id=incident.id,
        fingerprint=fingerprint,
        priority_score=score.priority_score,
        triage_level=score.triage_level,
        entity_count=len(extracted),
        is_new_incident=is_new_incident,
    )
