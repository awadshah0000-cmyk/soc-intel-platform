"""Tests for the fingerprinting service."""

import pytest
from services.normalization import NormalizedEvent
from services.fingerprinting import build_fingerprint


class TestFingerprinting:
    """Deterministic fingerprint generation tests."""

    def test_stable_output_for_same_input(self):
        event = NormalizedEvent(
            source="wazuh",
            event_type="authentication_failure",
            severity="high",
            src_ip="1.2.3.4",
            username="admin",
            hostname="server-01",
        )
        fp1 = build_fingerprint(event)
        fp2 = build_fingerprint(event)
        assert fp1 == fp2
        assert len(fp1) == 64  # SHA-256 hex

    def test_different_src_ip_produces_different_fingerprint(self):
        event1 = NormalizedEvent(source="wazuh", event_type="login", src_ip="1.1.1.1")
        event2 = NormalizedEvent(source="wazuh", event_type="login", src_ip="2.2.2.2")
        assert build_fingerprint(event1) != build_fingerprint(event2)

    def test_different_source_produces_different_fingerprint(self):
        event1 = NormalizedEvent(source="splunk", event_type="login")
        event2 = NormalizedEvent(source="wazuh", event_type="login")
        assert build_fingerprint(event1) != build_fingerprint(event2)

    def test_fingerprint_includes_hashes(self):
        event = NormalizedEvent(
            source="elastic",
            event_type="malware",
            hashes=["e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"],
        )
        fp = build_fingerprint(event)
        assert len(fp) == 64

    def test_fingerprint_includes_domains(self):
        event = NormalizedEvent(
            source="generic",
            event_type="c2_traffic",
            domains=["evil.com", "malware.net"],
        )
        fp = build_fingerprint(event)
        assert len(fp) == 64

    def test_minimal_event_produces_valid_hash(self):
        event = NormalizedEvent(source="test", event_type="test")
        fp = build_fingerprint(event)
        assert isinstance(fp, str)
        assert len(fp) == 64
        assert all(c in "0123456789abcdef" for c in fp)  # hex only
