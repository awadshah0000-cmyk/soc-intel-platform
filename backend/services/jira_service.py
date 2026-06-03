"""JiraService — link SOC incidents to Jira issues.

Minimal MVP: create a Jira issue from an incident, store the key/URL.
"""

from __future__ import annotations

import logging

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from models.incident import Incident
from services import jira_client

logger = logging.getLogger(__name__)

_SEVERITY_PRIORITY_MAP = {
    "critical": "Highest",
    "high": "High",
    "medium": "Medium",
    "low": "Low",
}


def _check_jira_configured() -> None:
    """Raise ``ValueError`` if Jira integration settings are incomplete."""
    if not settings.jira_url:
        raise ValueError("Jira is not configured: JIRA_URL is empty")
    if not settings.jira_email:
        raise ValueError("Jira is not configured: JIRA_EMAIL is empty")
    if not settings.jira_api_token:
        raise ValueError("Jira is not configured: JIRA_API_TOKEN is empty")


async def create_jira_issue(
    db: AsyncSession,
    incident_id: str,
    project_key: str | None = None,
    issue_type: str | None = None,
) -> dict:
    """Create a Jira issue from an incident and store the link on the Incident row.

    Returns ``{jira_issue_key, jira_issue_url}``.

    Raises ``ValueError`` if the incident is not found, already linked,
    or Jira integration is not configured.
    """
    # ── Validate Jira config upfront ──────────────────────────────────
    _check_jira_configured()

    # ── Resolve incident with row lock to prevent race conditions ─────
    stmt = select(Incident).where(Incident.id == incident_id).with_for_update()
    result = await db.execute(stmt)
    incident = result.scalar_one_or_none()

    if not incident:
        raise ValueError(f"Incident {incident_id} not found")

    if incident.jira_issue_key:
        raise ValueError(
            f"Incident {incident_id} is already linked to {incident.jira_issue_key}"
        )

    # ── Build Jira fields ────────────────────────────────────────────
    priority = _SEVERITY_PRIORITY_MAP.get(incident.severity, "Medium")
    description = (
        f"SOC Incident: {incident.title}\n"
        f"Severity: {incident.severity}\n"
        f"Status: {incident.status}\n"
        f"ID: {incident.id}\n\n"
        f"{incident.description or ''}"
    )

    labels = []
    if incident.tags and isinstance(incident.tags, dict):
        labels = [v for v in incident.tags.values() if isinstance(v, str)][:5]

    # ── Call Jira API ────────────────────────────────────────────────
    try:
        jira_result = await jira_client.create_issue(
            base_url=settings.jira_url,
            email=settings.jira_email,
            api_token=settings.jira_api_token,
            project_key=project_key or settings.jira_default_project_key,
            summary=f"[SOC] {incident.title[:200]}",
            description=description,
            issue_type=issue_type or settings.jira_default_issue_type,
            priority_name=priority,
            labels=labels,
        )
    except httpx.HTTPError as exc:
        raise ValueError(f"Jira API request failed: {exc}") from exc

    # ── Store on incident ────────────────────────────────────────────
    incident.jira_issue_key = jira_result["key"]
    incident.jira_issue_url = jira_result["url"]
    await db.flush()

    logger.info(
        "Incident %s linked to Jira issue %s",
        incident_id, jira_result["key"],
    )

    return {
        "jira_issue_key": jira_result["key"],
        "jira_issue_url": jira_result["url"],
    }


async def link_issue_to_incident(
    db: AsyncSession,
    incident_id: str,
    jira_key: str,
    jira_url: str,
) -> dict:
    """Store a Jira issue link on an incident (no API call — for linking existing issues).

    Returns ``{jira_issue_key, jira_issue_url}``.

    Raises ``ValueError`` if the incident is not found, already linked,
    or ``jira_url`` is not a valid HTTP(S) URL.
    """
    # ── Validate the URL is safe (avoid javascript: etc.) ─────────────
    if not jira_url.startswith(("http://", "https://")):
        raise ValueError("jira_issue_url must be an HTTP or HTTPS URL")

    # ── Resolve incident with row lock to prevent race conditions ─────
    stmt = select(Incident).where(Incident.id == incident_id).with_for_update()
    result = await db.execute(stmt)
    incident = result.scalar_one_or_none()

    if not incident:
        raise ValueError(f"Incident {incident_id} not found")

    if incident.jira_issue_key:
        raise ValueError(
            f"Incident {incident_id} is already linked to {incident.jira_issue_key}"
        )

    incident.jira_issue_key = jira_key
    incident.jira_issue_url = jira_url
    await db.flush()

    logger.info(
        "Incident %s linked to existing Jira issue %s",
        incident_id, jira_key,
    )

    return {
        "jira_issue_key": jira_key,
        "jira_issue_url": jira_url,
    }
