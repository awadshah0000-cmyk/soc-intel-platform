"""Async VirusTotal v3 API client.

Checks IPs, domains, and file hashes against VirusTotal's reputation
engine and returns a verdict with confidence score.

Endpoint mapping:
  IP:     GET https://www.virustotal.com/api/v3/ip_addresses/{ip}
  Domain: GET https://www.virustotal.com/api/v3/domains/{domain}
  Hash:   GET https://www.virustotal.com/api/v3/files/{hash}
"""

from __future__ import annotations

import logging

import httpx

from core.config import settings
from services.ioc.checker import IOCCheckResult, VERDICT_UNKNOWN

logger = logging.getLogger(__name__)

BASE_URL = "https://www.virustotal.com/api/v3"

# Map IOC type to VT endpoint path segment
_TYPE_MAP = {
    "ip": "ip_addresses",
    "domain": "domains",
    "hash": "files",
}


async def check_virustotal(
    ioc_value: str,
    ioc_type: str,
    api_key: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> IOCCheckResult:
    """Check an IOC value against VirusTotal v3.

    Args:
        ioc_value: The IP, domain, or hash to check.
        ioc_type: One of ``ip``, ``domain``, ``hash``.
        api_key: VT API key (defaults to settings.virustotal_api_key).
        client: Optional shared httpx.AsyncClient.

    Returns:
        IOCCheckResult with the verdict.
    """
    key = api_key or settings.virustotal_api_key
    if not key:
        logger.debug("VirusTotal API key not configured — skipping %s", ioc_value)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="virustotal",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            raw_data={"note": "VirusTotal API key not configured"},
        )

    path_segment = _TYPE_MAP.get(ioc_type)
    if not path_segment:
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="virustotal",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            raw_data={"note": f"Unsupported IOC type '{ioc_type}' for VirusTotal"},
        )

    url = f"{BASE_URL}/{path_segment}/{ioc_value}"
    headers = {"x-apikey": key}
    close_client = False
    if client is None:
        client = httpx.AsyncClient(timeout=15.0)
        close_client = True

    try:
        resp = await client.get(url, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        return _parse_vt_response(ioc_value, data)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            # IOC not found in VT — considered clean
            return IOCCheckResult(
                ioc_value=ioc_value,
                source="virustotal",
                verdict="clean",
                confidence=100.0,
                raw_data={"note": "IOC not found in VirusTotal"},
            )
        logger.warning("VirusTotal HTTP error for %s: %s", ioc_value, exc)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="virustotal",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            error=str(exc),
        )
    except (httpx.RequestError, ValueError) as exc:
        logger.warning("VirusTotal request failed for %s: %s", ioc_value, exc)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="virustotal",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            error=str(exc),
        )
    finally:
        if close_client:
            await client.aclose()


def _parse_vt_response(ioc_value: str, data: dict) -> IOCCheckResult:
    """Parse VirusTotal v3 API response into an IOCCheckResult."""
    try:
        attributes = data.get("data", {}).get("attributes", {})
        stats = attributes.get("last_analysis_stats", {})
        malicious = stats.get("malicious", 0)
        suspicious = stats.get("suspicious", 0)
        undetected = stats.get("undetected", 0)
        harmless = stats.get("harmless", 0)
        total_engines = malicious + suspicious + undetected + harmless

        verdict = VERDICT_UNKNOWN
        confidence = None
        if malicious > 0:
            verdict = "malicious"
            confidence = round(malicious / total_engines * 100, 1) if total_engines > 0 else 50.0
        elif suspicious > 0:
            verdict = "suspicious"
            confidence = round(suspicious / total_engines * 100, 1) if total_engines > 0 else 30.0
        else:
            verdict = "clean"
            confidence = 100.0

        return IOCCheckResult(
            ioc_value=ioc_value,
            source="virustotal",
            verdict=verdict,
            confidence=confidence,
            raw_data={
                "malicious": malicious,
                "suspicious": suspicious,
                "undetected": undetected,
                "harmless": harmless,
                "total_engines": total_engines,
            },
        )
    except (KeyError, TypeError, AttributeError) as exc:
        logger.warning("Failed to parse VirusTotal response for %s: %s", ioc_value, exc)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="virustotal",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            raw_data={"error": f"Failed to parse response: {exc}"},
        )
