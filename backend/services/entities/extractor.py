"""Deterministic entity extraction from normalized events.

Extracts IPs, domains, usernames, hashes, hostnames from NormalizedEvent
payloads. Pure functions — no IO, no AI, no vectors.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone

from services.normalization import NormalizedEvent


@dataclass
class ExtractedEntity:
    """A single extracted entity ready for DB persistence."""

    value: str
    entity_type: str  # ip | domain | username | hash | hostname
    first_seen: datetime | None = None
    last_seen: datetime | None = None


_VALID_TYPES = frozenset({"ip", "domain", "username", "hash", "hostname"})


def extract_entities(event: NormalizedEvent) -> list[ExtractedEntity]:
    """Extract all entities from a normalized event.

    Returns a deduplicated list of entities sorted by type then value.
    """
    seen: set[tuple[str, str]] = set()
    entities: list[ExtractedEntity] = []
    now = event.timestamp or datetime.now(timezone.utc)

    def _add(value: str, etype: str) -> None:
        if not value or not value.strip():
            return
        key = (value.strip(), etype)
        if key not in seen:
            seen.add(key)
            entities.append(
                ExtractedEntity(
                    value=value.strip(),
                    entity_type=etype,
                    first_seen=now,
                    last_seen=now,
                )
            )

    # src_ip
    if event.src_ip:
        _add(event.src_ip, "ip")
    # dst_ip
    if event.dst_ip:
        _add(event.dst_ip, "ip")

    # hostname
    if event.hostname:
        _add(event.hostname, "hostname")

    # username
    if event.username:
        _add(event.username, "username")

    # hashes
    for h in event.hashes:
        if len(h) == 32:
            _add(h, "hash")
        elif len(h) == 40:
            _add(h, "hash")
        elif len(h) == 64:
            _add(h, "hash")

    # domains
    for d in event.domains:
        _add(d, "domain")

    # Also scan raw_event for any embedded IPs / hashes / domains we might
    # have missed, but only if the normalizer didn't already extract them.
    if event.raw_event:
        _extract_from_raw(event.raw_event, _add)

    entities.sort(key=lambda e: (e.entity_type, e.value))
    return entities


def _extract_from_raw(
    raw: dict | list | str | int | float | None,
    add: Callable[[str, str], None],
) -> None:
    """Recursively scan raw_event for IPs, hashes, domains."""
    import re

    _IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
    _SHA256_RE = re.compile(r"\b[a-fA-F0-9]{64}\b")
    _SHA1_RE = re.compile(r"\b[a-fA-F0-9]{40}\b")
    _MD5_RE = re.compile(r"\b[a-fA-F0-9]{32}\b")
    _DOMAIN_RE = re.compile(r"\b(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}\b")

    if raw is None:
        return
    if isinstance(raw, str):
        for ip in _IP_RE.findall(raw):
            add(ip, "ip")
        for h in _SHA256_RE.findall(raw):
            add(h, "hash")
        for h in _SHA1_RE.findall(raw):
            add(h, "hash")
        for h in _MD5_RE.findall(raw):
            add(h, "hash")
        for d in _DOMAIN_RE.findall(raw):
            add(d, "domain")
    elif isinstance(raw, dict):
        for val in raw.values():
            _extract_from_raw(val, add)
    elif isinstance(raw, list):
        for item in raw:
            _extract_from_raw(item, add)
