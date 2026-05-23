"""Deterministic fingerprint generation for alert deduplication.

Produces stable SHA-256 hashes based on canonical event attributes so that
identical (or near-identical) alerts produce the same fingerprint regardless
of arrival time, UUID, or raw payload encoding.
"""

from __future__ import annotations

import hashlib
import json

from services.normalization import NormalizedEvent


def build_fingerprint(event: NormalizedEvent) -> str:
    """Generate a stable SHA-256 fingerprint for a normalized event.

    The fingerprint is derived from:
    * ``event_type``
    * ``source``
    * ``src_ip`` (if present)
    * ``dst_ip`` (if present)
    * ``username`` (if present)
    * ``hostname`` (if present)
    * ``hashes`` (sorted)
    * ``domains`` (sorted)

    Returns a 64-character hex string.
    """
    parts: list[str] = [
        event.event_type or "",
        event.source or "",
    ]

    if event.src_ip:
        parts.append(f"src={event.src_ip}")
    if event.dst_ip:
        parts.append(f"dst={event.dst_ip}")
    if event.username:
        parts.append(f"user={event.username}")
    if event.hostname:
        parts.append(f"host={event.hostname}")
    if event.hashes:
        parts.append("hash=" + ",".join(sorted(event.hashes)))
    if event.domains:
        parts.append("domain=" + ",".join(sorted(event.domains)))

    canonical = json.dumps(parts, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
