"""IOC result cache — avoids duplicate lookups within a configurable TTL.

Design:
* Simple in-memory dict, keyed by (ioc_value, source).
* Configurable ``IOC_CACHE_TTL_SECONDS`` (default 300 / 5 min).
* Cache is checked BEFORE making a source lookup.
* Cache is written AFTER a source lookup completes.
* Deterministic — cached results are identical to fresh results.
* Thread-safe via a single lock (dict operations are atomic in CPython,
  but we use a lock for safety with async workers).
"""

from __future__ import annotations

import logging
import threading
import time

logger = logging.getLogger(__name__)

# ── Configuration ─────────────────────────────────────────────────────

IOC_CACHE_TTL_SECONDS: int = 300  # 5 minutes

# ── Cache storage ─────────────────────────────────────────────────────

_cache: dict[tuple[str, str], tuple[dict, float]] = {}
_lock = threading.Lock()

# Stats
_hits = 0
_misses = 0


# ── Public API ────────────────────────────────────────────────────────


def get_cached_result(ioc_value: str, source: str) -> dict | None:
    """Return cached result for (ioc_value, source) or None if stale/missing.

    The returned dict is a shallow copy so callers cannot mutate the cache.
    """
    global _hits, _misses
    key = (ioc_value, source)
    with _lock:
        entry = _cache.get(key)
        if entry is None:
            _misses += 1
            return None
        result, expiry = entry
        if time.monotonic() > expiry:
            del _cache[key]
            _misses += 1
            logger.debug("IOC cache expired: %s / %s", ioc_value, source)
            return None
        _hits += 1
        logger.debug("IOC cache hit: %s / %s", ioc_value, source)
        return dict(result)  # shallow copy


def set_cached_result(ioc_value: str, source: str, result: dict) -> None:
    """Store a result in the cache with the configured TTL."""
    key = (ioc_value, source)
    expiry = time.monotonic() + IOC_CACHE_TTL_SECONDS
    with _lock:
        _cache[key] = (dict(result), expiry)  # shallow copy for isolation


def clear_cache() -> None:
    """Clear all cached IOC results (useful for tests)."""
    global _hits, _misses
    with _lock:
        _cache.clear()
        _hits = 0
        _misses = 0


def get_cache_stats() -> dict:
    """Return cache hit/miss statistics."""
    with _lock:
        total = _hits + _misses
        hit_rate = round(_hits / total * 100, 1) if total > 0 else 0.0
        return {
            "hits": _hits,
            "misses": _misses,
            "size": len(_cache),
            "hit_rate_pct": hit_rate,
        }
