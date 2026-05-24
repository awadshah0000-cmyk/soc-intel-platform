"""Deterministic IOC enrichment engine.

Checks extracted indicator values (IPs, hashes, domains) against configured
threat intel sources and produces a consensus verdict.

Design principles:
* All logic is deterministic — no AI, no randomness.
* Verdicts are traceable to individual source results.
* Consensus is computed by simple majority rule.
* Unknown/unreachable sources never override known-clean verdicts.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

from services.ioc.cache import get_cached_result, set_cached_result

logger = logging.getLogger(__name__)

# ── Supported threat intel sources ────────────────────────────────────

IOC_CHECK_SOURCES: list[str] = [
    "virustotal",
    "abuseipdb",
    "otx",
    "urlscan",
]

# ── Verdict constants ─────────────────────────────────────────────────

VERDICT_MALICIOUS = "malicious"
VERDICT_SUSPICIOUS = "suspicious"
VERDICT_CLEAN = "clean"
VERDICT_UNKNOWN = "unknown"

_ALL_VERDICTS = {VERDICT_MALICIOUS, VERDICT_SUSPICIOUS, VERDICT_CLEAN, VERDICT_UNKNOWN}

# ── Verdict weights for consensus scoring ─────────────────────────────
# Higher = more severe

_VERDICT_WEIGHT: dict[str, int] = {
    VERDICT_MALICIOUS: 4,
    VERDICT_SUSPICIOUS: 2,
    VERDICT_CLEAN: 0,
    VERDICT_UNKNOWN: 0,
}


@dataclass
class IOCCheckResult:
    """Result from checking a single IOC value against a single source."""

    ioc_value: str
    source: str
    verdict: str = VERDICT_UNKNOWN
    confidence: float | None = None
    raw_data: dict | None = None
    error: str | None = None


@dataclass
class IOCConsensusResult:
    """Aggregated result for a single IOC value across all sources."""

    ioc_value: str
    source_results: list[IOCCheckResult] = field(default_factory=list)
    consensus_verdict: str = VERDICT_UNKNOWN
    consensus_confidence: float = 0.0
    sources_checked: int = 0
    malicious_count: int = 0
    suspicious_count: int = 0
    clean_count: int = 0


# ── Source checkers (deterministic stubs for now) ─────────────────────
# These are pure functions. Real API integration happens via Celery tasks
# in workers/ioc_tasks.py. The stubs ensure the pipeline is testable and
# deterministic without external API calls.


def _check_virustotal(ioc_value: str, ioc_type: str) -> IOCCheckResult:
    """Stub: VirusTotal check — returns unknown until API is connected."""
    return IOCCheckResult(
        ioc_value=ioc_value,
        source="virustotal",
        verdict=VERDICT_UNKNOWN,
        confidence=None,
        raw_data={"note": "VirusTotal API not configured — stub response"},
    )


def _check_abuseipdb(ioc_value: str, ioc_type: str) -> IOCCheckResult:
    """Stub: AbuseIPDB check — returns unknown until API is connected."""
    return IOCCheckResult(
        ioc_value=ioc_value,
        source="abuseipdb",
        verdict=VERDICT_UNKNOWN,
        confidence=None,
        raw_data={"note": "AbuseIPDB API not configured — stub response"},
    )


def _check_otx(ioc_value: str, ioc_type: str) -> IOCCheckResult:
    """Stub: OTX check — returns unknown until API is connected."""
    return IOCCheckResult(
        ioc_value=ioc_value,
        source="otx",
        verdict=VERDICT_UNKNOWN,
        confidence=None,
        raw_data={"note": "OTX API not configured — stub response"},
    )


def _check_urlscan(ioc_value: str, ioc_type: str) -> IOCCheckResult:
    """Stub: URLScan check — returns unknown until API is connected."""
    return IOCCheckResult(
        ioc_value=ioc_value,
        source="urlscan",
        verdict=VERDICT_UNKNOWN,
        confidence=None,
        raw_data={"note": "URLScan API not configured — stub response"},
    )


_SOURCE_CHECKERS: dict[str, callable] = {
    "virustotal": _check_virustotal,
    "abuseipdb": _check_abuseipdb,
    "otx": _check_otx,
    "urlscan": _check_urlscan,
}


# ── IOC type inference ────────────────────────────────────────────────


def _infer_ioc_type(value: str) -> str:
    """Determine the IOC type from the value's format.

    Returns one of: ip | hash | domain | unknown
    """
    import re

    # IPv4
    if re.match(r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$", value):
        return "ip"
    # SHA-256
    if re.match(r"^[a-fA-F0-9]{64}$", value):
        return "hash"
    # SHA-1
    if re.match(r"^[a-fA-F0-9]{40}$", value):
        return "hash"
    # MD5
    if re.match(r"^[a-fA-F0-9]{32}$", value):
        return "hash"
    # Domain (simple check)
    if re.match(r"^(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}$", value):
        return "domain"
    return "unknown"


# ── Core enrichment pipeline ──────────────────────────────────────────


def check_single_ioc(
    ioc_value: str,
    sources: list[str] | None = None,
) -> IOCConsensusResult:
    """Check a single IOC value against all (or specified) sources.

    Uses cached results when available to avoid redundant lookups.
    Returns a consensus result with per-source breakdown.
    """
    ioc_type = _infer_ioc_type(ioc_value)
    sources_to_check = sources or IOC_CHECK_SOURCES

    results: list[IOCCheckResult] = []
    for source_name in sources_to_check:
        # Check cache first
        cached = get_cached_result(ioc_value, source_name)
        if cached is not None:
            results.append(IOCCheckResult(**cached))
            continue

        checker = _SOURCE_CHECKERS.get(source_name)
        if checker:
            result = checker(ioc_value, ioc_type)
            # Cache for future lookups
            set_cached_result(ioc_value, source_name, {
                "ioc_value": result.ioc_value,
                "source": result.source,
                "verdict": result.verdict,
                "confidence": result.confidence,
                "raw_data": result.raw_data,
                "error": result.error,
            })
            results.append(result)

    return _aggregate_results(ioc_value, results)


def check_iocs_for_alert(
    ioc_values: list[str],
    sources: list[str] | None = None,
) -> list[IOCConsensusResult]:
    """Check a list of IOC values against threat intel sources.

    Returns one consensus result per IOC value.
    """
    return [check_single_ioc(value, sources) for value in ioc_values]


def extract_ioc_values_from_entities(
    ip_addresses: list[str] | None = None,
    hashes: list[str] | None = None,
    domains: list[str] | None = None,
    hostnames: list[str] | None = None,
) -> list[str]:
    """Extract checkable IOC values from entity lists.

    Filters out non-IOC values (e.g., usernames are not checked
    against threat intel sources).
    """
    iocs: list[str] = []
    if ip_addresses:
        iocs.extend(ip_addresses)
    if hashes:
        iocs.extend(hashes)
    if domains:
        iocs.extend(domains)
    # Hostnames are typically not IOC-checkable; skip
    return iocs


def determine_consensus_verdict(
    results: list[IOCConsensusResult],
) -> tuple[str, float]:
    """Determine overall IOC verdict across all checked values.

    Strategy:
    * If ANY value has a malicious consensus → overall is malicious
    * If ANY value has a suspicious consensus → overall is suspicious
    * If ALL values are clean/unknown → overall is clean

    Returns (verdict, max_confidence).
    """
    overall = VERDICT_CLEAN
    max_conf = 0.0

    for r in results:
        if r.consensus_verdict == VERDICT_MALICIOUS:
            overall = VERDICT_MALICIOUS
            max_conf = max(max_conf, r.consensus_confidence)
        elif r.consensus_verdict == VERDICT_SUSPICIOUS and overall != VERDICT_MALICIOUS:
            overall = VERDICT_SUSPICIOUS
            max_conf = max(max_conf, r.consensus_confidence)
        elif r.consensus_verdict == VERDICT_UNKNOWN and overall == VERDICT_CLEAN:
            # Don't downgrade clean to unknown
            pass

    return overall, max_conf


def ioc_checker_pipeline(
    ip_addresses: list[str] | None = None,
    hashes: list[str] | None = None,
    domains: list[str] | None = None,
    hostnames: list[str] | None = None,
) -> tuple[list[IOCConsensusResult], str, float]:
    """Full IOC enrichment pipeline: extract → check → consensus.

    Returns (per_value_results, overall_verdict, overall_confidence).
    """
    ioc_values = extract_ioc_values_from_entities(
        ip_addresses=ip_addresses,
        hashes=hashes,
        domains=domains,
        hostnames=hostnames,
    )

    if not ioc_values:
        return [], VERDICT_CLEAN, 0.0

    results = check_iocs_for_alert(ioc_values)
    verdict, confidence = determine_consensus_verdict(results)

    return results, verdict, confidence


# ── Internal helpers ──────────────────────────────────────────────────


def _aggregate_results(
    ioc_value: str,
    results: list[IOCCheckResult],
) -> IOCConsensusResult:
    """Aggregate multiple source checks into a single consensus result."""
    malicious = sum(1 for r in results if r.verdict == VERDICT_MALICIOUS)
    suspicious = sum(1 for r in results if r.verdict == VERDICT_SUSPICIOUS)
    clean = sum(1 for r in results if r.verdict == VERDICT_CLEAN)
    total_checked = len(results)

    # Consensus: simple majority of non-unknown verdicts
    non_unknown = total_checked - sum(1 for r in results if r.verdict == VERDICT_UNKNOWN)

    if non_unknown == 0:
        consensus = VERDICT_UNKNOWN
        confidence = 0.0
    elif malicious > 0 and malicious >= suspicious:
        # Malicious beats suspicious when equal or greater
        consensus = VERDICT_MALICIOUS
        confidence = round(malicious / non_unknown * 100, 1)
    elif suspicious >= clean and suspicious > 0:
        consensus = VERDICT_SUSPICIOUS
        confidence = round(suspicious / non_unknown * 100, 1)
    elif clean == non_unknown:
        consensus = VERDICT_CLEAN
        confidence = 100.0
    else:
        consensus = VERDICT_UNKNOWN
        confidence = 0.0

    return IOCConsensusResult(
        ioc_value=ioc_value,
        source_results=results,
        consensus_verdict=consensus,
        consensus_confidence=confidence,
        sources_checked=total_checked,
        malicious_count=malicious,
        suspicious_count=suspicious,
        clean_count=clean,
    )
