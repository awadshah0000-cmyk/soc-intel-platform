"""Pydantic schemas for SOAR Webhook Action management.

Supports CRUD operations, test execution, and log inspection.
"""

from __future__ import annotations

import ipaddress
import re
from datetime import datetime

from pydantic import BaseModel, Field, field_validator
from urllib.parse import urlparse

from models.soar_action import SOAR_TRIGGER_EVENTS, SOAR_HTTP_METHODS


# ── SSRF Protection ───────────────────────────────────────────────────
# Blocklisted hostname patterns (case-insensitive match on the host portion
# of the URL).  These prevent SSRF attacks against internal infrastructure.
#
# IP-literals (loopback, RFC 1918, link-local, etc.) are handled by the
# ``ipaddress.ip_address()`` check in ``_validate_webhook_url()`` — the
# patterns below exist only for hostname-based addresses that cannot be
# validated by the IP-address check.

_BLOCKED_HOST_PATTERNS: list[re.Pattern] = [
    # localhost (hostname form)
    re.compile(r"^localhost$", re.IGNORECASE),
    # Cloud metadata endpoint (exact match — IP literals are also caught by
    # the ``ipaddress.ip_address().is_global`` check below)
    re.compile(r"^169\.254\.169\.254$"),
    # Kubernetes internal domains
    re.compile(r"\.svc\.cluster\.local$", re.IGNORECASE),
    re.compile(r"^kubernetes(\..*)?$", re.IGNORECASE),
    # Docker internal
    re.compile(r"^host\.docker\.internal$", re.IGNORECASE),
]

# Bare hostnames that are always blocked (reverse-DNS or unqualified).
# IP literals are handled by the ``ipaddress.ip_address()`` check below.
_BLOCKED_BARE_HOSTNAMES: frozenset = frozenset({
    "localhost",
    "localhost.localdomain",
    "localhost6",
    "localhost6.localdomain6",
})


# ── SSRF validation function (shared between create and update) ────────


def _validate_webhook_url(url: str) -> str:
    """Validate a webhook URL: scheme, format, and SSRF blocklist.

    Raises ``ValueError`` if the URL is malformed or targets a blocked
    internal address.
    """
    parsed = urlparse(url)

    # ── Scheme check ────────────────────────────────────────────────────
    if parsed.scheme not in ("http", "https"):
        raise ValueError(
            "webhook_url must start with http:// or https://"
        )

    # ── Host presence check ─────────────────────────────────────────────
    host = parsed.hostname
    if not host:
        raise ValueError("webhook_url must have a valid host")

    # ── Bare hostname blocklist ─────────────────────────────────────────
    if host.lower() in _BLOCKED_BARE_HOSTNAMES:
        raise ValueError(
            f"webhook_url targets a blocked internal address: {host}"
        )

    # ── Regex pattern blocklist ─────────────────────────────────────────
    for pattern in _BLOCKED_HOST_PATTERNS:
        if pattern.search(host):
            raise ValueError(
                f"webhook_url targets a blocked internal address: {host}"
            )

    # ── IP address validation (block non-global IPs) ──────────────────────
    # This catches loopback (127.0.0.0/8, ::1), RFC 1918 private ranges,
    # link-local, CGNAT, reserved, and any other non-internet-routable IPs.
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        # Host is a hostname (not an IP literal) — passes regex checks, allow
        pass
    else:
        # Host is an IP literal — block if not globally routable
        if not addr.is_global:
            raise ValueError(
                f"webhook_url targets a non-internet-routable IP: {host}"
            )

    return url


# ── SOAR Action schemas ──────────────────────────────────────────────


class SOARActionCreate(BaseModel):
    """Payload for creating a new SOAR webhook action."""

    name: str = Field(
        ..., min_length=1, max_length=100,
        description="Unique human-readable name for this action",
    )
    description: str | None = Field(
        None, max_length=2000,
        description="Optional description of what this action does",
    )
    trigger_event: str = Field(
        ..., description=f"One of: {', '.join(sorted(SOAR_TRIGGER_EVENTS))}",
    )
    webhook_url: str = Field(
        ..., max_length=2048,
        description="HTTP/HTTPS endpoint URL",
    )
    http_method: str = Field(
        "POST", description="HTTP method: POST, PUT, or PATCH",
    )
    headers: dict | None = Field(
        None,
        description=(
            "Optional HTTP headers as a JSON object. "
            "Use {{ env.VARIABLE_NAME }} to reference environment variables."
        ),
    )
    template: dict | None = Field(
        None,
        description=(
            "Optional JSON body template with {{ variable }} substitution. "
            "Available variables: incident.id, incident.title, incident.severity, "
            "incident.status, decision.action, decision.reason, analyst.id, "
            "analyst.email, analyst.display_name, entities, ioc_verdict, url"
        ),
    )
    max_retries: int = Field(
        3, ge=0, le=10,
        description="Maximum retry attempts (0 = no retries)",
    )
    retry_delay_seconds: int = Field(
        60, ge=5, le=3600,
        description="Delay before first retry in seconds",
    )
    timeout_seconds: int = Field(
        30, ge=5, le=120,
        description="HTTP request timeout in seconds",
    )
    is_active: bool = Field(default=True)

    @field_validator("trigger_event")
    @classmethod
    def validate_trigger_event(cls, v: str) -> str:
        if v not in SOAR_TRIGGER_EVENTS:
            raise ValueError(
                f"Invalid trigger_event '{v}'. Must be one of: "
                f"{', '.join(sorted(SOAR_TRIGGER_EVENTS))}"
            )
        return v

    @field_validator("http_method")
    @classmethod
    def validate_http_method(cls, v: str) -> str:
        upper = v.upper()
        if upper not in SOAR_HTTP_METHODS:
            raise ValueError(
                f"Invalid http_method '{v}'. Must be one of: "
                f"{', '.join(sorted(SOAR_HTTP_METHODS))}"
            )
        return upper

    @field_validator("webhook_url")
    @classmethod
    def validate_webhook_url(cls, v: str) -> str:
        return _validate_webhook_url(v)


class SOARActionUpdate(BaseModel):
    """Payload for updating an existing SOAR action. All fields optional."""

    name: str | None = Field(None, min_length=1, max_length=100)
    description: str | None = Field(None, max_length=2000)
    trigger_event: str | None = None
    webhook_url: str | None = Field(None, max_length=2048)
    http_method: str | None = None
    headers: dict | None = None
    template: dict | None = None
    max_retries: int | None = Field(None, ge=0, le=10)
    retry_delay_seconds: int | None = Field(None, ge=5, le=3600)
    timeout_seconds: int | None = Field(None, ge=5, le=120)
    is_active: bool | None = None

    @field_validator("trigger_event")
    @classmethod
    def validate_trigger_event(cls, v: str | None) -> str | None:
        if v is not None and v not in SOAR_TRIGGER_EVENTS:
            raise ValueError(
                f"Invalid trigger_event '{v}'. Must be one of: "
                f"{', '.join(sorted(SOAR_TRIGGER_EVENTS))}"
            )
        return v

    @field_validator("http_method")
    @classmethod
    def validate_http_method(cls, v: str | None) -> str | None:
        if v is not None:
            upper = v.upper()
            if upper not in SOAR_HTTP_METHODS:
                raise ValueError(
                    f"Invalid http_method '{v}'. Must be one of: "
                    f"{', '.join(sorted(SOAR_HTTP_METHODS))}"
                )
            return upper
        return v

    @field_validator("webhook_url")
    @classmethod
    def validate_webhook_url(cls, v: str | None) -> str | None:
        if v is not None:
            return _validate_webhook_url(v)
        return v


class SOARActionResponse(BaseModel):
    """Public representation of a SOAR action."""

    id: str
    name: str
    description: str | None = None
    trigger_event: str
    webhook_url: str
    http_method: str
    headers: dict | None = None
    template: dict | None = None
    max_retries: int
    retry_delay_seconds: int
    timeout_seconds: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SOARActionListResponse(BaseModel):
    """Paginated list of SOAR actions."""

    items: list[SOARActionResponse]
    total: int


# ── SOAR Action Log schemas ──────────────────────────────────────────


class SOARActionLogResponse(BaseModel):
    """Public representation of a SOAR action execution attempt."""

    id: str
    action_id: str
    incident_id: str
    trigger_event: str
    webhook_url: str
    http_method: str
    request_headers: dict | None = None
    request_body: dict | None = None
    response_status: int | None = None
    response_body: str | None = None
    success: bool
    attempt_number: int
    error_message: str | None = None
    duration_ms: int | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class SOARActionLogListResponse(BaseModel):
    """Paginated list of SOAR action execution logs for an action."""

    items: list[SOARActionLogResponse]
    total: int
    limit: int
    offset: int


# ── Test execution schema ────────────────────────────────────────────


class SOARActionTestResult(BaseModel):
    """Result of a test execution for a SOAR action."""

    success: bool
    response_status: int | None = None
    response_body: str | None = None
    error_message: str | None = None
    duration_ms: int | None = None
    request_preview: dict | None = Field(
        None,
        description="Preview of what would be sent (template with dummy values)",
    )
