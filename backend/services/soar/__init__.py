"""SOAR Webhook Action services — configurable outbound action framework.

The SOAR (Security Orchestration, Automation, and Response) connector
extends the platform with generic outbound webhook capabilities,
enabling automated actions in response to analyst decisions and
escalation events.

Package structure:
* ``template.py`` — variable substitution engine for payload templates
* ``dispatcher.py`` — trigger evaluation and webhook dispatch orchestrator
"""

from services.soar.dispatcher import SOARActionDispatcher
from services.soar.template import render_template, scrub_sensitive_headers, REDACTED_PLACEHOLDER

__all__ = [
    "SOARActionDispatcher",
    "render_template",
    "scrub_sensitive_headers",
    "REDACTED_PLACEHOLDER",
]
