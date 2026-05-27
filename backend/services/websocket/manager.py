"""WebSocket connection manager — tracks active clients and broadcasts.

Singleton pattern via module-level ``manager`` instance.  Thread-safe
for async use (single event loop).  Each connected client gets a unique
``client_id`` so we can log or selectively disconnect later.
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from fastapi import WebSocket

from services.observability import WS_CONNECTIONS_ACTIVE, WS_CONNECTIONS_TOTAL, WS_MESSAGES_BROADCAST_TOTAL

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages active WebSocket connections with broadcast support.

    Usage::

        from services.websocket.manager import manager

        # In an endpoint:
        await manager.connect(websocket)
        try:
            while True:
                data = await websocket.receive_text()
                ...
        except WebSocketDisconnect:
            manager.disconnect(websocket)
    """

    def __init__(self) -> None:
        self._connections: dict[str, WebSocket] = {}

    @property
    def active_count(self) -> int:
        return len(self._connections)

    async def connect(self, websocket: WebSocket, client_id: str | None = None) -> str:
        """Accept a WebSocket connection and register it.

        Returns the assigned ``client_id``.
        """
        cid = client_id or str(uuid.uuid4())
        await websocket.accept()
        self._connections[cid] = websocket
        WS_CONNECTIONS_ACTIVE.set(self.active_count)
        WS_CONNECTIONS_TOTAL.labels(event_type="connect").inc()
        logger.info(
            "WebSocket client connected",
            extra={"event": "ws.connect", "client_id": cid, "total": self.active_count},
        )
        return cid

    def disconnect(self, websocket: WebSocket) -> str | None:
        """Remove a connection from the pool.  Returns its client_id or None."""
        for cid, ws in list(self._connections.items()):
            if ws is websocket:
                del self._connections[cid]
                WS_CONNECTIONS_ACTIVE.set(self.active_count)
                WS_CONNECTIONS_TOTAL.labels(event_type="disconnect").inc()
                logger.info(
                    "WebSocket client disconnected",
                    extra={"event": "ws.disconnect", "client_id": cid, "total": self.active_count},
                )
                return cid
        return None

    async def broadcast(self, message: dict[str, Any]) -> int:
        """Send a JSON message to every connected client.

        Silently drops clients that have disconnected (removes them
        from the pool).  Returns the number of successful sends.
        """
        payload = json.dumps(message, default=str)
        dead: list[str] = []
        sent = 0

        for cid, ws in list(self._connections.items()):
            try:
                await ws.send_text(payload)
                sent += 1
            except Exception:
                dead.append(cid)

        for cid in dead:
            self._connections.pop(cid, None)
            WS_CONNECTIONS_ACTIVE.set(self.active_count)
            WS_CONNECTIONS_TOTAL.labels(event_type="disconnect").inc()
            logger.info(
                "Removed stale WebSocket client",
                extra={"event": "ws.stale", "client_id": cid, "total": self.active_count},
            )

        WS_MESSAGES_BROADCAST_TOTAL.inc(sent)
        return sent


# ── Module-level singleton ─────────────────────────────────────────────

manager = ConnectionManager()
