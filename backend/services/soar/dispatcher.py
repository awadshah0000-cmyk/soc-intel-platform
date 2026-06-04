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
import ipaddress
import logging
import socket
import time
import random
from typing import Any
from urllib.parse import urlparse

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


# ── Runtime destination validation (DNS rebinding protection) ───────────


async def _resolve_and_validate_destination(url: str) -> str:
    """Resolve the URL's hostname and validate that all resolved IP addresses
    are globally routable.

    This is called **at dispatch time** (not at schema-creation time) to
    guard against DNS rebinding attacks — a hostname that resolved to a
    public IP when the action was created may later resolve to an internal
    IP when the webhook is dispatched.

    Returns:
        The first globally-routable resolved IP address, which callers can
        use to establish an IP-direct connection and eliminate the DNS
        TOCTOU race between validation and the actual HTTP request.

    Raises:
        ``ValueError`` if the host cannot be resolved or any resolved IP
        is not globally routable.
    """
    parsed = urlparse(url)
    host = parsed.hostname
    if not host:
        raise ValueError("No host in URL")

    try:
        loop = asyncio.get_running_loop()
        addrinfo = await loop.getaddrinfo(host, None)
    except socket.gaierror as e:
        raise ValueError(f"Could not resolve hostname '{host}': {e}")
    except OSError as e:
        raise ValueError(f"DNS resolution failed for '{host}': {e}")

    resolved_ips: list[str] = []
    blocked_ips: list[str] = []

    for family, _type, _proto, _canonname, sockaddr in addrinfo:
        ip = sockaddr[0]
        resolved_ips.append(ip)

        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            # Not a valid IP address — skip (shouldn't happen)
            continue

        if not addr.is_global:
            blocked_ips.append(ip)

    if blocked_ips:
        logger.warning(
            "SOAR destination validation blocked: url=%s host=%s "
            "resolved=%s blocked=%s",
            url, host, resolved_ips, blocked_ips,
        )
        raise ValueError(
            f"Destination resolves to non-internet-routable IP(s): "
            f"{', '.join(blocked_ips)} (hostname: {host})"
        )

    if not resolved_ips:
        raise ValueError(f"Could not resolve any IP address for hostname '{host}'")

    first_global_ip = resolved_ips[0]
    logger.debug(
        "SOAR destination validation passed: url=%s host=%s resolved=%s using=%s",
        url, host, resolved_ips, first_global_ip,
    )
    return first_global_ip


# ── Custom httpx transport: IP-direct connection ───────────────────────
#
# ``_IPDirectTransport`` is an ``httpx.AsyncHTTPTransport`` subclass that
# maps hostnames to pre-resolved IP addresses.  When ``handle_async_request``
# receives a request whose hostname is in its mapping, it rewrites the URL
# to use the resolved IP and passes the original hostname via:
#   * ``Host`` header  — so the upstream server knows which virtual host
#   * ``sni_hostname`` extension — so httpcore uses the original hostname
#     for TLS SNI and certificate verification
#
# This eliminates the DNS TOCTOU race entirely because the IP is resolved
# and validated once, then used directly for the TCP connection — httpx
# never resolves the hostname again.


class _IPDirectTransport(httpx.AsyncHTTPTransport):
    """AsyncHTTPTransport that connects to pre-resolved IPs instead of
    resolving hostnames at connection time, eliminating the DNS TOCTOU race.

    Args:
        hostname: The original hostname (e.g. ``"example.com"``).
        resolved_ip: The validated, globally-routable IP address.
        **kwargs: Additional arguments forwarded to ``AsyncHTTPTransport``.
    """

    def __init__(self, hostname: str, resolved_ip: str, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        # Internal mapping of hostname → resolved IP
        self._ip_map: dict[str, str] = {hostname: resolved_ip}

    def add_mapping(self, hostname: str, resolved_ip: str) -> None:
        """Register a hostname→IP mapping for a redirect target.

        Called by the redirect validator hook when a redirect target is
        validated, so that the follow-up request also uses IP-direct
        connection.
        """
        self._ip_map[hostname] = resolved_ip

    async def handle_async_request(
        self,
        request: httpx.Request,
    ) -> httpx.Response:
        original_host = request.url.host

        if original_host in self._ip_map:
            resolved_ip = self._ip_map[original_host]

            # Rewrite the URL to use the IP directly — no hostname
            # resolution needed by httpcore.
            # Preserve the explicit port if one was set.
            new_url = request.url.copy_with(
                host=resolved_ip,
                port=request.url.port,
            )

            # Preserve the original hostname for HTTP/1.1 Host header;
            # include the port if it is non-standard.
            headers = dict(request.headers)
            port = request.url.port
            if port and port not in (80, 443):
                headers["Host"] = f"{original_host}:{port}"
            else:
                headers["Host"] = original_host

            # Preserve existing extensions and inject sni_hostname so
            # httpcore uses the original hostname for TLS SNI and
            # certificate verification.
            extensions = dict(request.extensions) if request.extensions else {}
            extensions["sni_hostname"] = original_host

            new_request = httpx.Request(
                method=request.method,
                url=new_url,
                headers=headers,
                content=request.content,
                extensions=extensions,
            )
            return await super().handle_async_request(new_request)

        return await super().handle_async_request(request)


# ── Redirect validation hook for httpx ──────────────────────────────────
#
# This hook is attached to every ``httpx.AsyncClient`` used by the
# dispatcher.  It fires on **every** response received by the client,
# including intermediate redirect responses.  When the response is a
# redirect, we resolve and validate the target URL before allowing
# ``httpx`` to follow it.
#
# If validation fails, the hook raises ``ValueError``, which propagates
# through ``client.request()`` and is caught by the dispatch error
# handlers — the redirect is **not** followed.
#
# If validation succeeds AND a transport is provided, the hook registers
# the redirect target's hostname→IP mapping so the follow-up connection
# also uses IP-direct addressing (eliminating the TOCTOU race for every
# hop in a redirect chain).


def _make_redirect_validator(transport: _IPDirectTransport | None = None):
    """Return an async ``response`` hook that validates redirect targets.

    Args:
        transport: Optional ``_IPDirectTransport`` to register redirect
            target mappings for TOCTOU-free follow-up connections.

    Usage::

        async with httpx.AsyncClient(
            event_hooks={"response": [_make_redirect_validator(transport)]},
        ) as client:
            ...
    """
    async def _validate_redirect_hook(response: httpx.Response) -> None:
        # ``next_request`` is populated by httpx when the response is
        # a redirect (301, 302, 303, 307, 308) AND ``follow_redirects``
        # is enabled.
        if response.next_request is None:
            return

        target_url = str(response.next_request.url)
        logger.debug(
            "SOAR redirect validation: target=%s via status=%d",
            target_url, response.status_code,
        )

        # Resolve, validate, and get the resolved IP — raises ValueError
        # if the redirect target is internal (SSRF blocked).
        resolved_ip = await _resolve_and_validate_destination(target_url)

        # Register the mapping so the follow-up request uses IP-direct
        # connection (eliminates TOCTOU race for this redirect hop).
        if transport is not None:
            parsed = urlparse(target_url)
            host = parsed.hostname
            if host:
                transport.add_mapping(host, resolved_ip)

    return _validate_redirect_hook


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

        # ── Runtime destination validation + IP-direct transport ───
        # ``_resolve_and_validate_destination`` returns the resolved IP so
        # we can connect directly without httpx resolving the hostname
        # again (eliminates the DNS TOCTOU race).
        try:
            resolved_ip = await _resolve_and_validate_destination(action.webhook_url)
        except ValueError as e:
            return {
                "success": False,
                "response_status": None,
                "response_body": None,
                "error_message": str(e),
                "duration_ms": 0,
                "request_preview": {
                    "url": action.webhook_url,
                    "method": action.http_method,
                    "headers": scrub_sensitive_headers(final_headers),
                    "body": payload,
                },
            }

        # Build the transport once and share with the redirect hook
        webhook_host = urlparse(action.webhook_url).hostname or ""
        transport = _IPDirectTransport(webhook_host, resolved_ip)

        start_ms = int(time.monotonic() * 1000)
        error: str | None = None
        response_status: int | None = None
        response_body: str | None = None

        try:
            async with httpx.AsyncClient(
                transport=transport,
                timeout=action.timeout_seconds,
                follow_redirects=True,
                event_hooks={"response": [_make_redirect_validator(transport)]},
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

        # ── Runtime destination validation + IP-direct transport ───
        # ``_resolve_and_validate_destination`` returns the resolved IP so
        # we can connect directly without httpx resolving the hostname
        # again (eliminates the DNS TOCTOU race).
        try:
            resolved_ip = await _resolve_and_validate_destination(action.webhook_url)
        except ValueError as e:
            error_msg = str(e)
            logger.warning(
                "SOAR dispatch blocked: action=%s url=%s error=%s",
                action_name, action.webhook_url, error_msg,
            )
            # Create a log entry for the blocked attempt
            log_entry = SOARActionLog(
                action_id=action.id,
                incident_id=incident_id,
                trigger_event=trigger_event,
                webhook_url=action.webhook_url,
                http_method=action.http_method,
                request_headers=scrub_sensitive_headers(dict(action.headers) if action.headers else {}),
                request_body=payload,
                attempt_number=1,
                success=False,
                error_message=error_msg,
            )
            db.add(log_entry)
            await db.flush()

            # Update failure metrics
            trigger_key = trigger_event
            SOAR_DISPATCHES_TOTAL[trigger_key] = SOAR_DISPATCHES_TOTAL.get(trigger_key, 0) + 1
            SOAR_FAILURES_TOTAL[trigger_key] = SOAR_FAILURES_TOTAL.get(trigger_key, 0) + 1

            return {
                "action_name": action_name,
                "action_id": action.id,
                "trigger_event": trigger_event,
                "success": False,
                "attempts": 1,
                "error": error_msg,
            }

        webhook_host = urlparse(action.webhook_url).hostname or ""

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
            # ── Re-validate destination before EVERY attempt ─────────
            # This prevents DNS rebinding during the retry window:
            # an attacker could change the DNS record between the
            # initial validation and a delayed retry.
            if attempt > 1:
                try:
                    # Re-resolve and validate; update ``resolved_ip`` so
                    # the fresh transport created below uses the new IP.
                    resolved_ip = await _resolve_and_validate_destination(action.webhook_url)
                except ValueError as e:
                    error_msg = str(e)
                    logger.warning(
                        "SOAR retry blocked by destination validation: "
                        "action=%s url=%s attempt=%d error=%s",
                        action_name, action.webhook_url, attempt, error_msg,
                    )
                    # Create a log entry for this blocked retry
                    log_entry = SOARActionLog(
                        action_id=action.id,
                        incident_id=incident_id,
                        trigger_event=trigger_event,
                        webhook_url=action.webhook_url,
                        http_method=action.http_method,
                        request_headers=scrub_sensitive_headers(final_headers),
                        request_body=payload,
                        attempt_number=attempt,
                        success=False,
                        error_message=error_msg,
                    )
                    db.add(log_entry)
                    await db.flush()
                    last_error = error_msg
                    overall_success = False
                    # Abort remaining retries
                    break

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

            # Create a fresh IP-direct transport for this attempt.
            # We cannot reuse a transport across retries because httpx
            # closes the transport's connection pool when the client
            # context manager exits.
            attempt_transport = _IPDirectTransport(webhook_host, resolved_ip)

            start_ms = int(time.monotonic() * 1000)
            try:
                async with httpx.AsyncClient(
                    transport=attempt_transport,
                    timeout=action.timeout_seconds,
                    follow_redirects=True,
                    event_hooks={"response": [_make_redirect_validator(attempt_transport)]},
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

