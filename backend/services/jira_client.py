"""Simple HTTP client for Jira REST API v3.

Uses ``httpx`` for async HTTP (consistent with the rest of the codebase).
"""

from __future__ import annotations

import base64
import logging
from urllib.parse import urljoin

import httpx

logger = logging.getLogger(__name__)

_JIRA_API_BASE = "/rest/api/3"


async def create_issue(
    *,
    base_url: str,
    email: str,
    api_token: str,
    project_key: str,
    summary: str,
    description: str,
    issue_type: str = "task",
    priority_name: str = "Medium",
    labels: list[str] | None = None,
) -> dict:
    """Create a Jira issue and return ``{key, url}``.

    Raises ``httpx.HTTPError`` on failure.
    """
    url = urljoin(base_url.rstrip("/") + "/", f"{_JIRA_API_BASE.lstrip('/')}/issue")

    credentials = f"{email}:{api_token}"
    encoded = base64.b64encode(credentials.encode()).decode()

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Authorization": f"Basic {encoded}",
    }

    payload = {
        "fields": {
            "project": {"key": project_key},
            "summary": summary,
            "description": {
                "type": "doc",
                "version": 1,
                "content": [
                    {
                        "type": "paragraph",
                        "content": [
                            {"type": "text", "text": description}
                        ],
                    }
                ],
            },
            "issuetype": {"name": issue_type},
            "priority": {"name": priority_name},
        }
    }

    if labels:
        payload["fields"]["labels"] = labels

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        data = response.json()

    issue_key = data.get("key", "")
    issue_url = f"{base_url.rstrip('/')}/browse/{issue_key}"

    logger.info("Jira issue created: %s -> %s", issue_key, issue_url)
    return {"key": issue_key, "url": issue_url}
