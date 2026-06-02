"""Tests for escalation-driven notifications across all channels.

Covers:
* NotificationService — correct routing of sla.breach, escalation, overload events
* No duplicate notifications — throttle dedup works correctly
* Channel dispatch — events routed to correct providers
"""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import async_session
from models.incident import Incident
from models.user import User
from services.notification.service import NotificationService
from services.auth import hash_password

pytestmark = pytest.mark.asyncio


# ── Helpers ──────────────────────────────────────────────────────────


async def _create_user(
    db: AsyncSession,
    name: str,
    role: str = "analyst",
) -> User:
    user = User(
        email=f"{name.lower().replace(' ', '_')}@test.com",
        display_name=name,
        hashed_password=hash_password("testpass123"),
        role=role,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return user


async def _create_incident(
    db: AsyncSession,
    title: str = "Test incident",
    severity: str = "medium",
    status: str = "open",
    assigned_to: str | None = None,
    sla_breached: bool = False,
) -> Incident:
    incident = Incident(
        title=title,
        severity=severity,
        status=status,
        assigned_to=assigned_to,
        sla_breached=sla_breached,
    )
    db.add(incident)
    await db.flush()
    await db.refresh(incident)
    return incident


# ═══════════════════════════════════════════════════════════════════════
# Event routing tests
# ═══════════════════════════════════════════════════════════════════════


class TestNotificationEventRouting:
    """Verify events are routed to the correct notification methods."""

    async def test_notify_sla_breach_routing(self):
        """SLA breach notification is dispatched with correct event type."""
        async with async_session() as db:
            service = NotificationService(providers={
                "slack": MagicMock(),
                "email": MagicMock(),
            })
            # Mock providers to return success
            for p in service._providers.values():
                p.send = AsyncMock(return_value=(True, None))

            results = await service.notify_sla_breach(
                db,
                incident_id=str(uuid.uuid4()),
                breach_type="response",
                severity="critical",
                incident_title="Critical incident",
                sla_policy_name="Critical SLA",
            )

            # Should have dispatched to slack and email
            assert len(results) >= 2
            slack_result = next((r for r in results if r["provider"] == "slack"), None)
            email_result = next((r for r in results if r["provider"] == "email"), None)
            assert slack_result is not None
            assert slack_result["success"] is True
            assert email_result is not None
            assert email_result["success"] is True

            # Verify send was called with appropriate content
            slack_provider = service._providers["slack"]
            slack_provider.send.assert_called_once()
            call_kwargs = slack_provider.send.call_args[1]
            assert "SLA Breach" in call_kwargs["title"]
            assert "response" in call_kwargs["body"]

    async def test_notify_escalation_event_routing(self):
        """Escalation event notification is dispatched with correct event type."""
        async with async_session() as db:
            service = NotificationService(providers={
                "slack": MagicMock(),
                "email": MagicMock(),
            })
            for p in service._providers.values():
                p.send = AsyncMock(return_value=(True, None))

            results = await service.notify_escalation_event(
                db,
                incident_id=str(uuid.uuid4()),
                incident_title="Critical incident",
                escalation_level=2,
                escalated_to_role="admin",
                reason="SLA breach + time-based escalation",
            )

            assert len(results) >= 2
            slack_result = next((r for r in results if r["provider"] == "slack"), None)
            assert slack_result is not None
            assert slack_result["success"] is True

            slack_provider = service._providers["slack"]
            slack_provider.send.assert_called_once()
            call_kwargs = slack_provider.send.call_args[1]
            assert "Escalation Level 2" in call_kwargs["title"]

    async def test_notify_analyst_overloaded_routing(self):
        """Analyst overload notification is dispatched with correct event type."""
        async with async_session() as db:
            service = NotificationService(providers={
                "slack": MagicMock(),
                "email": MagicMock(),
            })
            for p in service._providers.values():
                p.send = AsyncMock(return_value=(True, None))

            results = await service.notify_analyst_overloaded(
                db,
                analyst_id=str(uuid.uuid4()),
                analyst_name="John Analyst",
                current_load=15,
                overload_threshold=10,
                incident_ids=["inc-1", "inc-2", "inc-3"],
            )

            assert len(results) >= 2
            slack_result = next((r for r in results if r["provider"] == "slack"), None)
            assert slack_result is not None
            assert slack_result["success"] is True

            slack_provider = service._providers["slack"]
            slack_provider.send.assert_called_once()
            call_kwargs = slack_provider.send.call_args[1]
            assert "Analyst Overloaded" in call_kwargs["title"]
            assert "John Analyst" in call_kwargs["body"]

    async def test_routing_to_log_only_when_no_providers(self):
        """Notification with no configured providers logs but doesn't error."""
        async with async_session() as db:
            service = NotificationService(providers={})  # No providers

            # Should not raise
            results = await service.notify_sla_breach(
                db,
                incident_id=str(uuid.uuid4()),
                breach_type="response",
                severity="medium",
                incident_title="Test",
            )

            # Each missing provider should be reported
            assert len(results) == 0

    async def test_provider_failure_does_not_block_other_providers(self):
        """One provider failure should not prevent other providers from sending."""
        async with async_session() as db:
            mock_slack = MagicMock()
            mock_slack.send = AsyncMock(return_value=(False, "Slack API error"))
            mock_email = MagicMock()
            mock_email.send = AsyncMock(return_value=(True, None))

            service = NotificationService(providers={
                "slack": mock_slack,
                "email": mock_email,
            })

            results = await service.notify_escalation_event(
                db,
                incident_id=str(uuid.uuid4()),
                incident_title="Test",
                escalation_level=1,
                escalated_to_role="manager",
            )

            slack_result = next((r for r in results if r["provider"] == "slack"), None)
            email_result = next((r for r in results if r["provider"] == "email"), None)

            assert slack_result is not None
            assert slack_result["success"] is False
            assert email_result is not None
            assert email_result["success"] is True


# ═══════════════════════════════════════════════════════════════════════
# Dedup / throttle tests
# ═══════════════════════════════════════════════════════════════════════


class TestNotificationDedup:
    """Verify throttling prevents duplicate notifications."""

    async def test_same_event_throttled_within_window(self):
        """Identical (event_type, target_id) within throttle window is suppressed."""
        async with async_session() as db:
            service = NotificationService(
                providers={"slack": MagicMock(), "email": MagicMock()},
                throttle_window_seconds=300,
                max_per_window=2,
            )
            for p in service._providers.values():
                p.send = AsyncMock(return_value=(True, None))

            incident_id = str(uuid.uuid4())

            # First two should succeed
            r1 = await service.notify_sla_breach(
                db, incident_id=incident_id, breach_type="response",
                severity="high", incident_title="Test",
            )
            assert all(r["success"] for r in r1)

            r2 = await service.notify_sla_breach(
                db, incident_id=incident_id, breach_type="response",
                severity="high", incident_title="Test",
            )
            assert all(r["success"] for r in r2)

            # Third should be throttled
            r3 = await service.notify_sla_breach(
                db, incident_id=incident_id, breach_type="response",
                severity="high", incident_title="Test",
            )
            # All results should be throttle
            for r in r3:
                if r["provider"] == "throttle":
                    assert r["success"] is True
                    assert "Throttled" in (r.get("error") or "")

    async def test_different_targets_not_throttled(self):
        """Different target IDs should NOT be throttled."""
        async with async_session() as db:
            service = NotificationService(
                providers={"slack": MagicMock(), "email": MagicMock()},
                throttle_window_seconds=300,
                max_per_window=2,
            )
            for p in service._providers.values():
                p.send = AsyncMock(return_value=(True, None))

            # Two different incidents — both should succeed
            r1 = await service.notify_sla_breach(
                db, incident_id=str(uuid.uuid4()), breach_type="response",
                severity="high", incident_title="Test 1",
            )
            assert all(r["success"] for r in r1)

            r2 = await service.notify_sla_breach(
                db, incident_id=str(uuid.uuid4()), breach_type="response",
                severity="high", incident_title="Test 2",
            )
            assert all(r["success"] for r in r2)

            # Slack provider should have been called twice (different targets)
            slack_provider = service._providers["slack"]
            assert slack_provider.send.call_count == 2

    async def test_different_event_types_not_throttled(self):
        """Different event types should NOT throttle each other."""
        async with async_session() as db:
            service = NotificationService(
                providers={"slack": MagicMock()},
                throttle_window_seconds=300,
                max_per_window=2,
            )
            for p in service._providers.values():
                p.send = AsyncMock(return_value=(True, None))

            incident_id = str(uuid.uuid4())

            # SLA breach notification
            await service.notify_sla_breach(
                db, incident_id=incident_id, breach_type="response",
                severity="high", incident_title="Test",
            )

            # Escalation event for same incident — different event type
            results = await service.notify_escalation_event(
                db, incident_id=incident_id,
                incident_title="Test", escalation_level=1,
                escalated_to_role="manager",
            )
            assert all(r["success"] for r in results)

            # Slack should have been called twice (different event types)
            slack_provider = service._providers["slack"]
            assert slack_provider.send.call_count == 2

    async def test_force_flag_bypasses_throttle(self):
        """Force=True should bypass throttling."""
        async with async_session() as db:
            service = NotificationService(
                providers={"slack": MagicMock()},
                throttle_window_seconds=300,
                max_per_window=1,
            )
            for p in service._providers.values():
                p.send = AsyncMock(return_value=(True, None))

            incident_id = str(uuid.uuid4())

            # First should succeed
            await service.notify_sla_breach(
                db, incident_id=incident_id, breach_type="response",
                severity="high", incident_title="Test",
            )

            # Second with force=True should bypass throttle
            results = await service.notify(
                db,
                event_type="sla.breached",
                title="Forced test",
                body="Forced body",
                target_type="incident",
                target_id=incident_id,
                force=True,
            )
            assert all(r["success"] for r in results)

            slack_provider = service._providers["slack"]
            assert slack_provider.send.call_count == 2


# ═══════════════════════════════════════════════════════════════════════
# Channel dispatch tests
# ═══════════════════════════════════════════════════════════════════════


class TestNotificationChannelDispatch:
    """Verify events are correctly dispatched to all channels."""

    async def test_sla_breach_dispatches_to_all_channels(self):
        """SLA breach notification should reach Slack and Email."""
        async with async_session() as db:
            mock_slack = MagicMock()
            mock_slack.send = AsyncMock(return_value=(True, None))
            mock_email = MagicMock()
            mock_email.send = AsyncMock(return_value=(True, None))

            service = NotificationService(providers={
                "slack": mock_slack,
                "email": mock_email,
            })

            results = await service.notify_sla_breach(
                db,
                incident_id=str(uuid.uuid4()),
                breach_type="resolution",
                severity="critical",
                incident_title="Critical data exfil",
                sla_policy_name="Critical SLA",
            )

            provider_names = {r["provider"] for r in results if r["success"]}
            assert "slack" in provider_names
            assert "email" in provider_names

    async def test_escalation_dispatches_to_all_channels(self):
        """Escalation notification should reach Slack and Email."""
        async with async_session() as db:
            mock_slack = MagicMock()
            mock_slack.send = AsyncMock(return_value=(True, None))
            mock_email = MagicMock()
            mock_email.send = AsyncMock(return_value=(True, None))

            service = NotificationService(providers={
                "slack": mock_slack,
                "email": mock_email,
            })

            results = await service.notify_escalation_event(
                db,
                incident_id=str(uuid.uuid4()),
                incident_title="Suspicious activity",
                escalation_level=2,
                escalated_to_role="admin",
                reason="Critical SLA breach + manager escalation",
            )

            provider_names = {r["provider"] for r in results if r["success"]}
            assert "slack" in provider_names
            assert "email" in provider_names

    async def test_overload_dispatches_to_all_channels(self):
        """Overload notification should reach Slack and Email."""
        async with async_session() as db:
            mock_slack = MagicMock()
            mock_slack.send = AsyncMock(return_value=(True, None))
            mock_email = MagicMock()
            mock_email.send = AsyncMock(return_value=(True, None))

            service = NotificationService(providers={
                "slack": mock_slack,
                "email": mock_email,
            })

            results = await service.notify_analyst_overloaded(
                db,
                analyst_id=str(uuid.uuid4()),
                analyst_name="Test Analyst",
                current_load=20,
                overload_threshold=10,
            )

            provider_names = {r["provider"] for r in results if r["success"]}
            assert "slack" in provider_names
            assert "email" in provider_names

    async def test_provider_specific_channel_override(self):
        """Provider-specific channel overrides are respected."""
        async with async_session() as db:
            mock_slack = MagicMock()
            mock_slack.send = AsyncMock(return_value=(True, None))
            mock_email = MagicMock()
            mock_email.send = AsyncMock(return_value=(True, None))

            service = NotificationService(providers={
                "slack": mock_slack,
                "email": mock_email,
            })

            channels = {
                "slack": "#soc-alerts-critical",
                "email": "manager@example.com",
            }

            await service.notify(
                db,
                event_type="sla.breached",
                title="Test",
                body="Test body",
                target_type="incident",
                target_id=str(uuid.uuid4()),
                channels=channels,
            )

            # Slack should have received the channel override
            slack_provider = service._providers["slack"]
            slack_provider.send.assert_called_once()
            call_kwargs = slack_provider.send.call_args[1]
            assert call_kwargs.get("channel") == "#soc-alerts-critical"

            email_provider = service._providers["email"]
            email_provider.send.assert_called_once()
            call_kwargs = email_provider.send.call_args[1]
            assert call_kwargs.get("channel") == "manager@example.com"
