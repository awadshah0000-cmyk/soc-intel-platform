"""Tests for entity extraction service."""

import pytest
from services.normalization import NormalizedEvent
from services.entities import extract_entities


class TestEntityExtraction:
    """Deterministic entity extraction tests."""

    def test_extract_ip_entities(self):
        event = NormalizedEvent(
            source="wazuh",
            event_type="scan",
            src_ip="10.0.0.1",
            dst_ip="10.0.0.2",
        )
        entities = extract_entities(event)
        ips = [e for e in entities if e.entity_type == "ip"]
        assert len(ips) == 2
        assert ips[0].value == "10.0.0.1"
        assert ips[1].value == "10.0.0.2"

    def test_extract_username(self):
        event = NormalizedEvent(
            source="splunk",
            event_type="auth_failure",
            username="admin",
        )
        entities = extract_entities(event)
        users = [e for e in entities if e.entity_type == "username"]
        assert len(users) == 1
        assert users[0].value == "admin"

    def test_extract_hostname(self):
        event = NormalizedEvent(
            source="elastic",
            event_type="alert",
            hostname="web-server-01",
        )
        entities = extract_entities(event)
        hosts = [e for e in entities if e.entity_type == "hostname"]
        assert len(hosts) == 1
        assert hosts[0].value == "web-server-01"

    def test_extract_hashes(self):
        event = NormalizedEvent(
            source="wazuh",
            event_type="malware",
            hashes=["d41d8cd98f00b204e9800998ecf8427e"],
        )
        entities = extract_entities(event)
        hashes = [e for e in entities if e.entity_type == "hash"]
        assert len(hashes) == 1

    def test_extract_domains(self):
        event = NormalizedEvent(
            source="generic",
            event_type="c2",
            domains=["evil.com"],
        )
        entities = extract_entities(event)
        domains = [e for e in entities if e.entity_type == "domain"]
        assert len(domains) == 1

    def test_deduplicates_identical_entities(self):
        event = NormalizedEvent(
            source="wazuh",
            event_type="scan",
            src_ip="10.0.0.1",
            dst_ip="10.0.0.1",  # same IP
        )
        entities = extract_entities(event)
        ips = [e for e in entities if e.entity_type == "ip"]
        assert len(ips) == 1  # deduplicated

    def test_empty_event_returns_empty_list(self):
        event = NormalizedEvent(source="test", event_type="test")
        entities = extract_entities(event)
        assert entities == []

    def test_entities_sorted_by_type_then_value(self):
        event = NormalizedEvent(
            source="test",
            event_type="scan",
            src_ip="10.0.0.2",
            dst_ip="10.0.0.1",
            hostname="server-a",
            username="analyst",
        )
        entities = extract_entities(event)
        for i in range(len(entities) - 1):
            assert (entities[i].entity_type, entities[i].value) <= (
                entities[i + 1].entity_type,
                entities[i + 1].value,
            )
