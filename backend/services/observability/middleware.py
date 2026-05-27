"""FastAPI middleware for HTTP request metrics.

Automatically captures:
* Request count by method, route, and response status.
* Request duration histogram by method and route.

Route templating
=================
The middleware strips dynamic path parameters (e.g. ``/incidents/{id}/claim``)
by matching registered routes via FastAPI's ``scope["route"]``.  If no
matching route is found, the raw path is used with a fallback label.
"""

from __future__ import annotations

import logging
import time

from fastapi import FastAPI, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.routing import Match
from starlette.types import ASGIApp

from services.observability.metrics import (
    HTTP_REQUESTS_TOTAL,
    HTTP_REQUEST_DURATION_SECONDS,
)

logger = logging.getLogger(__name__)


class PrometheusMiddleware(BaseHTTPMiddleware):
    """FastAPI middleware that records HTTP request metrics.

    Usage in ``app.add_middleware`` or ``@app.middleware("http")``::

        from services.observability.middleware import PrometheusMiddleware
        app.add_middleware(PrometheusMiddleware)
    """

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next):
        start_time = time.monotonic()

        response = await call_next(request)

        duration = time.monotonic() - start_time

        # Resolve route template for clean metric labels
        route_label = _resolve_route_label(request)

        # Increment request counter
        HTTP_REQUESTS_TOTAL.labels(
            method=request.method,
            route=route_label,
            status=str(response.status_code),
        ).inc()

        # Observe duration
        HTTP_REQUEST_DURATION_SECONDS.labels(
            method=request.method,
            route=route_label,
        ).observe(duration)

        return response


def _resolve_route_label(request: Request) -> str:
    """Extract the route template (e.g. ``/api/routes/incidents/{incident_id}/claim``).

    Returns ``<unknown>`` if the path cannot be resolved to a registered route.
    """
    if request.scope.get("route"):
        return request.scope["route"].path  # type: ignore[union-attr]

    # Fallback: try matching against all registered routes
    for route in request.app.routes:
        match, _ = route.matches(request.scope)
        if match == Match.FULL:
            return route.path

    return "<unknown>"


def setup_prometheus_middleware(app: FastAPI) -> None:
    """Register the Prometheus middleware on the FastAPI app."""
    app.add_middleware(PrometheusMiddleware)
    logger.info("Prometheus HTTP metrics middleware registered")
