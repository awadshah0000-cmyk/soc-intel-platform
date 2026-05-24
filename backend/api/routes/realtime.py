"""WebSocket endpoints — real-time alert streaming.

``/ws/alerts``
    Authenticated WebSocket that streams ``alert.created``,
    ``alert.updated``, ``incident.updated``, and
    ``decision.recorded`` events as they happen.

Authentication
    The JWT token is passed as a query parameter (``?token=xxx``)
    because the browser WebSocket API cannot set custom HTTP headers
    during the handshake.  The token is validated via the same
    ``decode_access_token`` used by HTTP endpoints.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status

from services.auth.service import decode_access_token
from services.websocket.manager import manager

logger = logging.getLogger(__name__)

router = APIRouter(tags=["realtime"])

# ── Role gate for WebSocket connections ────────────────────────────────

_MIN_WS_ROLE = "viewer"


def _authenticate_websocket(websocket: WebSocket) -> dict | None:
    """Authenticate a WebSocket connection via JWT query parameter.

    Returns the decoded claims dict on success, or ``None`` if the token
    is missing, invalid, or the role is insufficient.

    Details are logged on failure; no exception is raised — the caller
    is responsible for closing the connection.
    """
    token = websocket.query_params.get("token")
    if not token:
        logger.warning("WebSocket connection rejected — no token")
        return None

    claims = decode_access_token(token)
    if claims is None or "sub" not in claims:
        logger.warning("WebSocket connection rejected — invalid/expired token")
        return None

    # Enforce minimum role requirement
    role = claims.get("role", "viewer")
    role_hierarchy = {"viewer": 0, "analyst": 1, "admin": 2}
    if role_hierarchy.get(role, -1) < role_hierarchy[_MIN_WS_ROLE]:
        logger.warning(
            "WebSocket connection rejected — insufficient role: %s",
            role,
        )
        return None

    logger.info(
        "WebSocket authenticated",
        extra={"event": "ws.auth", "user_id": claims.get("sub"), "role": role},
    )
    return claims


# ── Event helpers ──────────────────────────────────────────────────────


def _build_ws_event(
    event_type: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Build a WS event dict conforming to ``ws-alert-event.json``.

    See ``backend/Contracts/web_socket/ws-alert-event.json`` for the
    full schema.
    """
    return {
        "event": event_type,
        "payload": payload,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


# ── WebSocket endpoint ─────────────────────────────────────────────────


@router.websocket("/ws/alerts")
async def alert_websocket(websocket: WebSocket) -> None:
    """Real-time alert feed — requires a valid JWT ``?token=`` query param.

    On authentication failure the server closes the connection with
    ``1008`` (``POLICY_VIOLATION``).

    Once connected the client receives JSON messages matching the
    ``ws-alert-event.json`` schema.  The server does **not** expect
    any messages from the client (ping/pong is handled by the
    infrastructure).
    """
    # ── Step 1: Authenticate via query parameter ──────────────────────
    claims = _authenticate_websocket(websocket)
    if claims is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    client_id: str = claims["sub"]

    # ── Step 2: Accept and manage connection ──────────────────────────
    cid = await manager.connect(websocket, client_id=client_id)

    try:
        # Keep the connection open — we only push events, never receive
        while True:
            raw = await websocket.receive_text()
            # If the client sends a "ping" frame, respond with "pong"
            # (some infrastructure requires this; we silently ignore
            #  everything else)
            if raw.strip().lower() == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        logger.exception("WebSocket error for client %s", cid)
        manager.disconnect(websocket)


# ── Public broadcast helpers (used by other route handlers) ────────────


async def broadcast_alert_created(
    alert_id: str,
    incident_id: str,
    source: str,
    severity: str,
    fingerprint: str,
    priority_score: float | None,
    triage_level: str,
    entity_count: int,
    is_new_incident: bool,
) -> int:
    """Broadcast an ``alert.created`` event to all connected clients.

    Returns the number of clients the message was sent to.
    """
    payload = {
        "alert_id": alert_id,
        "incident_id": incident_id,
        "source": source,
        "severity": severity,
        "fingerprint": fingerprint,
        "priority_score": priority_score,
        "triage_level": triage_level,
        "entity_count": entity_count,
        "is_new_incident": is_new_incident,
    }
    event = _build_ws_event("alert.created", payload)
    return await manager.broadcast(event)
