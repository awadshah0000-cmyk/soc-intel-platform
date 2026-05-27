"""IOC result cache — Redis-backed with in-memory fallback.

Design:
* Primary storage: Redis (keyed by ``ioc:{ioc_value}:{source}``).
* Fallback: In-memory dict if Redis is unavailable.
* Configurable ``IOC_CACHE_TTL_SECONDS`` (default 300 / 5 min).
* Cache is checked BEFORE making a source lookup.
* Cache is written AFTER a source lookup completes.
* Deterministic — cached results are identical to fresh results.
* Graceful degradation — never crashes if Redis is unreachable.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

from core.config import settings
from services.observability import IOC_CACHE_OPERATIONS_TOTAL, IOC_CACHE_SIZE, IOC_CACHE_HIT_RATE

logger = logging.getLogger(__name__)

# ── Configuration ─────────────────────────────────────────────────────

IOC_CACHE_TTL_SECONDS: int = 300  # 5 minutes

# ── Redis connection (lazy) ───────────────────────────────────────────

_redis_client: Any = None
_redis_available: bool = False
_redis_checked: bool = False
_redis_lock = threading.Lock()


def _get_redis() -> Any | None:
    """Return Redis client if available, None otherwise.

    The connection check is performed once and cached.  If Redis
    is unreachable we fall back to the in-memory cache.
    """
    global _redis_client, _redis_available, _redis_checked
    if _redis_checked:
        return _redis_client if _redis_available else None

    with _redis_lock:
        if _redis_checked:
            return _redis_client if _redis_available else None
        _redis_checked = True

        try:
            import redis as redis_lib  # type: ignore[import-untyped]

            r = redis_lib.from_url(
                settings.redis_url,
                socket_connect_timeout=2,
                socket_timeout=2,
                decode_responses=True,
            )
            r.ping()
            _redis_client = r
            _redis_available = True
            logger.info("IOC cache: Redis connection established")
        except Exception:
            _redis_client = None
            _redis_available = False
            logger.warning(
                "IOC cache: Redis unavailable at %s — using in-memory fallback",
                settings.redis_url,
            )
        return _redis_client if _redis_available else None


# ── In-memory fallback storage ────────────────────────────────────────

_mem_cache: dict[tuple[str, str], tuple[dict, float]] = {}
_mem_lock = threading.Lock()
_hits = 0
_misses = 0


# ── Public API ────────────────────────────────────────────────────────


def get_cached_result(ioc_value: str, source: str) -> dict | None:
    """Return cached result for (ioc_value, source) or None if stale/missing.

    Tries Redis first; falls back to in-memory cache.
    """
    redis = _get_redis()
    key = _redis_key(ioc_value, source)

    if redis:
        try:
            raw = redis.get(key)
            if raw:
                redis.expire(key, IOC_CACHE_TTL_SECONDS)
                result: dict = json.loads(raw)
                logger.debug("IOC cache HIT (Redis): %s / %s", ioc_value, source)
                IOC_CACHE_OPERATIONS_TOTAL.labels(operation_type="hit").inc()
                _update_cache_gauges()
                return result
            logger.debug("IOC cache MISS (Redis): %s / %s", ioc_value, source)
        except Exception:
            logger.debug("IOC cache: Redis read failed, falling back to memory")
            redis = None  # fall through to in-memory

    # Fallback: in-memory cache
    global _hits, _misses
    key_mem = (ioc_value, source)
    with _mem_lock:
        entry = _mem_cache.get(key_mem)
        if entry is None:
            _misses += 1
            IOC_CACHE_OPERATIONS_TOTAL.labels(operation_type="miss").inc()
            _update_cache_gauges()
            return None
        result, expiry = entry
        if time.monotonic() > expiry:
            del _mem_cache[key_mem]
            _misses += 1
            IOC_CACHE_OPERATIONS_TOTAL.labels(operation_type="miss").inc()
            _update_cache_gauges()
            return None
        _hits += 1
        IOC_CACHE_OPERATIONS_TOTAL.labels(operation_type="hit").inc()
        _update_cache_gauges()
        return dict(result)


def set_cached_result(ioc_value: str, source: str, result: dict) -> None:
    """Store a result in the cache with the configured TTL.

    Writes to Redis if available; always writes to in-memory fallback.
    """
    # Always write to in-memory (fast path)
    global _hits, _misses
    key_mem = (ioc_value, source)
    expiry = time.monotonic() + IOC_CACHE_TTL_SECONDS
    with _mem_lock:
        _mem_cache[key_mem] = (dict(result), expiry)
    IOC_CACHE_OPERATIONS_TOTAL.labels(operation_type="set").inc()
    _update_cache_gauges()

    # Also write to Redis if available
    redis = _get_redis()
    if redis:
        key = _redis_key(ioc_value, source)
        try:
            redis.setex(key, IOC_CACHE_TTL_SECONDS, json.dumps(result, default=str))
        except Exception:
            logger.debug("IOC cache: Redis write failed — in-memory copy available")


def clear_cache() -> None:
    """Clear all cached IOC results (useful for tests)."""
    global _hits, _misses, _redis_client, _redis_available, _redis_checked
    with _mem_lock:
        _mem_cache.clear()
        _hits = 0
        _misses = 0

    redis = _get_redis()
    if redis:
        try:
            redis.flushdb()
        except Exception:
            pass

    # Reset Redis connection state so next call re-checks
    with _redis_lock:
        _redis_client = None
        _redis_available = False
        _redis_checked = False


def get_cache_stats() -> dict:
    """Return cache hit/miss statistics."""
    with _mem_lock:
        total = _hits + _misses
        hit_rate = round(_hits / total * 100, 1) if total > 0 else 0.0
        size = len(_mem_cache)
    redis_status = "connected" if _redis_available else "unavailable"
    return {
        "hits": _hits,
        "misses": _misses,
        "size": size,
        "hit_rate_pct": hit_rate,
        "redis": redis_status,
        "ttl_seconds": IOC_CACHE_TTL_SECONDS,
    }


def _update_cache_gauges() -> None:
    """Update Prometheus gauges for cache size and hit rate."""
    with _mem_lock:
        total = _hits + _misses
        hit_rate = round(_hits / max(total, 1) * 100, 1)
        size = len(_mem_cache)
    IOC_CACHE_SIZE.set(size)
    IOC_CACHE_HIT_RATE.set(hit_rate)


def _redis_key(ioc_value: str, source: str) -> str:
    """Build a Redis key for an IOC cache entry."""
    return f"ioc:{ioc_value}:{source}"
