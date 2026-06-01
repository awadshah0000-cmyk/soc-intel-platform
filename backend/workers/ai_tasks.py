"""Celery tasks for async AI enrichment.

These tasks are dispatched after alert ingestion to generate
non-authoritative AI summaries in the background.  They load the
full incident context, call ``generate_ai_summary()``, and persist
the result as an ``IncidentSummary`` with type ``"ai"``.

If the AI call fails, the error is logged but **never** raised —
AI enrichment is purely best-effort and must not block the pipeline.
"""

from __future__ import annotations

import asyncio
import logging

from workers.celery_app import celery_app
from core.config import settings

logger = logging.getLogger(__name__)


@celery_app.task(bind=True, max_retries=1, default_retry_delay=60, acks_late=False)
def enrich_ai_for_incident(
    self,
    incident_id: str,
    alert_id: str | None = None,
    source: str | None = None,
    severity: str | None = None,
    title: str | None = None,
    event_type: str | None = None,
    entities: list[dict] | None = None,
    ioc_verdict: str | None = None,
    ioc_details: list[dict] | None = None,
    incident_status: str | None = None,
    incident_alert_count: int = 1,
    triage_score: float | None = None,
    triage_level: str | None = None,
) -> dict:
    """Generate and persist an AI enrichment summary for an incident.

    This synchronous Celery task uses ``asyncio.run()`` to call the
    async ``generate_ai_summary()`` function, then persists the result
    as an ``IncidentSummary`` with type ``"ai"``.

    All parameters are optional — the service will work with whatever
    context is available and gracefully handle missing fields.

    Returns a dict with the outcome for observability purposes.
    """
    logger.info(
        "AI enrichment task started for incident=%s alert=%s",
        incident_id, alert_id,
    )

    try:
        # ── Build input ───────────────────────────────────────────────
        from services.ai.enrichment import AIEnrichmentInput, generate_ai_summary

        ai_input = AIEnrichmentInput(
            alert_id=alert_id,
            source=source,
            severity=severity,
            title=title,
            event_type=event_type,
            entities=entities or [],
            ioc_verdict=ioc_verdict,
            ioc_details=ioc_details or [],
            incident_title=title,
            incident_status=incident_status,
            incident_alert_count=incident_alert_count,
            triage_score=triage_score,
            triage_level=triage_level,
        )

        # ── Generate summary (async via asyncio.run) ─────────────────
        async def _generate() -> dict:
            result = await generate_ai_summary(ai_input)
            return {
                "summary": result.summary,
                "label": result.label,
                "disclaimer": result.disclaimer,
                "model_used": result.model_used,
                "tokens_used": result.tokens_used,
                "latency_ms": result.latency_ms,
                "error": result.error,
            }

        ai_output = asyncio.run(_generate())
        summary_text = ai_output.get("summary", "") or ""

        if ai_output.get("error") and not summary_text:
            logger.warning(
                "AI enrichment returned error for incident=%s: %s",
                incident_id, ai_output["error"],
            )
            return {"incident_id": incident_id, "success": False, "error": ai_output["error"]}

        # ── Include alert_id in output for persistence ───────────────
        ai_output["alert_id"] = alert_id

        # ── Persist to database ──────────────────────────────────────
        _persist_ai_summary(incident_id, summary_text, ai_output)

        logger.info(
            "AI enrichment complete for incident=%s model=%s tokens=%d latency=%dms",
            incident_id,
            ai_output.get("model_used", ""),
            ai_output.get("tokens_used", 0),
            ai_output.get("latency_ms", 0),
        )

        return {
            "incident_id": incident_id,
            "success": True,
            "tokens_used": ai_output.get("tokens_used", 0),
            "latency_ms": ai_output.get("latency_ms", 0),
        }

    except Exception as exc:
        logger.exception(
            "AI enrichment task failed for incident=%s: %s",
            incident_id, exc,
        )
        return {"incident_id": incident_id, "success": False, "error": str(exc)}


def _persist_ai_summary(
    incident_id: str,
    summary_text: str,
    ai_output: dict,
) -> None:
    """Persist the AI enrichment result to the database synchronously.

    Uses a new database session to avoid sharing the caller's session
    state.  This is safe because the summary write is a self-contained
    operation.
    """
    try:
        from db.session import async_session
        from models.incident import IncidentSummary
        from models.enrichment import EnrichedAlert

        async def _do_persist():
            async with async_session() as session:
                # Store as incident summary
                summary = IncidentSummary(
                    incident_id=incident_id,
                    summary_type="ai",
                    content=summary_text,
                )
                session.add(summary)
                await session.flush()

                # Record enrichment if we have an alert_id context
                alert_id = ai_output.get("alert_id")
                if alert_id:
                    enriched = EnrichedAlert(
                        alert_id=alert_id,
                        enrichment_type="ai",
                        data={
                            "summary": summary_text,
                            "label": ai_output.get("label", ""),
                            "disclaimer": ai_output.get("disclaimer", ""),
                            "model_used": ai_output.get("model_used", ""),
                            "tokens_used": ai_output.get("tokens_used", 0),
                            "latency_ms": ai_output.get("latency_ms", 0),
                        },
                        source="openrouter",
                        summary=summary_text,
                    )
                    session.add(enriched)

                await session.commit()

        asyncio.run(_do_persist())
        logger.debug("Persisted AI summary for incident=%s", incident_id)

    except Exception:
        logger.exception(
            "Failed to persist AI summary for incident=%s — summary was generated but not stored",
            incident_id,
        )
