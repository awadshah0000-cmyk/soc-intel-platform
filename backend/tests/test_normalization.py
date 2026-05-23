"""Tests for the normalization service."""

import pytest
from services.normalization import normalize_event, NormalizedEvent


class TestNormalizeGeneric:
    """Generic SIEM normalizer tests."""

    def test_minimal_payload(self):
        event = normalize_event({"source": "generic", "event_type": "login"})
        assert event.source == "generic"
        assert event.event_type == "login"
        assert event.severity == "medium"

    def test_with_ips(self):
        event = normalize_event({
            "source": "generic",
            "event_type": "scan",
            "raw_event": {"src_ip": "10.0.0.1", "dst_ip": "10.0.0.2"},
        })
        assert event.src_ip == "10.0.0.1"
        assert event.dst_ip == "10.0.0.2"

    def test_with_username_hostname(self):
        event = normalize_event({
            "source": "generic",
            "event_type": "auth_failure",
            "raw_event": {"username": "admin", "hostname": "server-01"},
        })
        assert event.username == "admin"
        assert event.hostname == "server-01"

    def test_hash_extraction(self):
        event = normalize_event({
            "source": "generic",
            "event_type": "malware",
            "raw_event": {
                "md5": "d41d8cd98f00b204e9800998ecf8427e",
                "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
            },
        })
        assert len(event.hashes) >= 2

    def test_unknown_source_falls_back_to_generic(self):
        event = normalize_event({"source": "unknown_tool", "event_type": "alert"})
        assert event.source == "unknown_tool"

    def test_missing_source_defaults_to_generic(self):
        event = normalize_event({"event_type": "test"})
        assert event.source == "generic"


class TestNormalizeWazuh:
    """Wazuh-specific normalizer tests."""

    def test_wazuh_authentication_failure(self):
        payload = {
            "source": "wazuh",
            "raw_event": {
                "rule": {"level": 10, "groups": ["authentication_failure"], "description": "Multiple failed login attempts"},
                "agent": {"name": "client-01"},
                "src_ip": "1.2.3.4",
                "user": "root",
                "timestamp": "2026-05-21T10:30:00Z",
            },
        }
        event = normalize_event(payload)
        assert event.source == "wazuh"
        assert event.event_type == "authentication_failure"
        assert event.severity == "high"
        assert event.title == "Multiple failed login attempts"
        assert event.src_ip == "1.2.3.4"
        assert event.hostname == "client-01"
        assert event.username == "root"

    def test_wazuh_critical_level(self):
        event = normalize_event({
            "source": "wazuh",
            "raw_event": {"rule": {"level": 15, "groups": ["rootkit"]}},
        })
        assert event.severity == "critical"

    def test_wazuh_low_level(self):
        event = normalize_event({
            "source": "wazuh",
            "raw_event": {"rule": {"level": 2, "groups": ["syslog"]}},
        })
        assert event.severity == "low"


class TestNormalizeSplunk:
    """Splunk-specific normalizer tests."""

    def test_splunk_minimal(self):
        event = normalize_event({"source": "splunk", "raw_event": {"sourcetype": "access_combined"}})
        assert event.source == "splunk"
        assert event.event_type == "access_combined"

    def test_splunk_with_fields(self):
        event = normalize_event({
            "source": "splunk",
            "raw_event": {
                "sourcetype": "windows_security",
                "severity": "high",
                "title": "Failed logon",
                "src_ip": "5.6.7.8",
                "user": "administrator",
                "host": "dc-01",
            },
        })
        assert event.severity == "high"
        assert event.title == "Failed logon"
        assert event.src_ip == "5.6.7.8"
        assert event.username == "administrator"
        assert event.hostname == "dc-01"


class TestNormalizeElastic:
    """Elastic-specific normalizer tests."""

    def test_elastic_minimal(self):
        event = normalize_event({"source": "elastic", "raw_event": {"event": {"kind": "alert"}}})
        assert event.source == "elastic"
        assert event.event_type == "alert"

    def test_elastic_with_fields(self):
        event = normalize_event({
            "source": "elastic",
            "raw_event": {
                "@timestamp": "2026-05-21T10:00:00Z",
                "event": {"kind": "detection", "severity": "critical"},
                "source": {"ip": "9.9.9.9"},
                "destination": {"ip": "10.10.10.10"},
                "host": {"hostname": "elastic-node-1"},
            },
        })
        assert event.severity == "critical"
        assert event.src_ip == "9.9.9.9"
        assert event.dst_ip == "10.10.10.10"
        assert event.hostname == "elastic-node-1"


class TestNormalizeQRadar:
    """QRadar-specific normalizer tests."""

    def test_qradar_offense(self):
        event = normalize_event({
            "source": "qradar",
            "raw_event": {
                "name": "Port Scan Detected",
                "severity": 7,
                "category_name": "Recon",
                "source_ip": "1.2.3.4",
                "destination_ip": "10.0.0.1",
            },
        })
        assert event.source == "qradar"
        assert event.title == "Port Scan Detected"
        assert event.severity == "high"
        assert event.event_type == "Recon"
        assert event.src_ip == "1.2.3.4"
        assert event.dst_ip == "10.0.0.1"
