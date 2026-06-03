"""Tests for the health check and metrics endpoints."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.asyncio
async def test_health_check():
    """GET /health should return status ok (or degraded without DB)."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert "status" in body
    # DB may or may not be connected in test, but the endpoint should return 200 either way
    assert body["status"] in ("ok", "degraded")


@pytest.mark.asyncio
async def test_metrics_endpoint():
    """GET /metrics returns Prometheus-formatted output."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/metrics")
    assert response.status_code == 200
    # Prometheus content type
    assert "text/plain" in response.headers.get("content-type", "")
    # Body should contain Prometheus HELP lines
    body = response.text
    assert len(body) > 0
    assert "# HELP" in body, "Prometheus metrics should contain HELP lines"
