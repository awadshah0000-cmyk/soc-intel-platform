"""Template engine for SOAR webhook payload construction and sensitive-value redaction.

Provides:
* ``render_template()`` — substitutes ``{{ variable }}`` placeholders with
  real values from the execution context.
* ``scrub_sensitive_headers()`` — redacts secret header values before logging.
* ``REDACTED_PLACEHOLDER`` — sentinel used in log storage.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

logger = logging.getLogger(__name__)

# ── Sentinel for redacted values ──────────────────────────────────────

REDACTED_PLACEHOLDER = "**REDACTED**"

# ── Variable pattern ──────────────────────────────────────────────────

_VARIABLE_PATTERN = re.compile(r"\{\{\s*(\S+?)\s*\}\}")

# ── Known sensitive header keys ───────────────────────────────────────

_SENSITIVE_HEADER_KEYS = frozenset({
    k.lower() for k in {
        "authorization",
        "x-api-key",
        "api-key",
        "x-api-token",
        "api-token",
        "x-auth-token",
        "auth-token",
        "bearer",
        "x-access-token",
        "access-token",
        "token",
        "secret",
        "x-secret",
        "app-secret",
        "client-secret",
        "x-signature",
        "signature",
        "password",
        "x-password",
        "cookie",
        "set-cookie",
        "x-csrf-token",
        "csrf-token",
        "x-requested-by",
    }
})

# ── Environment variable cache ────────────────────────────────────────

_env_cache: dict[str, str] = {}


def _resolve_env_var(name: str) -> str:
    """Resolve ``{{ env.VARIABLE_NAME }}`` references.

    Results are cached to avoid repeated ``os.environ`` lookups.
    Missing variables return an empty string and log a warning.
    """
    if name in _env_cache:
        return _env_cache[name]

    value = os.environ.get(name, "")
    if not value:
        logger.warning(
            "SOAR template: environment variable '%s' is not set — using empty string",
            name,
        )
    _env_cache[name] = value
    return value


# ── Context builder ───────────────────────────────────────────────────

def build_template_context(
    incident: dict[str, Any] | None = None,
    decision: dict[str, Any] | None = None,
    escalation: dict[str, Any] | None = None,
    analyst: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a flattened context dict for template substitution.

    The context is structured so templates can reference variables
    by simple dot-notation keys::

        {{ incident.id }}
        {{ incident.title }}
        {{ decision.action }}
        {{ analyst.display_name }}
        {{ entities }}
        {{ ioc_verdict }}

    ``extra`` is merged into the root for ad-hoc variables.
    """
    ctx: dict[str, Any] = {}

    if incident:
        ctx["incident"] = {
            "id": incident.get("id", ""),
            "title": incident.get("title", ""),
            "description": incident.get("description", ""),
            "severity": incident.get("severity", ""),
            "status": incident.get("status", ""),
            "confidence_score": str(incident.get("confidence_score", 0)),
            "assigned_to": incident.get("assigned_to", ""),
        }

    if decision:
        ctx["decision"] = {
            "action": decision.get("action", ""),
            "reason": decision.get("reason", ""),
            "analyst_id": decision.get("analyst_id", ""),
        }

    if escalation:
        ctx["escalation"] = {
            "level": str(escalation.get("level", 0)),
            "from_role": escalation.get("from_role", ""),
            "to_role": escalation.get("to_role", ""),
            "reason": escalation.get("reason", ""),
            "rule_name": escalation.get("rule_name", ""),
        }

    if analyst:
        ctx["analyst"] = {
            "id": analyst.get("id", ""),
            "email": analyst.get("email", ""),
            "display_name": analyst.get("display_name", ""),
        }

    ctx["entities"] = json.dumps(incident.get("entities", [])) if incident else "[]"
    ctx["ioc_verdict"] = incident.get("ioc_verdict", "") if incident else ""
    ctx["url"] = incident.get("url", "") if incident else ""

    if extra:
        ctx.update(extra)

    return ctx


# ── Template rendering ────────────────────────────────────────────────

def render_template(
    template: dict[str, Any] | None,
    context: dict[str, Any],
) -> dict[str, Any] | None:
    """Recursively substitute ``{{ variable }}`` placeholders in a template.

    Walks the template dict/values and replaces any ``{{ key }}`` patterns
    with the corresponding value from ``context``.

    Supports:
    * Nested keys: ``{{ incident.id }}`` → ``context["incident"]["id"]``
    * Environment variables: ``{{ env.API_KEY }}`` → ``os.environ["API_KEY"]``
    * Missing variables: resolves to empty string (with warning)

    Returns a new dict with all substitutions applied. Returns ``None``
    if the input template is ``None``.
    """
    if template is None:
        return None

    def _resolve_value(match: re.Match) -> str:
        key = match.group(1).strip()

        # Environment variable references
        if key.startswith("env."):
            return _resolve_env_var(key[4:])

        # Dot-notation context lookup
        parts = key.split(".")
        value: Any = context
        for part in parts:
            if isinstance(value, dict):
                value = value.get(part, "")
            else:
                logger.warning(
                    "SOAR template: cannot resolve '%s' — '%s' is not a dict",
                    key, part,
                )
                return ""

        if value is None:
            return ""
        if not isinstance(value, (str, int, float, bool)):
            return str(value)
        return str(value)

    def _walk(value: Any) -> Any:
        if isinstance(value, str):
            return _VARIABLE_PATTERN.sub(_resolve_value, value)
        if isinstance(value, dict):
            return {k: _walk(v) for k, v in value.items()}
        if isinstance(value, list):
            return [_walk(v) for v in value]
        return value

    return _walk(template)


# ── Sensitive-value redaction ─────────────────────────────────────────

_SENSITIVE_FIELD_NAMES = frozenset({
    k.lower() for k in {
        "password", "secret", "token", "api_key", "apikey", "api-key",
        "auth", "authorization", "bearer", "jwt", "passwd", "passphrase",
        "credential", "private_key", "private-key", "access_key",
        "access-key", "secret_key", "secret-key", "app_secret",
        "app-secret", "client_secret", "client-secret",
    }
})


def scrub_sensitive_headers(headers: dict[str, Any] | None) -> dict[str, Any] | None:
    """Redact sensitive header values for safe logging.

    Any header whose key (case-insensitive) matches known sensitive key
    names gets its value replaced with ``REDACTED_PLACEHOLDER``.
    """
    if headers is None:
        return None

    scrubbed: dict[str, Any] = {}
    for key, value in headers.items():
        if key.lower() in _SENSITIVE_HEADER_KEYS:
            scrubbed[key] = REDACTED_PLACEHOLDER
        elif isinstance(value, str) and any(
            sensitive in value.lower()
            for sensitive in ("bearer ", "token ", "secret ", "api_key=")
        ):
            scrubbed[key] = REDACTED_PLACEHOLDER
        else:
            scrubbed[key] = value
    return scrubbed


def scrub_sensitive_body_fields(body: dict[str, Any] | None) -> dict[str, Any] | None:
    """Redact sensitive field values in a response body for safe logging.

    Walks the dict recursively and replaces values of known sensitive keys.
    """
    if body is None:
        return None

    def _walk(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                k: (REDACTED_PLACEHOLDER if k.lower() in _SENSITIVE_FIELD_NAMES else _walk(v))
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [_walk(v) for v in value]
        return value

    return _walk(body)
