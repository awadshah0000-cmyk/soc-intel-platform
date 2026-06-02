"""NotificationService — coordinates providers, throttling, and event-driven dispatch.

Design:
* ``NotificationService`` is instantiated once at startup and configured with
  available providers (Slack, Email, etc.).
* ``notify()`` handles dispatch to all providers, dedup, throttling, and logging.
* Event triggers are integrated into route handlers (ingest, incidents, decisions).
* Throttling uses a simple in-memory sliding window: max N notifications of the
  same ``(event_type, target_id)`` per ``window_seconds``.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.notification_log import NotificationLog
from services.notification.providers import (
    NotificationProvider,
    create_providers,
)
from services.observability import NOTIFICATIONS_TOTAL, NOTIFICATIONS_BY_EVENT

logger = logging.getLogger(__name__)


@dataclass
class NotificationThrottleState:
    """Per-event-type throttle tracking."""

    # Key: (event_type, target_id) -> list of timestamps
    history: dict[tuple[str, str | None], list[float]] = field(default_factory=dict)


class NotificationService:
    """Centralized notification dispatch with throttling and dedup."""

    def __init__(
        self,
        providers: dict[str, NotificationProvider] | None = None,
        throttle_window_seconds: int = 300,  # 5 minutes
        max_per_window: int = 3,
    ) -> None:
        self._providers = providers or {}
        self._throttle = NotificationThrottleState()
        self._throttle_window = throttle_window_seconds
        self._max_per_window = max_per_window

    # ── Public API ─────────────────────────────────────────────────────

    async def notify(
        self,
        db: AsyncSession,
        *,
        event_type: str,
        title: str,
        body: str,
        target_type: str | None = None,
        target_id: str | None = None,
        providers: list[str] | None = None,
        channels: dict[str, str] | None = None,
        metadata: dict | None = None,
        force: bool = False,
    ) -> list[dict]:
        """Dispatch a notification to all configured providers.

        Args:
            db: Database session (for logging).
            event_type: Machine-readable event type.
            title: Short notification title.
            body: Notification body text.
            target_type: Entity type (e.g. "incident").
            target_id: Entity ID.
            providers: Subset of providers to use (None = all).
            channels: Per-provider channel override
                        (e.g. {"slack": "#alerts", "email": "soc@example.com"}).
            metadata: Additional structured context.
            force: Skip throttling check.

        Returns:
            List of dispatch results ``{"provider": str, "success": bool,
            "error": str | None}``.
        """
        # ── Record event type metric ───────────────────────────────────
        NOTIFICATIONS_BY_EVENT.labels(event_type=event_type).inc()

        # ── Throttle check ────────────────────────────────────────────
        if not force and not self._check_throttle(event_type, target_id):
            logger.debug(
                "Notification throttled: %s target=%s/%s",
                event_type, target_type, target_id,
            )
            NOTIFICATIONS_TOTAL.labels(provider="throttle", status="throttled").inc()
            return [{"provider": "throttle", "success": True, "error": "Throttled (duplicate suppressed)"}]

        NOTIFICATIONS_TOTAL.labels(provider="dispatch", status="attempt").inc()

        targets = providers or list(self._providers.keys())
        results: list[dict] = []

        for provider_name in targets:
            provider = self._providers.get(provider_name)
            if not provider:
                results.append({
                    "provider": provider_name,
                    "success": False,
                    "error": f"Provider '{provider_name}' not configured",
                })
                continue

            channel = (channels or {}).get(provider_name)
            success, error = await provider.send(
                title=title,
                body=body,
                channel=channel,
                metadata=metadata,
            )

            # ── Persist to notification_log ───────────────────────────
            log_entry = NotificationLog(
                event_type=event_type,
                target_type=target_type,
                target_id=target_id,
                provider=provider_name,
                channel=channel,
                title=title,
                body=body,
                success=success,
                error_message=error,
                freeform_metadata=metadata,
            )
            db.add(log_entry)

            results.append({
                "provider": provider_name,
                "success": success,
                "error": error,
            })

            status = "success" if success else "error"
            NOTIFICATIONS_TOTAL.labels(provider=provider_name, status=status).inc()

            if success:
                logger.info(
                    "Notification sent: %s via %s target=%s/%s",
                    event_type, provider_name, target_type, target_id,
                )
            else:
                logger.warning(
                    "Notification failed: %s via %s target=%s/%s error=%s",
                    event_type, provider_name, target_type, target_id, error,
                )

        await db.flush()
        return results

    # ── Event-specific helpers ────────────────────────────────────────

    async def notify_critical_incident(
        self,
        db: AsyncSession,
        *,
        incident_id: str,
        title: str,
        severity: str,
        score: float,
        entity_count: int,
    ) -> list[dict]:
        """Notify for a critical incident creation."""
        return await self.notify(
            db,
            event_type="incident.critical",
            title=f"🚨 CRITICAL: {title[:100]}",
            body=(
                f"Severity: {severity}\n"
                f"Priority Score: {score}\n"
                f"Entities: {entity_count}\n"
                f"Incident ID: {incident_id}"
            ),
            target_type="incident",
            target_id=incident_id,
            metadata={
                "severity": severity,
                "priority_score": str(score),
                "entity_count": str(entity_count),
                "incident_id": incident_id,
            },
        )

    async def notify_escalation(
        self,
        db: AsyncSession,
        *,
        incident_id: str,
        title: str,
        action: str,
        reason: str | None,
        analyst: str,
    ) -> list[dict]:
        """Notify when an incident is escalated."""
        return await self.notify(
            db,
            event_type="incident.escalated",
            title=f"⚠️ Escalated: {title[:100]}",
            body=(
                f"Action: {action}\n"
                f"Reason: {reason or 'No reason provided'}\n"
                f"Analyst: {analyst}\n"
                f"Incident ID: {incident_id}"
            ),
            target_type="incident",
            target_id=incident_id,
            metadata={
                "action": action,
                "reason": reason or "",
                "analyst": analyst,
                "incident_id": incident_id,
            },
        )

    async def notify_ingestion_failure(
        self,
        db: AsyncSession,
        *,
        source: str,
        error: str,
        dlq_id: str | None = None,
    ) -> list[dict]:
        """Notify when ingestion fails."""
        return await self.notify(
            db,
            event_type="ingestion.failure",
            title=f"⚠️ Ingestion Failure: {source}",
            body=f"Source: {source}\nError: {error}\nDLQ ID: {dlq_id or 'N/A'}",
            target_type="dlq_entry",
            target_id=dlq_id,
            metadata={
                "source": source,
                "error": error,
                "dlq_id": dlq_id or "",
            },
        )

    async def notify_ai_failure(
        self,
        db: AsyncSession,
        *,
            alert_id: str,
            error: str,
    ) -> list[dict]:
        """Notify when AI enrichment fails."""
        return await self.notify(
            db,
            event_type="ai.failure",
            title="⚠️ AI Enrichment Failure",
            body=f"Alert ID: {alert_id}\nError: {error}",
            target_type="alert",
            target_id=alert_id,
            metadata={
                "alert_id": alert_id,
                "error": error,
            },
        )

    async def notify_ioc_high_confidence(
        self,
        db: AsyncSession,
        *,
        ioc_value: str,
        verdict: str,
        confidence: float,
        incident_id: str | None = None,
    ) -> list[dict]:
        """Notify when an IOC match is high-confidence."""
        return await self.notify(
            db,
            event_type="ioc.high_confidence",
            title=f"🔴 IOC Match: {ioc_value}",
            body=(
                f"Value: {ioc_value}\n"
                f"Verdict: {verdict}\n"
                f"Confidence: {confidence}\n"
                f"Incident: {incident_id or 'N/A'}"
            ),
            target_type="incident",
            target_id=incident_id,
            metadata={
                "ioc_value": ioc_value,
                "verdict": verdict,
                "confidence": str(confidence),
                "incident_id": incident_id or "",
            },
        )

    # ── Escalation-driven notifications ───────────────────────────────

    async def notify_sla_breach(
        self,
        db: AsyncSession,
        *,
        incident_id: str,
        breach_type: str,
        severity: str,
        incident_title: str,
        sla_policy_name: str | None = None,
        additional_metadata: dict | None = None,
    ) -> list[dict]:
        """Notify when an SLA breach is detected.

        Dispatches to all configured providers (Slack, Email).
        """
        metadata = {
            "event_type": "sla.breached",
            "incident_id": incident_id,
            "breach_type": breach_type,
            "severity": severity,
            "sla_policy_name": sla_policy_name or "",
            **(additional_metadata or {}),
        }

        severity_icon = "🔴" if severity == "critical" else ("🟠" if severity == "high" else "🟡")

        return await self.notify(
            db,
            event_type="sla.breached",
            title=f"{severity_icon} SLA Breach: {incident_title[:80]}",
            body=(
                f"Incident: {incident_title}\n"
                f"Breach Type: {breach_type}\n"
                f"Severity: {severity}\n"
                f"Policy: {sla_policy_name or 'N/A'}\n"
                f"Incident ID: {incident_id}"
            ),
            target_type="incident",
            target_id=incident_id,
            metadata=metadata,
        )

    async def notify_escalation_event(
        self,
        db: AsyncSession,
        *,
        incident_id: str,
        incident_title: str,
        escalation_level: int,
        escalated_to_role: str,
        reason: str | None = None,
        additional_metadata: dict | None = None,
    ) -> list[dict]:
        """Notify when an incident is escalated.

        Dispatches to all configured providers (Slack, Email).
        """
        metadata = {
            "event_type": "incident.escalated",
            "incident_id": incident_id,
            "escalation_level": str(escalation_level),
            "escalated_to_role": escalated_to_role,
            "reason": reason or "",
            **(additional_metadata or {}),
        }

        level_indicator = "🚨" if escalation_level >= 2 else "⚠️"

        return await self.notify(
            db,
            event_type="incident.escalated",
            title=f"{level_indicator} Escalation Level {escalation_level}: {incident_title[:80]}",
            body=(
                f"Incident: {incident_title}\n"
                f"Escalation Level: {escalation_level}\n"
                f"Escalated To: {escalated_to_role}\n"
                f"Reason: {reason or 'No reason provided'}\n"
                f"Incident ID: {incident_id}"
            ),
            target_type="incident",
            target_id=incident_id,
            metadata=metadata,
        )

    async def notify_analyst_overloaded(
        self,
        db: AsyncSession,
        *,
        analyst_id: str,
        analyst_name: str,
        current_load: int,
        overload_threshold: int,
        incident_ids: list[str] | None = None,
        additional_metadata: dict | None = None,
    ) -> list[dict]:
        """Notify when an analyst is overloaded.

        Dispatches to all configured providers (Slack, Email).
        """
        metadata = {
            "event_type": "analyst.overloaded",
            "analyst_id": analyst_id,
            "analyst_name": analyst_name,
            "current_load": str(current_load),
            "overload_threshold": str(overload_threshold),
            "incident_ids": ",".join(incident_ids or []),
            **(additional_metadata or {}),
        }

        return await self.notify(
            db,
            event_type="analyst.overloaded",
            title=f"🔴 Analyst Overloaded: {analyst_name}",
            body=(
                f"Analyst: {analyst_name}\n"
                f"Current Load: {current_load} active incidents\n"
                f"Overload Threshold: {overload_threshold}\n"
                f"Excess: {max(0, current_load - overload_threshold)} over threshold\n"
                f"Analyst ID: {analyst_id}"
            ),
            target_type="analyst",
            target_id=analyst_id,
            metadata=metadata,
        )

    # ── Throttling ────────────────────────────────────────────────────

    def _check_throttle(self, event_type: str, target_id: str | None) -> bool:
        """Check if this notification should be throttled.

        Returns True if the notification should be sent, False to throttle.
        """
        now = time.monotonic()
        key = (event_type, target_id)
        history = self._throttle.history.get(key, [])

        # Remove entries outside the window
        cutoff = now - self._throttle_window
        history = [t for t in history if t > cutoff]

        if len(history) >= self._max_per_window:
            self._throttle.history[key] = history
            return False

        history.append(now)
        self._throttle.history[key] = history
        return True


# ── Singleton (created at app startup) ────────────────────────────────

_service_instance: NotificationService | None = None


def init_notification_service(
    slack_webhook_url: str | None = None,
    slack_default_channel: str | None = None,
    smtp_host: str | None = None,
    smtp_port: int = 587,
    smtp_user: str | None = None,
    smtp_password: str | None = None,
    smtp_from: str | None = None,
) -> NotificationService:
    """Initialize the global notification service singleton.

    Called during app lifespan startup.
    """
    global _service_instance
    providers = create_providers(
        slack_webhook_url=slack_webhook_url,
        slack_default_channel=slack_default_channel,
        smtp_host=smtp_host,
        smtp_port=smtp_port,
        smtp_user=smtp_user,
        smtp_password=smtp_password,
        smtp_from=smtp_from,
    )
    _service_instance = NotificationService(providers=providers)
    logger.info(
        "Notification service initialized with providers: %s",
        list(providers.keys()),
    )
    return _service_instance


def get_notification_service() -> NotificationService:
    """Get the global notification service singleton.

    Must be called after ``init_notification_service()``.
    """
    global _service_instance
    if _service_instance is None:
        # Return a default instance with no providers (dev mode)
        _service_instance = NotificationService(providers={})
    return _service_instance
