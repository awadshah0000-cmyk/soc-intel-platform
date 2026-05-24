"""Tests for the WebSocket infrastructure — manager, events, and ingest wiring.

Uses mocked WebSocket connections to avoid transport library dependencies.
Components tested in isolation:
1. ``ConnectionManager`` — connect, disconnect, broadcast
2. ``_build_ws_event`` — event shape conforms to schema
3. Ingest pipeline calls ``broadcast_alert_created`` (smoke test via mock)
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from api.routes.realtime import _build_ws_event, broadcast_alert_created
from services.websocket.manager import ConnectionManager, manager


# ── Connection Manager ─────────────────────────────────────────────────


class _MockWebSocket:
    """Minimal mock that mimics FastAPI's WebSocket for testing."""

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.accepted = False
        self.closed = False
        self.close_code: int | None = None

    async def accept(self) -> None:
        self.accepted = True

    async def send_text(self, text: str) -> None:
        self.sent.append(text)

    async def close(self, code: int = 1000) -> None:
        self.closed = True
        self.close_code = code


@pytest.mark.asyncio
async def test_manager_connect_adds_client():
    """Manager should accept and track a new client."""
    manager = ConnectionManager()
    ws = _MockWebSocket()

    cid = await manager.connect(ws)

    assert ws.accepted is True
    assert manager.active_count == 1
    assert cid is not None


@pytest.mark.asyncio
async def test_manager_disconnect_removes_client():
    """Manager should remove a client on disconnect."""
    manager = ConnectionManager()
    ws = _MockWebSocket()

    await manager.connect(ws)
    assert manager.active_count == 1

    manager.disconnect(ws)
    assert manager.active_count == 0


@pytest.mark.asyncio
async def test_manager_broadcast_sends_to_all():
    """Broadcast should deliver the same message to all connected clients."""
    manager = ConnectionManager()
    ws1 = _MockWebSocket()
    ws2 = _MockWebSocket()

    await manager.connect(ws1)
    await manager.connect(ws2)

    sent = await manager.broadcast({"event": "test", "payload": {"ok": True}})

    assert sent == 2
    assert len(ws1.sent) == 1
    assert len(ws2.sent) == 1

    msg1 = json.loads(ws1.sent[0])
    msg2 = json.loads(ws2.sent[0])
    assert msg1["event"] == "test"
    assert msg1 == msg2


@pytest.mark.asyncio
async def test_manager_broadcast_drops_stale_clients():
    """Broadcast should not crash when a client has disconnected."""
    manager = ConnectionManager()
    ws1 = _MockWebSocket()
    ws2 = _MockWebSocket()

    await manager.connect(ws1)
    cid2 = await manager.connect(ws2)
    manager.disconnect(ws2)

    # Simulate ws2 being stale — broadcast should handle gracefully
    # By making ws2.send_text raise an error
    async def _broken_send(*_):
        raise ConnectionError("gone")

    ws2.send_text = _broken_send  # type: ignore[method-assign]

    sent = await manager.broadcast({"event": "test"})
    assert sent == 1  # Only ws1 received it
    assert cid2 not in manager._connections


@pytest.mark.asyncio
async def test_manager_broadcast_empty_pool():
    """Broadcast with no clients should return 0."""
    manager = ConnectionManager()
    sent = await manager.broadcast({"event": "test"})
    assert sent == 0


# ── Event builder ──────────────────────────────────────────────────────


def test_build_ws_event_shape():
    """_build_ws_event should return a dict matching ws-alert-event.json."""
    payload = {"alert_id": "abc-123", "source": "wazuh", "severity": "high"}
    event = _build_ws_event("alert.created", payload)

    assert event["event"] == "alert.created"
    assert event["payload"] == payload
    assert "timestamp" in event
    # Should be ISO 8601 with Z suffix
    assert event["timestamp"].endswith("Z")


def test_build_ws_event_accepts_all_event_types():
    """All four event types from the contract should work."""
    for event_type in ("alert.created", "alert.updated", "incident.updated", "decision.recorded"):
        event = _build_ws_event(event_type, {"dummy": True})
        assert event["event"] == event_type


# ── Broadcast helper (smoke test with mock manager) ────────────────────


@pytest.mark.asyncio
async def test_broadcast_alert_created_smoke():
    """broadcast_alert_created should call manager.broadcast with a valid event."""
    with patch("api.routes.realtime.manager") as mock_mgr:
        mock_mgr.broadcast = AsyncMock(return_value=1)

        sent = await broadcast_alert_created(
            alert_id="alert-1",
            incident_id="inc-1",
            source="wazuh",
            severity="high",
            fingerprint="abc123",
            priority_score=75.0,
            triage_level="high",
            entity_count=3,
            is_new_incident=True,
        )

        assert sent == 1
        mock_mgr.broadcast.assert_awaited_once()

        # Verify the broadcast message shape
        call_args = mock_mgr.broadcast.await_args[0][0]
        assert call_args["event"] == "alert.created"
        assert call_args["payload"]["alert_id"] == "alert-1"
        assert call_args["payload"]["source"] == "wazuh"
        assert call_args["payload"]["severity"] == "high"
        assert call_args["payload"]["is_new_incident"] is True


# ── Ingest → broadcast integration test ────────────────────────────────


@pytest.mark.asyncio
async def test_ingest_triggers_broadcast():
    """Ingesting an alert should call ``manager.broadcast`` with an
    ``alert.created`` event."""
    # Patch the module-level manager singleton before importing app
    with patch("api.routes.realtime.manager") as mock_mgr:
        mock_mgr.broadcast = AsyncMock(return_value=1)

        # Import app after patching so the realtime module uses our mock
        from app.main import app
        from db.session import init_db

        await init_db()

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/routes/ingest",
                json={
                    "source": "wazuh",
                    "event_type": "malware_detected",
                    "severity": "critical",
                    "title": "Integration WS test",
                },
            )

        assert resp.status_code == 201
        ingest_data = resp.json()

        # Verify broadcast was called with the correct event
        mock_mgr.broadcast.assert_awaited_once()
        call_args = mock_mgr.broadcast.await_args[0][0]
        assert call_args["event"] == "alert.created"
        assert call_args["payload"]["alert_id"] == ingest_data["alert_id"]
        assert call_args["payload"]["source"] == "wazuh"
        # Wazuh normalizer maps severity from rule.level; with no rule
        # data the default level 0 maps to "low"
        assert call_args["payload"]["severity"] == "low"
        assert call_args["payload"]["is_new_incident"] is True
