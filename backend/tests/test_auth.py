"""Integration tests for authentication and RBAC.

Uses the ``real_auth_client`` fixture which bypasses the mock auth
overrides and tests the real JWT auth flow.

Tests cover:
* User registration (201, 409, 422)
* User login (200 with token, 401 on bad credentials)
* GET /auth/me with valid/invalid tokens (200, 401)
* Protected routes reject anonymous requests (401)
* Authenticated user can access protected routes (200)
* Health endpoint is public (200)

Each test that registers a user uses a UUID-based email to avoid
collisions from the shared in-memory SQLite database.
"""

import uuid

import pytest

# ── Unique email helpers ──────────────────────────────────────────────


def _unique_email(prefix: str) -> str:
    """Return a unique email for test isolation."""
    return f"{prefix}_{uuid.uuid4().hex[:8]}@test.com"



# ── Registration tests ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_register_creates_user(real_auth_client):
    """POST /api/routes/auth/register creates a user with analyst role."""
    client, _ = real_auth_client
    email = _unique_email("new_user")
    resp = await client.post(
        "/api/routes/auth/register",
        json={"email": email, "password": "password123"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert "id" in body
    assert body["email"] == email
    assert body["role"] == "analyst"
    assert body["is_active"] is True


@pytest.mark.asyncio
async def test_register_duplicate_email(real_auth_client):
    """Registering with an existing email returns 409."""
    client, _ = real_auth_client
    email = _unique_email("dupe")
    # Register once
    resp1 = await client.post(
        "/api/routes/auth/register",
        json={"email": email, "password": "password123"},
    )
    assert resp1.status_code == 201

    # Register again with same email
    resp2 = await client.post(
        "/api/routes/auth/register",
        json={"email": email, "password": "password456"},
    )
    assert resp2.status_code == 409
    assert "already exists" in resp2.json()["detail"].lower()


@pytest.mark.asyncio
async def test_register_short_password(real_auth_client):
    """Password shorter than 8 chars is rejected by Pydantic."""
    client, _ = real_auth_client
    resp = await client.post(
        "/api/routes/auth/register",
        json={"email": _unique_email("short"), "password": "short"},
    )
    assert resp.status_code == 422


# ── Login tests ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_login_returns_jwt(real_auth_client):
    """Successful login returns a valid JWT."""
    client, _ = real_auth_client
    email = _unique_email("login_test")

    await client.post(
        "/api/routes/auth/register",
        json={"email": email, "password": "password123"},
    )

    resp = await client.post(
        "/api/routes/auth/login",
        json={"email": email, "password": "password123"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "access_token" in body
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0
    # JWT has 3 dot-separated base64 segments
    assert len(body["access_token"].split(".")) == 3


@pytest.mark.asyncio
async def test_login_invalid_password(real_auth_client):
    """Wrong password returns 401."""
    client, _ = real_auth_client
    email = _unique_email("badpw")

    await client.post(
        "/api/routes/auth/register",
        json={"email": email, "password": "password123"},
    )

    resp = await client.post(
        "/api/routes/auth/login",
        json={"email": email, "password": "wrongpassword"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_login_nonexistent_user(real_auth_client):
    """Login for non-existent email returns 401."""
    client, _ = real_auth_client
    resp = await client.post(
        "/api/routes/auth/login",
        json={"email": _unique_email("nobody"), "password": "password123"},
    )
    assert resp.status_code == 401


# ── GET /auth/me tests ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_me_authenticated(real_auth_client):
    """GET /auth/me returns current user details with permissions."""
    client, headers = real_auth_client
    resp = await client.get("/api/routes/auth/me", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert "real_auth_" in body["email"]  # UUID-based email from fixture
    assert body["role"] == "analyst"
    assert "permissions" in body
    assert "incidents:read" in body["permissions"]
    assert "users:manage" not in body["permissions"]


@pytest.mark.asyncio
async def test_get_me_unauthenticated(real_auth_client):
    """GET /auth/me without token returns 401."""
    client, _ = real_auth_client
    resp = await client.get("/api/routes/auth/me")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_get_me_invalid_token(real_auth_client):
    """GET /auth/me with garbage token returns 401."""
    client, _ = real_auth_client
    resp = await client.get(
        "/api/routes/auth/me",
        headers={"Authorization": "Bearer invalid.token.here"},
    )
    assert resp.status_code == 401


# ── Protected routes reject anonymous ─────────────────────────────────


@pytest.mark.asyncio
async def test_anonymous_rejected_ingest(real_auth_client):
    """POST /ingest without token returns 401."""
    client, _ = real_auth_client
    resp = await client.post(
        "/api/routes/ingest",
        json={"source": "generic", "event_type": "test", "severity": "low"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_anonymous_rejected_investigation(real_auth_client):
    """GET /investigation/{id} without token returns 401."""
    client, _ = real_auth_client
    resp = await client.get("/api/routes/investigation/some-id")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_anonymous_rejected_entities(real_auth_client):
    """GET /entities without token returns 401."""
    client, _ = real_auth_client
    resp = await client.get("/api/routes/entities")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_anonymous_rejected_incidents(real_auth_client):
    """GET /incidents without token returns 401."""
    client, _ = real_auth_client
    resp = await client.get("/api/routes/incidents")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_anonymous_rejected_decisions(real_auth_client):
    """POST /investigation/{id}/action without token returns 401."""
    client, _ = real_auth_client
    resp = await client.post(
        "/api/routes/investigation/some-id/action",
        json={"action": "dismiss", "analyst_id": "test"},
    )
    assert resp.status_code == 401


# ── Authenticated access ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_authenticated_can_access_all_routes(real_auth_client):
    """Authenticated analyst can access all protected routes."""
    client, headers = real_auth_client

    # Ingest
    resp = await client.post(
        "/api/routes/ingest",
        json={"source": "generic", "event_type": "test", "severity": "low"},
        headers=headers,
    )
    assert resp.status_code == 201
    incident_id = resp.json()["incident_id"]

    # Investigation
    resp = await client.get(
        f"/api/routes/investigation/{incident_id}",
        headers=headers,
    )
    assert resp.status_code == 200

    # Decision
    resp = await client.post(
        f"/api/routes/investigation/{incident_id}/action",
        json={"action": "dismiss", "analyst_id": "analyst-01"},
        headers=headers,
    )
    assert resp.status_code == 201

    # Entities
    resp = await client.get("/api/routes/entities", headers=headers)
    assert resp.status_code == 200

    # Incidents queue
    resp = await client.get("/api/routes/incidents", headers=headers)
    assert resp.status_code == 200


# ── PATCH /auth/me (profile update) tests ────────────────────────────


@pytest.mark.asyncio
async def test_update_me_display_name(real_auth_client):
    """PATCH /auth/me updates the display_name."""
    client, headers = real_auth_client

    resp = await client.patch(
        "/api/routes/auth/me",
        json={"display_name": "Updated Analyst"},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["display_name"] == "Updated Analyst"
    assert body["id"] is not None
    assert body["email"] is not None
    assert body["role"] is not None
    assert "permissions" in body
    assert "incidents:read" in body["permissions"]


@pytest.mark.asyncio
async def test_update_me_empty_body(real_auth_client):
    """PATCH /auth/me with empty body returns current profile unchanged."""
    client, headers = real_auth_client

    # Get current profile first
    profile_before = await client.get("/api/routes/auth/me", headers=headers)
    assert profile_before.status_code == 200
    original_name = profile_before.json()["display_name"]

    # Send empty body
    resp = await client.patch(
        "/api/routes/auth/me",
        json={},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["display_name"] == original_name  # Unchanged


@pytest.mark.asyncio
async def test_update_me_requires_auth(real_auth_client):
    """PATCH /auth/me without token returns 401."""
    client, _ = real_auth_client

    resp = await client.patch(
        "/api/routes/auth/me",
        json={"display_name": "Hacker"},
    )
    assert resp.status_code == 401


# ── Health is public ──────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_health_is_public(real_auth_client):
    """GET /health works without authentication."""
    client, _ = real_auth_client
    resp = await client.get("/health")
    assert resp.status_code == 200
