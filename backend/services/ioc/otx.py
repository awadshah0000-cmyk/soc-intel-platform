"""Async AlienVault OTX (Open Threat Exchange) API client.

Checks IPs, domains, and file hashes against OTX pulse information.

Endpoint:
  GET https://otx.alienvault.com/api/v1/indicators/{type}/{indicator}/general
"""

from __future__ import annotations

import logging

import httpx

from core.config import settings
from services.ioc.checker import IOCCheckResult, VERDICT_UNKNOWN

logger = logging.getLogger(__name__)

BASE_URL = "https://otx.alienvault.com/api/v1"

# Map IOC type to OTX path segment
_TYPE_MAP = {
    "ip": "IPv4",
    "domain": "domain",
    "hash": "file",
}


async def check_otx(
    ioc_value: str,
    ioc_type: str,
    api_key: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> IOCCheckResult:
    """Check an IOC value against AlienVault OTX.

    Args:
        ioc_value: The IP, domain, or hash to check.
        ioc_type: One of ``ip``, ``domain``, ``hash``.
        api_key: OTX API key (defaults to settings.otx_api_key).
        client: Optional shared httpx.AsyncClient.

    Returns:
        IOCCheckResult with the verdict.
    """
    key = api_key or settings.otx_api_key
    if not key:
        logger.debug("OTX API key not configured — skipping %s", ioc_value)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="otx",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            raw_data={"note": "OTX API key not configured"},
        )

    path_segment = _TYPE_MAP.get(ioc_type)
    if not path_segment:
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="otx",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            raw_data={"note": f"Unsupported IOC type '{ioc_type}' for OTX"},
        )

    url = f"{BASE_URL}/indicators/{path_segment}/{ioc_value}/general"
    headers = {"X-OTX-API-KEY": key}
    close_client = False
    if client is None:
        client = httpx.AsyncClient(timeout=15.0)
        close_client = True

    try:
        resp = await client.get(url, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        return _parse_otx_response(ioc_value, data)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            return IOCCheckResult(
                ioc_value=ioc_value,
                source="otx",
                verdict="clean",
                confidence=100.0,
                raw_data={"note": "IOC not found in OTX"},
            )
        logger.warning("OTX HTTP error for %s: %s", ioc_value, exc)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="otx",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            error=str(exc),
        )
    except (httpx.RequestError, ValueError) as exc:
        logger.warning("OTX request failed for %s: %s", ioc_value, exc)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="otx",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            error=str(exc),
        )
    finally:
        if close_client:
            await client.aclose()


def _parse_otx_response(ioc_value: str, data: dict) -> IOCCheckResult:
    """Parse OTX API response into an IOCCheckResult."""
    try:
        pulse_info = data.get("pulse_info", {})
        pulse_count = pulse_info.get("count", 0)
        pulses = pulse_info.get("pulses", [])

        # Collect threat labels from pulses
        threat_labels: set[str] = set()
        for pulse in pulses:
            for label in pulse.get("TLP", pulse.get("tags", [])):
                if isinstance(label, str):
                    threat_labels.add(label.lower())

        verdict = VERDICT_UNKNOWN
        confidence = None

        if pulse_count >= 5:
            verdict = "malicious"
            confidence = min(100.0, pulse_count * 10.0)
        elif pulse_count >= 1:
            verdict = "suspicious"
            confidence = min(100.0, pulse_count * 15.0)
        else:
            verdict = "clean"
            confidence = 100.0

        return IOCCheckResult(
            ioc_value=ioc_value,
            source="otx",
            verdict=verdict,
            confidence=confidence,
            raw_data={
                "pulse_count": pulse_count,
                "pulse_ids": [p.get("id") for p in pulses[:20]],
                "pulse_names": [p.get("name") for p in pulses[:20]],
                "threat_labels": list(threat_labels),
                "related_indicators": pulse_info.get("related_indicators", {}).get("indicators", [])[:20],
            },
        )
    except (KeyError, TypeError, AttributeError) as exc:
        logger.warning("Failed to parse OTX response for %s: %s", ioc_value, exc)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="otx",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            raw_data={"error": f"Failed to parse response: {exc}"},
        )
