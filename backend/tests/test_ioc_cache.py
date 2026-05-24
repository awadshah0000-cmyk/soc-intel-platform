"""Tests for the IOC result cache module."""

import time

from services.ioc.cache import (
    IOC_CACHE_TTL_SECONDS,
    clear_cache,
    get_cache_stats,
    get_cached_result,
    set_cached_result,
)


class TestIOCCache:
    """IOC cache tests — deterministic, no DB required."""

    def setup_method(self):
        clear_cache()

    def test_cache_miss_returns_none(self):
        assert get_cached_result("10.0.0.1", "virustotal") is None

    def test_cache_hit_returns_result(self):
        result = {"ioc_value": "10.0.0.1", "source": "virustotal", "verdict": "unknown"}
        set_cached_result("10.0.0.1", "virustotal", result)
        cached = get_cached_result("10.0.0.1", "virustotal")
        assert cached is not None
        assert cached["verdict"] == "unknown"
        assert cached["ioc_value"] == "10.0.0.1"

    def test_cache_returns_copy_not_mutable_reference(self):
        result = {"ioc_value": "10.0.0.1", "source": "virustotal", "verdict": "unknown"}
        set_cached_result("10.0.0.1", "virustotal", result)
        cached = get_cached_result("10.0.0.1", "virustotal")
        cached["verdict"] = "malicious"
        # Original should be unchanged
        cached2 = get_cached_result("10.0.0.1", "virustotal")
        assert cached2["verdict"] == "unknown"

    def test_cache_different_keys_independent(self):
        set_cached_result("10.0.0.1", "virustotal", {"verdict": "unknown"})
        set_cached_result("10.0.0.2", "abuseipdb", {"verdict": "malicious"})
        assert get_cached_result("10.0.0.1", "virustotal")["verdict"] == "unknown"
        assert get_cached_result("10.0.0.2", "abuseipdb")["verdict"] == "malicious"

    def test_cache_expires_after_ttl(self):
        original_ttl = IOC_CACHE_TTL_SECONDS
        try:
            # Temporarily change TTL for test
            from services.ioc import cache
            cache.IOC_CACHE_TTL_SECONDS = 0  # Immediate expiry
            set_cached_result("10.0.0.1", "virustotal", {"verdict": "malicious"})
            time.sleep(0.01)  # Tiny sleep to ensure expiry
            assert get_cached_result("10.0.0.1", "virustotal") is None
        finally:
            cache.IOC_CACHE_TTL_SECONDS = original_ttl

    def test_clear_cache_removes_all(self):
        set_cached_result("10.0.0.1", "virustotal", {"verdict": "unknown"})
        set_cached_result("10.0.0.2", "abuseipdb", {"verdict": "malicious"})
        clear_cache()
        assert get_cached_result("10.0.0.1", "virustotal") is None
        assert get_cached_result("10.0.0.2", "abuseipdb") is None

    def test_stats(self):
        clear_cache()
        stats = get_cache_stats()
        assert stats["hits"] == 0
        assert stats["misses"] == 0
        assert stats["size"] == 0

        get_cached_result("10.0.0.1", "vt")  # miss
        get_cached_result("10.0.0.2", "vt")  # miss
        set_cached_result("10.0.0.1", "vt", {"verdict": "unknown"})
        get_cached_result("10.0.0.1", "vt")  # hit

        stats = get_cache_stats()
        assert stats["hits"] == 1
        assert stats["misses"] == 2
        assert stats["size"] == 1
        assert stats["hit_rate_pct"] > 0
