"""Deterministic SIEM payload normalization — no AI, no magic.

Maps incoming payloads from various SIEM sources (Wazuh, Splunk, Elastic,
QRadar, generic) into a unified NormalizedEvent structure.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class NormalizedEvent:
    """Unified, deterministic representation of any SIEM event.

    All fields are optional except `source` and `event_type`; downstream
    consumers decide how to handle missing values.
    """

    source: str
    event_type: str
    severity: str = "medium"
    title: str | None = None
    timestamp: datetime | None = None
    src_ip: str | None = None
    dst_ip: str | None = None
    hostname: str | None = None
    username: str | None = None
    hashes: list[str] = field(default_factory=list)
    domains: list[str] = field(default_factory=list)
    raw_event: dict[str, Any] | None = None


# ── IP / hash / domain extraction helpers ─────────────────────────────

_IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_SHA256_RE = re.compile(r"\b[a-fA-F0-9]{64}\b")
_SHA1_RE = re.compile(r"\b[a-fA-F0-9]{40}\b")
_MD5_RE = re.compile(r"\b[a-fA-F0-9]{32}\b")
_DOMAIN_RE = re.compile(
    r"\b(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}\b"
)


def _collect_ips(data: dict[str, Any]) -> list[str]:
    """Collect all IP-like strings from a flat dict."""
    found: list[str] = []
    for value in data.values():
        if isinstance(value, str):
            found.extend(_IP_RE.findall(value))
    return found


def _collect_hashes(data: dict[str, Any]) -> list[str]:
    """Collect all hex hash strings (MD5 / SHA1 / SHA256)."""
    found: list[str] = []
    for value in data.values():
        if isinstance(value, str):
            found.extend(_SHA256_RE.findall(value))
            found.extend(_SHA1_RE.findall(value))
            found.extend(_MD5_RE.findall(value))
    return found


def _collect_domains(data: dict[str, Any]) -> list[str]:
    """Collect all domain-like strings from a flat dict."""
    found: list[str] = []
    for value in data.values():
        if isinstance(value, str):
            found.extend(_DOMAIN_RE.findall(value))
    return found


# ── SIEM-specific normalizers ─────────────────────────────────────────


def _normalize_wazuh(payload: dict[str, Any]) -> NormalizedEvent:
    """Normalize a Wazuh alert payload."""
    data = payload.get("raw_event") or payload
    rule = data.get("rule", {}) if isinstance(data, dict) else {}
    agent = data.get("agent", {}) if isinstance(data, dict) else {}

    return NormalizedEvent(
        source="wazuh",
        event_type=rule.get("groups", ["unknown"])[0] if isinstance(rule.get("groups"), list) else "unknown",
        severity=_map_wazuh_level(rule.get("level", 0)),
        title=data.get("rule", {}).get("description") if isinstance(data, dict) else None,
        timestamp=_try_parse_timestamp(data.get("timestamp")),
        src_ip=data.get("src_ip") if isinstance(data, dict) else None,
        dst_ip=data.get("dst_ip") if isinstance(data, dict) else None,
        hostname=agent.get("name") if isinstance(agent, dict) else None,
        username=data.get("user") if isinstance(data, dict) else None,
        raw_event=data if isinstance(data, dict) else {},
    )


def _map_wazuh_level(level: int) -> str:
    if level >= 12:
        return "critical"
    if level >= 7:
        return "high"
    if level >= 4:
        return "medium"
    return "low"


def _normalize_splunk(payload: dict[str, Any]) -> NormalizedEvent:
    """Normalize a Splunk / HTTP Event Collector payload."""
    result = payload.get("result") or payload.get("raw_event") or payload
    if not isinstance(result, dict):
        result = {}
    source_type = result.get("sourcetype", "unknown")

    return NormalizedEvent(
        source="splunk",
        event_type=source_type,
        severity=result.get("severity", "medium"),
        title=result.get("title") or result.get("name"),
        timestamp=_try_parse_timestamp(result.get("_time") or result.get("timestamp")),
        src_ip=result.get("src_ip") or result.get("source_ip"),
        dst_ip=result.get("dest_ip") or result.get("destination_ip"),
        hostname=result.get("host") or result.get("hostname"),
        username=result.get("user") or result.get("username"),
        raw_event=result,
    )


def _normalize_elastic(payload: dict[str, Any]) -> NormalizedEvent:
    """Normalize an Elastic Security alert payload."""
    data = payload.get("raw_event") or payload
    if not isinstance(data, dict):
        data = {}

    return NormalizedEvent(
        source="elastic",
        event_type=data.get("event", {}).get("kind", "alert") if isinstance(data.get("event"), dict) else "alert",
        severity=data.get("event", {}).get("severity", "medium") if isinstance(data.get("event"), dict) else "medium",
        title=data.get("message") or data.get("event", {}).get("action") if isinstance(data.get("event"), dict) else None,
        timestamp=_try_parse_timestamp(data.get("@timestamp")),
        src_ip=data.get("source", {}).get("ip") if isinstance(data.get("source"), dict) else None,
        dst_ip=data.get("destination", {}).get("ip") if isinstance(data.get("destination"), dict) else None,
        hostname=data.get("host", {}).get("hostname") if isinstance(data.get("host"), dict) else None,
        username=data.get("user", {}).get("name") if isinstance(data.get("user"), dict) else None,
        hashes=_collect_hashes(data.get("file", {})) if isinstance(data.get("file"), dict) else [],
        raw_event=data,
    )


def _normalize_qradar(payload: dict[str, Any]) -> NormalizedEvent:
    """Normalize a QRadar offense / event payload."""
    data = payload.get("raw_event") or payload
    if not isinstance(data, dict):
        data = {}

    return NormalizedEvent(
        source="qradar",
        event_type=str(data.get("category_name", "unknown")),
        severity=_map_qradar_severity(data.get("severity", 3)),
        title=data.get("name") or data.get("description"),
        timestamp=_try_parse_timestamp(data.get("start_time") or data.get("timestamp")),
        src_ip=data.get("source_ip"),
        dst_ip=data.get("destination_ip"),
        hostname=data.get("hostname"),
        username=data.get("user_name") or data.get("username"),
        raw_event=data,
    )


def _map_qradar_severity(sev: int) -> str:
    if sev >= 8:
        return "critical"
    if sev >= 5:
        return "high"
    if sev >= 3:
        return "medium"
    return "low"


def _normalize_generic(payload: dict[str, Any]) -> NormalizedEvent:
    """Best-effort normalizer for SIEM sources without a dedicated mapper."""
    data = payload.get("raw_event") or payload
    if not isinstance(data, dict):
        data = {}

    # Discover fields by common naming conventions
    src_ip = (
        data.get("src_ip")
        or data.get("source_ip")
        or data.get("srcip")
        or data.get("source.address")
    )
    dst_ip = (
        data.get("dst_ip")
        or data.get("dest_ip")
        or data.get("dstip")
        or data.get("destination.address")
    )

    return NormalizedEvent(
        source=payload.get("source", "generic"),
        event_type=payload.get("event_type", "unknown"),
        severity=payload.get("severity", "medium"),
        title=payload.get("title") or data.get("title") or data.get("name"),
        timestamp=_try_parse_timestamp(
            payload.get("timestamp") or data.get("timestamp") or data.get("@timestamp")
        ),
        src_ip=src_ip,
        dst_ip=dst_ip,
        hostname=data.get("hostname") or data.get("host") or data.get("host.name"),
        username=data.get("username") or data.get("user") or data.get("user.name"),
        hashes=_collect_hashes(data),
        domains=_collect_domains(data),
        raw_event=data,
    )


# ── Public API ─────────────────────────────────────────────────────────


def normalize_event(payload: dict[str, Any]) -> NormalizedEvent:
    """Normalize an incoming SIEM payload into a unified NormalizedEvent.

    Dispatches to a SIEM-specific normalizer based on ``payload["source"]``.
    Falls back to the generic normalizer for unknown sources.
    """
    source = (payload.get("source") or "generic").lower().strip()

    normalizers: dict[str, Any] = {
        "wazuh": _normalize_wazuh,
        "splunk": _normalize_splunk,
        "elastic": _normalize_elastic,
        "qradar": _normalize_qradar,
    }

    normalizer = normalizers.get(source, _normalize_generic)
    return normalizer(payload)


def _try_parse_timestamp(value: Any) -> datetime | None:
    """Try to parse a timestamp from common string formats."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, tz=timezone.utc)
        except (OSError, OverflowError):
            return None
    if isinstance(value, str):
        for fmt in (
            "%Y-%m-%dT%H:%M:%S.%fZ",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%dT%H:%M:%S.%f%z",
            "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d",
        ):
            try:
                return datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
    return None
