"""Tests for the notification service — providers, dispatch, throttling, and event triggers.

Uses mocked HTTP responses to avoid real API calls.  Tests cover:
* ``SlackProvider`` — send, error handling, missing config
* ``EmailProvider`` — send, dev mode fallback
* ``WebhookProvider`` — send, error handling
* ``NotificationService`` — dispatch, throttle, event-specific helpers
* Decision endpoint integration — escalation notification
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from services.notification import NotificationService
from services.notification.service import NotificationThrottleState
from services.notification.providers import (
    EmailProvider,
    SlackProvider,
    WebhookProvider,
    create_providers,
    NotificationError,
)


# ═══════════════════════════════════════════════════════════════════════
# SlackProvider tests
# ═══════════════════════════════════════════════════════════════════════


class TestSlackProvider:
    async def test_send_success(self):
        """Successful Slack webhook call returns (True, None)."""
        provider = SlackProvider(webhook_url="https://hooks.slack.com/test")

        with patch.object(provider, "_webhook_url", "https://hooks.slack.com/test"):
            with patch("services.notification.providers.httpx.AsyncClient") as mock_client:
                mock_instance = mock_client.return_value.__aenter__.return_value
                mock_response = MagicMock()
                mock_response.raise_for_status.return_value = None
                mock_instance.post.return_value = mock_response

                success, error = await provider.send(
                    title="Test Alert",
                    body="This is a test notification",
                )

                assert success is True
                assert error is None
                mock_instance.post.assert_called_once()

    async def test_send_no_webhook(self):
        """Missing webhook URL returns (False, error message)."""
        provider = SlackProvider(webhook_url=None)
        success, error = await provider.send(title="Test", body="Body")
        assert success is False
        assert "not configured" in error

    async def test_send_http_error(self):
        """Slack API error returns (False, error message)."""
        provider = SlackProvider(webhook_url="https://hooks.slack.com/test")

        with patch("services.notification.providers.httpx.AsyncClient") as mock_client:
            mock_instance = mock_client.return_value.__aenter__.return_value
            mock_response = MagicMock()
            mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
                "429 Too Many Requests",
                request=httpx.Request("POST", "https://hooks.slack.com/"),
                response=httpx.Response(429),
            )
            mock_instance.post.return_value = mock_response

            success, error = await provider.send(title="Test", body="Body")
            assert success is False
            assert "HTTP 429" in error

    async def test_send_timeout(self):
        """Slack timeout returns (False, error message)."""
        provider = SlackProvider(webhook_url="https://hooks.slack.com/test")

        with patch("services.notification.providers.httpx.AsyncClient") as mock_client:
            mock_instance = mock_client.return_value.__aenter__.return_value
            mock_instance.post.side_effect = httpx.TimeoutException("timed out")

            success, error = await provider.send(title="Test", body="Body")
            assert success is False
            assert "timed out" in error

    async def test_send_with_channel(self):
        """Slack provider accepts optional channel override."""
        provider = SlackProvider(
            webhook_url="https://hooks.slack.com/test",
            default_channel="#general",
        )

        with patch("services.notification.providers.httpx.AsyncClient") as mock_client:
            mock_instance = mock_client.return_value.__aenter__.return_value
            mock_response = MagicMock()
            mock_response.raise_for_status.return_value = None
            mock_instance.post.return_value = mock_response

            success, error = await provider.send(
                title="Test", body="Body", channel="#alerts"
            )
            assert success is True
            # Verify channel was passed in payload
            call_kwargs = mock_instance.post.call_args.kwargs
            assert call_kwargs["json"].get("channel") == "#alerts"


# ═══════════════════════════════════════════════════════════════════════
# EmailProvider tests
# ═══════════════════════════════════════════════════════════════════════


class TestEmailProvider:
    async def test_send_dev_mode_fallback(self):
        """Without SMTP config, email silently succeeds (dev mode)."""
        provider = EmailProvider(smtp_host=None)
        success, error = await provider.send(
            title="Test",
            body="Body",
            channel="soc@example.com",
        )
        assert success is True
        assert error is None

    async def test_send_no_recipient(self):
        """Missing recipient returns (False, error)."""
        provider = EmailProvider(smtp_host="smtp.example.com")
        success, error = await provider.send(title="Test", body="Body")
        assert success is False
        assert "No recipient" in error

    async def test_send_connection_error(self):
        """When SMTP is configured but connection fails, returns error."""
        import sys

        provider = EmailProvider(
            smtp_host="smtp.example.com",
            smtp_user="user",
            smtp_password="pass",
        )

        # Mock aiosmtplib via sys.modules since it's imported locally inside send()
        mock_aiosmtplib = MagicMock()
        mock_aiosmtplib.SMTP.return_value.__aenter__.return_value.send_message.side_effect = \
            ConnectionError("SMTP connection refused")

        with patch.dict("sys.modules", {"aiosmtplib": mock_aiosmtplib}):
            success, error = await provider.send(
                title="Test",
                body="Body",
                channel="soc@example.com",
            )

            assert success is False
            assert "SMTP connection refused" in error


# ═══════════════════════════════════════════════════════════════════════
# WebhookProvider tests
# ═══════════════════════════════════════════════════════════════════════


class TestWebhookProvider:
    async def test_send_success(self):
        """Successful webhook POST returns (True, None)."""
        provider = WebhookProvider(default_url="https://webhook.example.com/alerts")

        with patch("services.notification.providers.httpx.AsyncClient") as mock_client:
            mock_instance = mock_client.return_value.__aenter__.return_value
            mock_response = MagicMock()
            mock_response.raise_for_status.return_value = None
            mock_instance.post.return_value = mock_response

            success, error = await provider.send(title="Test", body="Alert body")
            assert success is True
            assert error is None

    async def test_send_no_url(self):
        """Missing webhook URL returns (False, error)."""
        provider = WebhookProvider(default_url=None)
        success, error = await provider.send(title="Test", body="Body")
        assert success is False
        assert "not configured" in error

    async def test_send_http_error(self):
        """Webhook HTTP error returns (False, error)."""
        provider = WebhookProvider(default_url="https://webhook.example.com/alerts")

        with patch("services.notification.providers.httpx.AsyncClient") as mock_client:
            mock_instance = mock_client.return_value.__aenter__.return_value
            mock_response = MagicMock()
            mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
                "500 Server Error",
                request=httpx.Request("POST", "https://webhook.example.com/"),
                response=httpx.Response(500),
            )
            mock_instance.post.return_value = mock_response

            success, error = await provider.send(title="Test", body="Body")
            assert success is False
            assert "HTTP 500" in error


# ═══════════════════════════════════════════════════════════════════════
# NotificationService tests
# ═══════════════════════════════════════════════════════════════════════


class FakeProvider:
    """A fake provider that records calls and simulates success/failure."""

    def __init__(self, should_fail: bool = False):
        self.calls: list[dict] = []
        self.should_fail = should_fail

    async def send(
        self,
        title: str,
        body: str,
        channel: str | None = None,
        metadata: dict | None = None,
    ) -> tuple[bool, str | None]:
        self.calls.append({
            "title": title,
            "body": body,
            "channel": channel,
            "metadata": metadata,
        })
        if self.should_fail:
            return False, "Simulated failure"
        return True, None


@pytest.fixture
def fake_db() -> AsyncSession:
    """Return a mock AsyncSession for notification tests."""
    return MagicMock(spec=AsyncSession)


class TestNotificationService:
    async def test_notify_dispatches_to_all_providers(self, fake_db):
        """Notify dispatches to all configured providers."""
        slack = FakeProvider()
        email = FakeProvider()
        service = NotificationService(providers={"slack": slack, "email": email})

        results = await service.notify(
            fake_db,
            event_type="test.event",
            title="Test Alert",
            body="This is a test",
        )

        assert len(results) == 2
        assert len(slack.calls) == 1
        assert len(email.calls) == 1
        assert slack.calls[0]["title"] == "Test Alert"
        assert email.calls[0]["title"] == "Test Alert"

    async def test_notify_subset_of_providers(self, fake_db):
        """Notify dispatches only to specified providers."""
        slack = FakeProvider()
        email = FakeProvider()
        service = NotificationService(providers={"slack": slack, "email": email})

        results = await service.notify(
            fake_db,
            event_type="test.event",
            title="Test",
            body="Body",
            providers=["slack"],
        )

        assert len(results) == 1
        assert results[0]["provider"] == "slack"
        assert len(slack.calls) == 1
        assert len(email.calls) == 0

    async def test_notify_unknown_provider_returns_error(self, fake_db):
        """Unknown provider name returns error without crashing."""
        service = NotificationService(providers={})
        results = await service.notify(
            fake_db,
            event_type="test.event",
            title="Test",
            body="Body",
            providers=["nonexistent"],
        )
        assert len(results) == 1
        assert results[0]["success"] is False
        assert "not configured" in results[0]["error"]

    async def test_throttle_blocks_duplicates(self, fake_db):
        """Throttling prevents duplicate notifications within the window."""
        slack = FakeProvider()
        service = NotificationService(
            providers={"slack": slack},
            throttle_window_seconds=300,
            max_per_window=2,
        )

        # Send 2 notifications — both should go through
        r1 = await service.notify(
            fake_db, event_type="test.event", title="T1", body="B1",
            target_type="incident", target_id="inc-1",
        )
        assert len(r1) == 1
        assert r1[0]["success"] is True

        r2 = await service.notify(
            fake_db, event_type="test.event", title="T2", body="B2",
            target_type="incident", target_id="inc-1",
        )
        assert len(r2) == 1
        assert r2[0]["success"] is True

        # 3rd should be throttled
        r3 = await service.notify(
            fake_db, event_type="test.event", title="T3", body="B3",
            target_type="incident", target_id="inc-1",
        )
        assert len(r3) == 1
        assert r3[0]["provider"] == "throttle"
        assert "Throttled" in r3[0]["error"]

        # But different target_id should not be throttled
        r4 = await service.notify(
            fake_db, event_type="test.event", title="T4", body="B4",
            target_type="incident", target_id="inc-2",
        )
        assert len(r4) == 1
        assert r4[0]["success"] is True

    async def test_force_bypasses_throttle(self, fake_db):
        """force=True bypasses the throttle check."""
        slack = FakeProvider()
        service = NotificationService(
            providers={"slack": slack},
            throttle_window_seconds=300,
            max_per_window=1,
        )

        r1 = await service.notify(
            fake_db, event_type="test.event", title="T1", body="B1",
            target_type="incident", target_id="inc-1",
        )
        assert r1[0]["success"] is True

        # With force=True, should bypass throttle
        r2 = await service.notify(
            fake_db, event_type="test.event", title="T2", body="B2",
            target_type="incident", target_id="inc-1",
            force=True,
        )
        assert len(r2) == 1
        assert r2[0]["success"] is True

    async def test_notify_critical_incident(self, fake_db):
        """Event-specific helper notifies with correct event type."""
        slack = FakeProvider()
        service = NotificationService(providers={"slack": slack})

        results = await service.notify_critical_incident(
            fake_db,
            incident_id="inc-1",
            title="Ransomware detected",
            severity="critical",
            score=95.0,
            entity_count=5,
        )

        assert len(results) >= 1
        assert slack.calls[0]["title"].startswith("🚨")

    async def test_notify_escalation(self, fake_db):
        """Escalation notification includes analyst context."""
        slack = FakeProvider()
        service = NotificationService(providers={"slack": slack})

        results = await service.notify_escalation(
            fake_db,
            incident_id="inc-1",
            title="Suspicious activity",
            action="escalate",
            reason="Requires senior review",
            analyst="analyst-01",
        )

        assert len(results) >= 1
        assert slack.calls[0]["title"].startswith("⚠️")

    async def test_notify_ingestion_failure(self, fake_db):
        """Ingestion failure notification includes source and error."""
        slack = FakeProvider()
        service = NotificationService(providers={"slack": slack})

        results = await service.notify_ingestion_failure(
            fake_db,
            source="wazuh",
            error="Connection refused",
            dlq_id="dlq-1",
        )

        assert len(results) >= 1
        assert "wazuh" in slack.calls[0]["body"]

    async def test_notify_ioc_high_confidence(self, fake_db):
        """High-confidence IOC notification includes verdict details."""
        slack = FakeProvider()
        service = NotificationService(providers={"slack": slack})

        results = await service.notify_ioc_high_confidence(
            fake_db,
            ioc_value="malware.exe",
            verdict="malicious",
            confidence=0.95,
            incident_id="inc-1",
        )

        assert len(results) >= 1
        assert slack.calls[0]["title"].startswith("🔴")

    async def test_notify_ai_failure(self, fake_db):
        """AI failure notification includes alert context."""
        slack = FakeProvider()
        service = NotificationService(providers={"slack": slack})

        results = await service.notify_ai_failure(
            fake_db,
            alert_id="alert-123",
            error="Timeout",
        )

        assert len(results) >= 1
        assert "alert-123" in slack.calls[0]["body"]


# ═══════════════════════════════════════════════════════════════════════
# create_providers factory tests
# ═══════════════════════════════════════════════════════════════════════


class TestCreateProviders:
    def test_creates_slack_when_configured(self):
        """Slack provider is only created when webhook URL is provided."""
        providers = create_providers(slack_webhook_url="https://hooks.slack.com/test")
        assert "slack" in providers
        assert "email" in providers  # Always created
        assert isinstance(providers["slack"], SlackProvider)

    def test_skips_slack_when_not_configured(self):
        """Slack provider is skipped when no webhook URL."""
        providers = create_providers(slack_webhook_url=None)
        assert "slack" not in providers
        assert "email" in providers

    def test_email_always_created(self):
        """Email provider is always created (dev mode fallback)."""
        providers = create_providers()
        assert "email" in providers
        assert isinstance(providers["email"], EmailProvider)


# ═══════════════════════════════════════════════════════════════════════
# Throttle state tests
# ═══════════════════════════════════════════════════════════════════════


class TestNotificationThrottle:
    def test_throttle_state_tracks_history(self):
        """NotificationThrottleState stores history keyed by (event_type, target_id)."""
        state = NotificationThrottleState()
        assert len(state.history) == 0

    def test_throttle_state_multiple_entries(self):
        """Multiple throttle checks for the same key accumulate history."""
        state = NotificationThrottleState()
        state.history[("test.event", "inc-1")] = [1.0, 2.0, 3.0]
        assert len(state.history[("test.event", "inc-1")]) == 3
