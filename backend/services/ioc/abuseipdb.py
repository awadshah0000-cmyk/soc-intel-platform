"""Async AbuseIPDB API v2 client.

Checks IP addresses against AbuseIPDB's abuse confidence database.

Endpoint:
  GET https://api.abuseipdb.com/api/v2/check?ipAddress={ip}&maxAgeInDays=90
"""

from __future__ import annotations

import logging

import httpx

from core.config import settings
from services.ioc.checker import IOCCheckResult, VERDICT_UNKNOWN

logger = logging.getLogger(__name__)

BASE_URL = "https://api.abuseipdb.com/api/v2"


async def check_abuseipdb(
    ioc_value: str,
    ioc_type: str,
    api_key: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> IOCCheckResult:
    """Check an IP address against AbuseIPDB.

    Args:
        ioc_value: The IP address to check.
        ioc_type: Must be ``ip``; other types are skipped.
        api_key: AbuseIPDB API key (defaults to settings.abuseipdb_api_key).
        client: Optional shared httpx.AsyncClient.

    Returns:
        IOCCheckResult with the verdict.
    """
    if ioc_type != "ip":
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="abuseipdb",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            raw_data={"note": "AbuseIPDB only supports IP lookups"},
        )

    key = api_key or settings.abuseipdb_api_key
    if not key:
        logger.debug("AbuseIPDB API key not configured — skipping %s", ioc_value)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="abuseipdb",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            raw_data={"note": "AbuseIPDB API key not configured"},
        )

    url = f"{BASE_URL}/check"
    params = {"ipAddress": ioc_value, "maxAgeInDays": 90, "verbose": ""}
    headers = {"Key": key, "Accept": "application/json"}
    close_client = False
    if client is None:
        client = httpx.AsyncClient(timeout=15.0)
        close_client = True

    try:
        resp = await client.get(url, params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        return _parse_abuseipdb_response(ioc_value, data)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            return IOCCheckResult(
                ioc_value=ioc_value,
                source="abuseipdb",
                verdict="clean",
                confidence=100.0,
                raw_data={"note": "IP not found in AbuseIPDB"},
            )
        logger.warning("AbuseIPDB HTTP error for %s: %s", ioc_value, exc)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="abuseipdb",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            error=str(exc),
        )
    except (httpx.RequestError, ValueError) as exc:
        logger.warning("AbuseIPDB request failed for %s: %s", ioc_value, exc)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="abuseipdb",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            error=str(exc),
        )
    finally:
        if close_client:
            await client.aclose()


def _parse_abuseipdb_response(ioc_value: str, data: dict) -> IOCCheckResult:
    """Parse AbuseIPDB API response into an IOCCheckResult."""
    try:
        record = data.get("data", {})
        score = record.get("abuseConfidenceScore", 0)
        total_reports = record.get("totalReports", 0)
        is_public = record.get("isPublic", False)

        verdict = VERDICT_UNKNOWN
        confidence = None
        if score >= 50:
            verdict = "malicious"
            confidence = float(score)
        elif score > 0:
            verdict = "suspicious"
            confidence = float(score)
        else:
            verdict = "clean"
            confidence = 100.0

        return IOCCheckResult(
            ioc_value=ioc_value,
            source="abuseipdb",
            verdict=verdict,
            confidence=confidence,
            raw_data={
                "abuse_confidence_score": score,
                "total_reports": total_reports,
                "is_public": is_public,
                "country_code": record.get("countryCode"),
                "domain": record.get("domain"),
                "hostnames": record.get("hostnames", []),
                "isp": record.get("isp"),
                "usage_type": record.get("usageType"),
            },
        )
    except (KeyError, TypeError, AttributeError) as exc:
        logger.warning("Failed to parse AbuseIPDB response for %s: %s", ioc_value, exc)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="abuseipdb",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            raw_data={"error": f"Failed to parse response: {exc}"},
        )
