"""Async URLScan.io API v1 client.

Searches for IOC values (IPs, domains, hashes) in URLScan.io's
scan database and returns a verdict based on scan results.

Endpoint:
  GET https://urlscan.io/api/v1/search/?q={query}
"""

from __future__ import annotations

import logging
from urllib.parse import quote

import httpx

from core.config import settings
from services.ioc.checker import IOCCheckResult, VERDICT_UNKNOWN

logger = logging.getLogger(__name__)

BASE_URL = "https://urlscan.io/api/v1"

# Map IOC type to URLScan query prefix
_QUERY_PREFIX = {
    "ip": "ip",
    "domain": "domain",
    "hash": "hash",
}


async def check_urlscan(
    ioc_value: str,
    ioc_type: str,
    api_key: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> IOCCheckResult:
    """Search for an IOC value in URLScan.io's database.

    Args:
        ioc_value: The IP, domain, or hash to search for.
        ioc_type: One of ``ip``, ``domain``, ``hash``.
        api_key: URLScan.io API key (defaults to settings.urlscan_api_key).
        client: Optional shared httpx.AsyncClient.

    Returns:
        IOCCheckResult with the verdict.
    """
    prefix = _QUERY_PREFIX.get(ioc_type)
    if not prefix:
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="urlscan",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            raw_data={"note": f"Unsupported IOC type '{ioc_type}' for URLScan"},
        )

    key = api_key or settings.urlscan_api_key
    if not key:
        logger.debug("URLScan API key not configured — skipping %s", ioc_value)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="urlscan",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            raw_data={"note": "URLScan API key not configured"},
        )

    query = f"{prefix}:{quote(ioc_value)}"
    url = f"{BASE_URL}/search/"
    params = {"q": query, "size": 10}
    headers = {"API-Key": key}
    close_client = False
    if client is None:
        client = httpx.AsyncClient(timeout=15.0)
        close_client = True

    try:
        resp = await client.get(url, params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        return _parse_urlscan_response(ioc_value, data)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            return IOCCheckResult(
                ioc_value=ioc_value,
                source="urlscan",
                verdict="clean",
                confidence=100.0,
                raw_data={"note": "No results found in URLScan.io"},
            )
        logger.warning("URLScan HTTP error for %s: %s", ioc_value, exc)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="urlscan",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            error=str(exc),
        )
    except (httpx.RequestError, ValueError) as exc:
        logger.warning("URLScan request failed for %s: %s", ioc_value, exc)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="urlscan",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            error=str(exc),
        )
    finally:
        if close_client:
            await client.aclose()


def _parse_urlscan_response(ioc_value: str, data: dict) -> IOCCheckResult:
    """Parse URLScan.io API response into an IOCCheckResult."""
    try:
        results = data.get("results", [])
        total = data.get("total", 0)

        if total == 0:
            return IOCCheckResult(
                ioc_value=ioc_value,
                source="urlscan",
                verdict="clean",
                confidence=100.0,
                raw_data={"note": "No results found in URLScan.io"},
            )

        # Analyze scan verdicts
        malicious_count = 0
        suspicious_count = 0
        clean_count = 0
        scan_details: list[dict] = []

        for result in results[:10]:
            page = result.get("page", {})
            scan_result = result.get("result", "")
            verdict_str = result.get("verdict", "").lower()

            scan_details.append({
                "url": page.get("url"),
                "domain": page.get("domain"),
                "ip": page.get("ip"),
                "verdict": verdict_str,
                "score": result.get("score"),
                "scan_url": scan_result,
            })

            if verdict_str == "malicious":
                malicious_count += 1
            elif verdict_str == "suspicious":
                suspicious_count += 1
            elif verdict_str == "clean":
                clean_count += 1

        verdict = VERDICT_UNKNOWN
        confidence = None
        total_scanned = malicious_count + suspicious_count + clean_count

        if malicious_count > 0:
            verdict = "malicious"
            confidence = round(malicious_count / total * 100, 1) if total > 0 else 50.0
        elif suspicious_count > 0:
            verdict = "suspicious"
            confidence = round(suspicious_count / total * 100, 1) if total > 0 else 30.0
        elif total_scanned > 0:
            verdict = "clean"
            confidence = 100.0

        return IOCCheckResult(
            ioc_value=ioc_value,
            source="urlscan",
            verdict=verdict,
            confidence=confidence,
            raw_data={
                "total_results": total,
                "malicious_scans": malicious_count,
                "suspicious_scans": suspicious_count,
                "clean_scans": clean_count,
                "recent_scans": scan_details,
            },
        )
    except (KeyError, TypeError, AttributeError) as exc:
        logger.warning("Failed to parse URLScan response for %s: %s", ioc_value, exc)
        return IOCCheckResult(
            ioc_value=ioc_value,
            source="urlscan",
            verdict=VERDICT_UNKNOWN,
            confidence=None,
            raw_data={"error": f"Failed to parse response: {exc}"},
        )
