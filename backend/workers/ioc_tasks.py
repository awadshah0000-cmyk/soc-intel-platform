"""Celery tasks for async IOC enrichment.

These tasks are called after an alert is ingested to check extracted
IOC values against threat intel sources and return the verdict.
"""

from __future__ import annotations

import asyncio
import logging

from services.ioc import (
    check_iocs_for_alert,
    determine_consensus_verdict,
    extract_ioc_values_from_entities,
)

from workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def enrich_iocs_for_alert(
    self,
    alert_id: str,
    ip_addresses: list[str] | None = None,
    hashes: list[str] | None = None,
    domains: list[str] | None = None,
    hostnames: list[str] | None = None,
) -> dict:
    """Check IOC values for an alert and return results.

    Uses ``asyncio.run`` to call the async IOC pipeline from this
    synchronous Celery task. Runs all source checks in parallel.
    """
    logger.info("IOC enrichment started for alert=%s", alert_id)

    # Extract checkable IOC values
    ioc_values = extract_ioc_values_from_entities(
        ip_addresses=ip_addresses,
        hashes=hashes,
        domains=domains,
        hostnames=hostnames,
    )

    if not ioc_values:
        logger.info("No IOC values to check for alert=%s", alert_id)
        return {"alert_id": alert_id, "ioc_checked": 0, "verdict": "clean"}

    # Check each IOC value against sources (async via asyncio.run)
    async def _run_checks():
        return await check_iocs_for_alert(ioc_values)

    results = asyncio.run(_run_checks())
    verdict, confidence = determine_consensus_verdict(results)

    logger.info(
        "IOC enrichment complete for alert=%s verdict=%s confidence=%s iocs=%d",
        alert_id,
        verdict,
        confidence,
        len(ioc_values),
    )

    return {
        "alert_id": alert_id,
        "ioc_checked": len(ioc_values),
        "verdict": verdict,
        "confidence": confidence,
        "results": [
            {
                "ioc_value": r.ioc_value,
                "consensus_verdict": r.consensus_verdict,
                "consensus_confidence": r.consensus_confidence,
                "sources_checked": r.sources_checked,
            }
            for r in results
        ],
    }
