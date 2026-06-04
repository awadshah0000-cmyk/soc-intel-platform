"""Shared test fixtures for all integration tests.

Overrides auth dependencies so existing tests don't need tokens.
Auth-specific tests in test_auth.py test the real auth flow.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import pytest_asyncio
from httpx import ASGITransport, AsyncClient

# ── Bootstrap environment variables BEFORE any app imports ────────────
# These must be set before importing ``app.main`` so that
# ``core.config.Settings`` picks them up at module-init time.

# The Settings model now rejects the default "change-me-in-production"
# placeholder, so we set a test-specific secret here.
os.environ.setdefault("JWT_SECRET", "test-secret-not-valid-for-production")
os.environ["SOC_TESTING"] = "true"

# ── Monkey-patch slowapi BEFORE route modules are imported ──────────
# slowapi 0.1.9's @limiter.limit decorator uses a wrapper with *args, **kwargs
# that confuses FastAPI's body-parameter detection, causing all Pydantic body
# models on rate-limited routes to be treated as query parameters (422 error).
#
# By making limit() return the original function unwrapped, we:
# 1. Preserve FastAPI's ability to correctly detect body parameters
# 2. Disable rate limiting in tests (no 429 errors)
# 3. Leave production slowapi code completely untouched
#
# The SlowAPIMiddleware remains registered but finds no route limits,
# so it passes all requests through without rate-limit checks.
import slowapi.extension

_original_slowapi_limit = slowapi.extension.Limiter.limit


def _noop_limit(self, limit_value, **kwargs):
    """No-op: returns the original function unwrapped.

    slowapi's ``@limiter.limit()`` decorator is still called at decoration
    time, but this implementation simply returns the original ``func``
    unchanged, so FastAPI sees the untouched function signature for correct
    body-parameter detection.
    """

    def decorator(func):
        return func

    return decorator


slowapi.extension.Limiter.limit = _noop_limit

from app.main import app
from db.session import init_db
from models.user import User
from services.auth import hash_password, get_current_user


# ── Mock auth user ────────────────────────────────────────────────────


class _TestUser(User):
    """A stand-in User model used for test auth overrides."""

    def __init__(self, **kwargs):
        kwargs.setdefault("id", str(uuid.uuid4()))
        kwargs.setdefault("email", "test@test.com")
        kwargs.setdefault("hashed_password", hash_password("testpass123"))
        kwargs.setdefault("display_name", "Test User")
        kwargs.setdefault("role", "admin")
        kwargs.setdefault("is_active", True)
        kwargs.setdefault("created_at", datetime.now(timezone.utc))
        kwargs.setdefault("updated_at", datetime.now(timezone.utc))
        super().__init__(**kwargs)


async def _mock_get_current_user():
    """Override for get_current_user — returns an admin user.

    Admin role passes all require_role() checks because the role
    hierarchy is viewer < analyst < admin.
    """
    return _TestUser()


# ── Fixtures ──────────────────────────────────────────────────────────


@pytest_asyncio.fixture(autouse=True)
async def _setup_db():
    """Ensure all tables exist before each test and clean data after.

    Creates tables if not present; cleans all data after each test to
    prevent cross-test contamination.
    """
    # Import ALL models so they register with Base.metadata
    from models.alert import Alert  # noqa: F401
    from models.audit_log import AuditLog  # noqa: F401
    from models.decision import Decision  # noqa: F401
    from models.dlq_entry import DLQEntry  # noqa: F401
    from models.entity import AlertEntityMap, Entity  # noqa: F401
    from models.enrichment import EnrichedAlert  # noqa: F401
    from models.incident import Incident, IncidentSummary  # noqa: F401
    from models.ioc import IOCResult  # noqa: F401
    from models.notification_log import NotificationLog  # noqa: F401
    from models.user import User  # noqa: F401
    from models.attachment import Attachment  # noqa: F401
    from models.comment import Comment  # noqa: F401
    from models.timeline_event import TimelineEvent  # noqa: F401
    from models.sla_policy import SLAPolicy  # noqa: F401
    from models.sla_breach import SLABreach  # noqa: F401
    from models.escalation_rule import EscalationRule  # noqa: F401
    from models.escalation_event import EscalationEvent  # noqa: F401
    from models.soar_action import SOARAction, SOARActionLog  # noqa: F401

    await init_db()
    yield

    # ── Clean all data after each test ─────────────────────────────────
    from db.session import engine

    # Foreign-key-safe deletion order (leaf tables first)
    async with engine.begin() as conn:
        for table in [SOARActionLog, SOARAction, TimelineEvent, Attachment, Comment, EscalationEvent, EscalationRule, SLABreach, SLAPolicy, IOCResult, AlertEntityMap, Decision, EnrichedAlert,
                      IncidentSummary, Alert, Incident, Entity, DLQEntry,
                      AuditLog, NotificationLog, User]:
            await conn.execute(table.__table__.delete())


@pytest_asyncio.fixture(autouse=True)
def _override_auth():
    """Override auth so all tests pass without tokens.

    Only test_auth.py tests real auth — it uses the ``real_auth_client``
    fixture which clears overrides.
    """
    app.dependency_overrides.clear()
    app.dependency_overrides[get_current_user] = _mock_get_current_user
    yield
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def client():
    """Test client — routes are protected by mock auth (admin user)."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


# ── Auth test support ─────────────────────────────────────────────────


@pytest_asyncio.fixture
async def real_auth_client():
    """Test client WITHOUT auth overrides — uses real JWT auth.

    Only for use in test_auth.py. Creates a unique user per test run
    (UUID-based email) to avoid collisions from shared in-memory DB.
    Returns the client plus auth headers.

    Every call performs register + login.  In test mode (``SOC_TESTING=true``)
    the rate limiter is disabled so all 19+ tests in ``test_auth.py`` can
    run without hitting 429 errors.

    Raises
    ------
    RuntimeError
        If register or login fails — includes the HTTP response body
        for debugging instead of a cryptic ``KeyError``.
    """
    app.dependency_overrides.clear()

    _email = f"real_auth_{uuid.uuid4().hex[:8]}@test.com"

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # ── Register a unique user ────────────────────────────────────
        reg_resp = await ac.post(
            "/api/routes/auth/register",
            json={"email": _email, "password": "testpass123", "display_name": "Real Auth User"},
        )
        if reg_resp.status_code != 201:
            raise RuntimeError(
                f"real_auth_client: register failed (HTTP {reg_resp.status_code}). "
                f"Body: {reg_resp.text}"
            )

        # ── Login to get a real JWT ───────────────────────────────────
        login_resp = await ac.post(
            "/api/routes/auth/login",
            json={"email": _email, "password": "testpass123"},
        )
        if login_resp.status_code != 200:
            raise RuntimeError(
                f"real_auth_client: login failed (HTTP {login_resp.status_code}). "
                f"Body: {login_resp.text}"
            )

        body = login_resp.json()
        if "access_token" not in body:
            raise RuntimeError(
                "real_auth_client: login response is missing 'access_token'. "
                f"Response body: {body}"
            )

        token = body["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        yield ac, headers

    # Restore overrides for remaining tests so mock-auth tests still work
    app.dependency_overrides[get_current_user] = _mock_get_current_user
