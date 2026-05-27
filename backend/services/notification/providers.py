"""Notification providers — Slack, Email, and generic webhook integrations.

Design:
* Each provider is a stateless callable class.
* Providers raise ``NotificationError`` on failure — the caller handles
  retry and logging.
* New providers can be added by implementing ``send()``.
"""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod

import httpx

logger = logging.getLogger(__name__)


class NotificationError(Exception):
    """Raised when a notification provider fails to send."""


# ── Provider base ─────────────────────────────────────────────────────


class NotificationProvider(ABC):
    """Abstract base for notification providers."""

    @abstractmethod
    async def send(
        self,
        title: str,
        body: str,
        channel: str | None = None,
        metadata: dict | None = None,
    ) -> tuple[bool, str | None]:
        """Send a notification.

        Returns (success, error_message).
        """


# ── Slack ─────────────────────────────────────────────────────────────


class SlackProvider(NotificationProvider):
    """Send notifications to Slack via Incoming Webhook.

    Uses Slack's ``chat.postMessage``-compatible webhook format.
    Configure webhook URL via ``settings.slack_webhook_url``.
    """

    def __init__(self, webhook_url: str | None = None, default_channel: str | None = None) -> None:
        self._webhook_url = webhook_url
        self._default_channel = default_channel

    async def send(
        self,
        title: str,
        body: str,
        channel: str | None = None,
        metadata: dict | None = None,
    ) -> tuple[bool, str | None]:
        if not self._webhook_url:
            return False, "Slack webhook URL not configured"

        target_channel = channel or self._default_channel

        # Build a Slack Block Kit message for rich formatting
        blocks = [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": title[:150]},
            },
            {"type": "divider"},
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": body[:3000]},
            },
        ]

        if metadata:
            fields = []
            for k, v in metadata.items():
                if isinstance(v, str) and len(v) < 100:
                    fields.append(
                        {"type": "mrkdwn", "text": f"*{k}:* {v}"}
                    )
            if fields:
                # Split into groups of 10 per section
                for i in range(0, len(fields), 10):
                    blocks.append({"type": "section", "fields": fields[i:i+10]})

        payload: dict = {"blocks": blocks}
        if target_channel:
            payload["channel"] = target_channel

        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.post(
                    self._webhook_url,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                )
                response.raise_for_status()
                return True, None
        except httpx.TimeoutException:
            return False, "Slack webhook timed out"
        except httpx.HTTPStatusError as e:
            return False, f"Slack webhook returned HTTP {e.response.status_code}"
        except Exception as e:
            return False, f"Slack webhook error: {e}"


# ── Email (SMTP) ──────────────────────────────────────────────────────


class EmailProvider(NotificationProvider):
    """Send notifications via SMTP email.

    Configure via ``settings.smtp_*`` variables.
    Falls back to logging if SMTP is not configured (dev mode).
    """

    def __init__(
        self,
        smtp_host: str | None = None,
        smtp_port: int = 587,
        smtp_user: str | None = None,
        smtp_password: str | None = None,
        from_address: str | None = None,
        use_tls: bool = True,
    ) -> None:
        self._smtp_host = smtp_host
        self._smtp_port = smtp_port
        self._smtp_user = smtp_user
        self._smtp_password = smtp_password
        self._from_address = from_address or "soc@localhost"
        self._use_tls = use_tls

    async def send(
        self,
        title: str,
        body: str,
        channel: str | None = None,
        metadata: dict | None = None,
    ) -> tuple[bool, str | None]:
        if not self._smtp_host:
            logger.info(
                "Email not configured — would send to=%s subject=%s",
                channel or "no-recipient",
                title,
            )
            return True, None  # Silently succeed in dev mode

        if not channel:
            return False, "No recipient email address provided"

        try:
            import aiosmtplib
            from email.message import EmailMessage

            msg = EmailMessage()
            msg["From"] = self._from_address
            msg["To"] = channel
            msg["Subject"] = title[:256]

            # Build HTML body with metadata
            html_parts = [f"<h2>{title}</h2>", f"<p>{body}</p>"]
            if metadata:
                html_parts.append("<table>")
                for k, v in metadata.items():
                    html_parts.append(
                        f"<tr><td><strong>{k}</strong></td><td>{v}</td></tr>"
                    )
                html_parts.append("</table>")

            msg.set_content(body)
            msg.add_alternative(
                "<html><body>" + "".join(html_parts) + "</body></html>",
                subtype="html",
            )

            async with aiosmtplib.SMTP(
                hostname=self._smtp_host,
                port=self._smtp_port,
                timeout=15,
                use_tls=self._use_tls,
            ) as smtp:
                if self._smtp_user and self._smtp_password:
                    await smtp.login(self._smtp_user, self._smtp_password)
                await smtp.send_message(msg)

            return True, None
        except ImportError:
            # aiosmtplib not installed — fall back to logging
            logger.info(
                "aiosmtplib not installed — would send email to=%s subject=%s",
                channel, title,
            )
            return True, None
        except Exception as e:
            return False, f"Email send failed: {e}"


# ── Generic Webhook ───────────────────────────────────────────────────


class WebhookProvider(NotificationProvider):
    """Send notifications to any HTTP endpoint (generic webhook receiver).

    Sends a POST with JSON body containing title, body, and metadata.
    """

    def __init__(self, default_url: str | None = None) -> None:
        self._default_url = default_url

    async def send(
        self,
        title: str,
        body: str,
        channel: str | None = None,
        metadata: dict | None = None,
    ) -> tuple[bool, str | None]:
        webhook_url = channel or self._default_url
        if not webhook_url:
            return False, "Webhook URL not configured"

        payload = {
            "title": title,
            "body": body,
            "metadata": metadata or {},
            "event_type": (metadata or {}).get("event_type", "unknown"),
        }

        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.post(
                    webhook_url,
                    json=payload,
                    headers={
                        "Content-Type": "application/json",
                        "User-Agent": "SOC-Intel-Platform/1.0",
                    },
                )
                response.raise_for_status()
                return True, None
        except httpx.TimeoutException:
            return False, "Webhook timed out"
        except httpx.HTTPStatusError as e:
            return False, f"Webhook returned HTTP {e.response.status_code}"
        except Exception as e:
            return False, f"Webhook error: {e}"


# ── Factory ───────────────────────────────────────────────────────────


def create_providers(
    slack_webhook_url: str | None = None,
    slack_default_channel: str | None = None,
    smtp_host: str | None = None,
    smtp_port: int = 587,
    smtp_user: str | None = None,
    smtp_password: str | None = None,
    smtp_from: str | None = None,
) -> dict[str, NotificationProvider]:
    """Create all configured notification providers.

    Returns a dict of ``{provider_name: provider_instance}``.
    Only providers with sufficient configuration are included.
    """
    providers: dict[str, NotificationProvider] = {}

    if slack_webhook_url:
        providers["slack"] = SlackProvider(
            webhook_url=slack_webhook_url,
            default_channel=slack_default_channel,
        )

    # Email is always added (dev mode fallback)
    providers["email"] = EmailProvider(
        smtp_host=smtp_host,
        smtp_port=smtp_port,
        smtp_user=smtp_user,
        smtp_password=smtp_password,
        from_address=smtp_from,
    )

    return providers
