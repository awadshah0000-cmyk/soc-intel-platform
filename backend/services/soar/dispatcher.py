"""SOARActionDispatcher — evaluates trigger events and dispatches configured webhooks.

Design:
1. On each trigger event (decision or escalation), ``evaluate_and_dispatch()``
   queries all active ``SOARAction`` records matching that trigger.
2. For each matching action, the dispatcher builds the payload via template
   substitution, fires the webhook, and retries on failure.
3. Every attempt (initial + retries) is logged to ``SOARActionLog``.
4. The dispatch is fire-and-forget — the caller does not wait for completion,
   but the per-attempt result is still captured in the response.

The dispatcher uses ``asyncio.create_task`` for fire-and-forget execution
so that the caller (e.g., the decision endpoint) can return immediately
without blocking on external HTTP calls.
"""

from __future__ import annotations

import asyncio
import logging
import time
import random
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from models.soar_action import SOARAction, SOARActionLog
from services.audit.service import AuditService
from services.soar.template import (
    build_template_context,
    render_template,
    scrub_sensitive_headers,
    scrub_sensitive_body_fields,
    REDACTED_PLACEHOLDER,
)

logger = logging.getLogger(__name__)

# ── Metrics stub (expand when Prometheus metrics are added) ───────────

SOAR_DISPATCHES_TOTAL: dict[str, int] = {}
SOAR_FAILURES_TOTAL: dict[str, int] = {}


class SOARActionDispatcher:
    """Evaluates trigger events and dispatches matching SOAR actions."""

    # ── Public API ─────────────────────────────────────────────────────

    async def evaluate_and_dispatch(
        self,
        db: AsyncSession,
        *,
        trigger_event: str,
        incident_id: str,
        context: dict[str, Any],
    ) -> list[dict]:
        """Find all active actions matching ``trigger_event`` and dispatch them.

        Args:
            db: Database session.
            trigger_event: The event that occurred (e.g. ``"decision.escalate"``).
            incident_id: The incident that triggered the evaluation.
            context: A dict with incident, decision, escalation, analyst, and extra keys.
                See ``build_template_context()`` for the expected shape.

        Returns:
            A list of dispatch results, one per matching action. Each result
            contains at minimum ``{"action_name": str, "action_id": str,
            "trigger_event": str, "success": bool}``.
        """
        actions = await self._get_matching_actions(db, trigger_event)
        if not actions:
            logger.debug(
                "SOAR: no active actions for trigger_event=%s incident=%s",
                trigger_event, incident_id,
            )
            return []

        results: list[dict] = []
        for action in actions:
            result = await self._dispatch_action(
                db, action, incident_id, trigger_event, context,
            )
            results.append(result)

        return results

    async def test_action(
        self,
        action: SOARAction,
        context: dict[str, Any] | None = None,
    ) -> dict:
        """Execute a test dispatch for a SOAR action without saving logs.

        Uses dummy values for any missing template variables.
        Returns a preview of what would be sent and the real HTTP result.

        This is used by the ``POST /soar/actions/{id}/test`` endpoint.
        """
        # Build a test context with sensible defaults
        test_context = build_template_context(
            incident={
                "id": "__test_incident__",
                "title": "Test Incident",
                "description": "This is a test incident for SOAR action verification",
                "severity": "high",
                "status": "open",
                "confidence_score": 75.0,
                "assigned_to": "",
                "entities": [],
                "ioc_verdict": "",
                "url": "",
            },
            decision={
                "action": "test",
                "reason": "SOAR action test execution",
                "analyst_id": "__test_analyst__",
            },
            analyst={
                "id": "__test_analyst__",
                "email": "analyst@soc.local",
                "display_name": "Test Analyst",
            },
            extra=context or {},
        )

        # Build payload
        payload = render_template(action.template, test_context)
        final_headers = dict(action.headers) if action.headers else {}

        start_ms = int(time.monotonic() * 1000)
        error: str | None = None
        response_status: int | None = None
        response_body: str | None = None

        try:
            async with httpx.AsyncClient(
                timeout=action.timeout_seconds,
                follow_redirects=True,
            ) as client:
                resp = await client.request(
                    method=action.http_method,
                    url=action.webhook_url,
                    json=payload,
                    headers=final_headers,
                )
                response_status = resp.status_code
                response_body = resp.text[:10000]
                resp.raise_for_status()
        except httpx.TimeoutException:
            error = "Request timed out"
        except httpx.HTTPStatusError as e:
            error = f"HTTP {e.response.status_code}: {e.response.text[:500]}"
            response_status = e.response.status_code
            response_body = e.response.text[:10000]
        except Exception as e:
            error = f"Request failed: {e}"

        duration_ms = int(time.monotonic() * 1000) - start_ms

        return {
            "success": error is None,
            "response_status": response_status,
            "response_body": response_body,
            "error_message": error,
            "duration_ms": duration_ms,
            "request_preview": {
                "url": action.webhook_url,
                "method": action.http_method,
                "headers": scrub_sensitive_headers(final_headers),
                "body": payload,
            },
        }

    # ── Internal helpers ───────────────────────────────────────────────

    async def _get_matching_actions(
        self,
        db: AsyncSession,
        trigger_event: str,
    ) -> list[SOARAction]:
        """Query all active SOAR actions matching a trigger event."""
        stmt = select(SOARAction).where(
            SOARAction.is_active.is_(True),
            SOARAction.trigger_event == trigger_event,
        ).order_by(SOARAction.created_at.asc())
        result = await db.execute(stmt)
        return list(result.scalars().all())

    async def _dispatch_action(
        self,
        db: AsyncSession,
        action: SOARAction,
        incident_id: str,
        trigger_event: str,
        context: dict[str, Any],
    ) -> dict:
        """Dispatch a single SOAR action with retry logic.

        Returns a result dict immediately and logs asynchronously.
        """
        action_name = action.name

        # Build execution context
        exec_context = build_template_context(
            incident=context.get("incident"),
            decision=context.get("decision"),
            escalation=context.get("escalation"),
            analyst=context.get("analyst"),
            extra=context.get("extra"),
        )

        # Build payload and headers
        payload = render_template(action.template, exec_context)
        final_headers = dict(action.headers) if action.headers else {}

        log_entry = SOARActionLog(
            action_id=action.id,
            incident_id=incident_id,
            trigger_event=trigger_event,
            webhook_url=action.webhook_url,
            http_method=action.http_method,
            request_headers=scrub_sensitive_headers(final_headers),
            request_body=payload,
            attempt_number=1,
        )
        db.add(log_entry)
        await db.flush()

        # Execute with retries
        max_retries = action.max_retries
        delay = action.retry_delay_seconds
        overall_success = False
        last_error: str | None = None
        last_status: int | None = None
        last_body: str | None = None
        total_duration_ms = 0

        for attempt in range(1, max_retries + 2):  # +1 for the initial attempt
            if attempt > 1:
                # Create a new log entry for the retry
                log_entry = SOARActionLog(
                    action_id=action.id,
                    incident_id=incident_id,
                    trigger_event=trigger_event,
                    webhook_url=action.webhook_url,
                    http_method=action.http_method,
                    request_headers=scrub_sensitive_headers(final_headers),
                    request_body=payload,
                    attempt_number=attempt,
                )
                db.add(log_entry)
                await db.flush()

            start_ms = int(time.monotonic() * 1000)
            try:
                async with httpx.AsyncClient(
                    timeout=action.timeout_seconds,
                    follow_redirects=True,
                ) as client:
                    resp = await client.request(
                        method=action.http_method,
                        url=action.webhook_url,
                        json=payload,
                        headers=final_headers,
                    )
                    duration_ms = int(time.monotonic() * 1000) - start_ms
                    total_duration_ms += duration_ms

                    last_status = resp.status_code
                    last_body = resp.text[:10000]

                    if resp.is_success:
                        overall_success = True
                        # Update the log entry
                        log_entry.success = True
                        log_entry.response_status = last_status
                        if last_body and len(last_body) < 10000:
                            # Scrub sensitive fields before persisting to logs
                            scrubbed = scrub_sensitive_body_fields(
                                {"_raw": last_body}
                            )
                            log_entry.response_body = (
                                scrubbed.get("_raw", "") if scrubbed else last_body
                            )
                        else:
                            scrubbed = scrub_sensitive_body_fields(
                                {"_raw": last_body} if last_body else None
                            )
                            log_entry.response_body = (
                                scrubbed.get("_raw", "") if scrubbed else (last_body or "")
                            )
                        log_entry.duration_ms = duration_ms
                        await db.flush()
                        break
                    else:
                        log_entry.response_status = last_status
                        log_entry.response_body = last_body
                        log_entry.duration_ms = duration_ms
                        log_entry.success = False
                        last_error = f"HTTP {last_status}: {last_body[:500] if last_body else ''}"
                        log_entry.error_message = last_error
                        await db.flush()

            except httpx.TimeoutException:
                duration_ms = int(time.monotonic() * 1000) - start_ms
                total_duration_ms += duration_ms
                last_error = "Request timed out"
                log_entry.error_message = last_error
                log_entry.duration_ms = duration_ms
                await db.flush()

            except httpx.HTTPStatusError as e:
                duration_ms = int(time.monotonic() * 1000) - start_ms
                total_duration_ms += duration_ms
                last_status = e.response.status_code
                last_body = e.response.text[:10000]
                last_error = f"HTTP {last_status}: {last_body[:500] if last_body else ''}"
                log_entry.error_message = last_error
                log_entry.response_status = last_status
                log_entry.duration_ms = duration_ms
                await db.flush()

            except Exception as e:
                duration_ms = int(time.monotonic() * 1000) - start_ms
                total_duration_ms += duration_ms
                last_error = f"Request failed: {e}"
                log_entry.error_message = last_error
                log_entry.duration_ms = duration_ms
                await db.flush()

            # If we've exhausted attempts, stop
            if attempt > max_retries:
                break

            # Wait before retrying (exponential backoff with jitter)
            jitter = random.uniform(0.5, 1.5)
            await asyncio.sleep(delay * (2 ** (attempt - 2)) * jitter)

        # Update metrics
        trigger_key = trigger_event
        SOAR_DISPATCHES_TOTAL[trigger_key] = SOAR_DISPATCHES_TOTAL.get(trigger_key, 0) + 1
        if not overall_success:
            SOAR_FAILURES_TOTAL[trigger_key] = SOAR_FAILURES_TOTAL.get(trigger_key, 0) + 1

        if overall_success:
            logger.info(
                "SOAR dispatch succeeded: action=%s trigger=%s incident=%s attempts=%d",
                action_name, trigger_event, incident_id,
                log_entry.attempt_number if not overall_success else attempt,
            )
        else:
            logger.warning(
                "SOAR dispatch failed: action=%s trigger=%s incident=%s error=%s",
                action_name, trigger_event, incident_id, last_error,
            )

        return {
            "action_name": action_name,
            "action_id": action.id,
            "trigger_event": trigger_event,
            "success": overall_success,
            "attempts": attempt,
            "error": last_error,
        }

