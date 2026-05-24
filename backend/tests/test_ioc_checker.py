"""Tests for the async IOC enrichment service."""

import pytest

from services.ioc.checker import (
    VERDICT_CLEAN,
    VERDICT_MALICIOUS,
    VERDICT_SUSPICIOUS,
    VERDICT_UNKNOWN,
    _aggregate_results,
    _infer_ioc_type,
    check_single_ioc,
    determine_consensus_verdict,
    extract_ioc_values_from_entities,
    ioc_checker_pipeline,
    IOCCheckResult,
    IOCConsensusResult,
)


# ── IOC type inference ────────────────────────────────────────────────


def test_infer_ip():
    assert _infer_ioc_type("192.168.1.1") == "ip"
    assert _infer_ioc_type("10.0.0.255") == "ip"
    assert _infer_ioc_type("0.0.0.0") == "ip"


def test_infer_hash_md5():
    assert _infer_ioc_type("d41d8cd98f00b204e9800998ecf8427e") == "hash"


def test_infer_hash_sha1():
    assert _infer_ioc_type("a9993e364706816aba3e25717850c26c9cd0d89d") == "hash"


def test_infer_hash_sha256():
    assert (
        _infer_ioc_type(
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        )
        == "hash"
    )


def test_infer_domain():
    assert _infer_ioc_type("example.com") == "domain"
    assert _infer_ioc_type("sub.domain.org") == "domain"
    assert _infer_ioc_type("test.co.uk") == "domain"


def test_infer_unknown():
    assert _infer_ioc_type("not_an_ioc") == "unknown"
    assert _infer_ioc_type("") == "unknown"
    assert _infer_ioc_type("just_a_string") == "unknown"


# ── Extract IOC values from entities ──────────────────────────────────


def test_extract_ioc_values_all_types():
    result = extract_ioc_values_from_entities(
        ip_addresses=["10.0.0.1", "192.168.1.1"],
        hashes=["d41d8cd98f00b204e9800998ecf8427e"],
        domains=["evil.com"],
        hostnames=["server-01"],
    )
    assert "10.0.0.1" in result
    assert "192.168.1.1" in result
    assert "d41d8cd98f00b204e9800998ecf8427e" in result
    assert "evil.com" in result
    assert "server-01" not in result  # hostnames are not IOC-checkable


def test_extract_ioc_values_empty():
    assert extract_ioc_values_from_entities() == []


def test_extract_ioc_values_none():
    assert extract_ioc_values_from_entities(ip_addresses=None) == []


# ── Single IOC check (async providers) ───────────────────────────────


@pytest.mark.asyncio
async def test_check_single_ip():
    result = await check_single_ioc("10.0.0.1")
    assert result.ioc_value == "10.0.0.1"
    assert result.consensus_verdict == VERDICT_UNKNOWN
    assert result.sources_checked == 4  # All 4 sources
    assert len(result.source_results) == 4
    for sr in result.source_results:
        # No API keys configured → all return unknown
        assert sr.verdict == VERDICT_UNKNOWN


@pytest.mark.asyncio
async def test_check_single_hash():
    result = await check_single_ioc("d41d8cd98f00b204e9800998ecf8427e")
    assert result.ioc_value == "d41d8cd98f00b204e9800998ecf8427e"
    assert len(result.source_results) == 4


@pytest.mark.asyncio
async def test_check_single_domain():
    result = await check_single_ioc("evil.com")
    assert result.consensus_verdict == VERDICT_UNKNOWN


@pytest.mark.asyncio
async def test_check_single_with_custom_sources():
    result = await check_single_ioc("10.0.0.1", sources=["virustotal"])
    assert result.sources_checked == 1
    assert len(result.source_results) == 1
    assert result.source_results[0].source == "virustotal"


# ── Consensus aggregation ─────────────────────────────────────────────


def test_aggregate_all_unknown():
    results = [
        IOCCheckResult(ioc_value="10.0.0.1", source="vt", verdict=VERDICT_UNKNOWN),
        IOCCheckResult(ioc_value="10.0.0.1", source="abuse", verdict=VERDICT_UNKNOWN),
    ]
    consensus = _aggregate_results("10.0.0.1", results)
    assert consensus.consensus_verdict == VERDICT_UNKNOWN
    assert consensus.consensus_confidence == 0.0
    assert consensus.sources_checked == 2


def test_aggregate_majority_malicious():
    results = [
        IOCCheckResult(ioc_value="10.0.0.1", source="vt", verdict=VERDICT_MALICIOUS),
        IOCCheckResult(ioc_value="10.0.0.1", source="abuse", verdict=VERDICT_MALICIOUS),
        IOCCheckResult(ioc_value="10.0.0.1", source="otx", verdict=VERDICT_CLEAN),
    ]
    consensus = _aggregate_results("10.0.0.1", results)
    assert consensus.consensus_verdict == VERDICT_MALICIOUS
    assert consensus.consensus_confidence == 66.7  # 2/3
    assert consensus.malicious_count == 2
    assert consensus.clean_count == 1


def test_aggregate_suspicious():
    results = [
        IOCCheckResult(ioc_value="10.0.0.1", source="vt", verdict=VERDICT_SUSPICIOUS),
        IOCCheckResult(ioc_value="10.0.0.1", source="abuse", verdict=VERDICT_SUSPICIOUS),
        IOCCheckResult(ioc_value="10.0.0.1", source="otx", verdict=VERDICT_CLEAN),
    ]
    consensus = _aggregate_results("10.0.0.1", results)
    assert consensus.consensus_verdict == VERDICT_SUSPICIOUS
    assert consensus.suspicious_count == 2


def test_aggregate_clean():
    results = [
        IOCCheckResult(ioc_value="10.0.0.1", source="vt", verdict=VERDICT_CLEAN),
        IOCCheckResult(ioc_value="10.0.0.1", source="abuse", verdict=VERDICT_CLEAN),
    ]
    consensus = _aggregate_results("10.0.0.1", results)
    assert consensus.consensus_verdict == VERDICT_CLEAN
    assert consensus.consensus_confidence == 100.0


def test_aggregate_malicious_overrides_suspicious():
    results = [
        IOCCheckResult(ioc_value="10.0.0.1", source="vt", verdict=VERDICT_MALICIOUS),
        IOCCheckResult(ioc_value="10.0.0.1", source="abuse", verdict=VERDICT_SUSPICIOUS),
    ]
    consensus = _aggregate_results("10.0.0.1", results)
    assert consensus.consensus_verdict == VERDICT_MALICIOUS


# ── Overall consensus across multiple values ──────────────────────────


def test_determine_consensus_malicious_wins():
    results = [
        IOCConsensusResult(
            ioc_value="10.0.0.1",
            consensus_verdict=VERDICT_CLEAN,
            consensus_confidence=100.0,
        ),
        IOCConsensusResult(
            ioc_value="evil.com",
            consensus_verdict=VERDICT_MALICIOUS,
            consensus_confidence=75.0,
        ),
    ]
    verdict, confidence = determine_consensus_verdict(results)
    assert verdict == VERDICT_MALICIOUS
    assert confidence == 75.0


def test_determine_consensus_suspicious():
    results = [
        IOCConsensusResult(
            ioc_value="10.0.0.1",
            consensus_verdict=VERDICT_CLEAN,
            consensus_confidence=100.0,
        ),
        IOCConsensusResult(
            ioc_value="evil.com",
            consensus_verdict=VERDICT_SUSPICIOUS,
            consensus_confidence=50.0,
        ),
    ]
    verdict, _ = determine_consensus_verdict(results)
    assert verdict == VERDICT_SUSPICIOUS


def test_determine_consensus_all_clean():
    results = [
        IOCConsensusResult(
            ioc_value="10.0.0.1",
            consensus_verdict=VERDICT_CLEAN,
            consensus_confidence=100.0,
        ),
    ]
    verdict, _ = determine_consensus_verdict(results)
    assert verdict == VERDICT_CLEAN


def test_determine_consensus_empty():
    verdict, confidence = determine_consensus_verdict([])
    assert verdict == VERDICT_CLEAN
    assert confidence == 0.0


# ── Full pipeline ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_pipeline_no_iocs():
    results, verdict, confidence = await ioc_checker_pipeline()
    assert results == []
    assert verdict == VERDICT_CLEAN
    assert confidence == 0.0


@pytest.mark.asyncio
async def test_pipeline_with_iocs():
    results, verdict, confidence = await ioc_checker_pipeline(
        ip_addresses=["10.0.0.1"],
    )
    assert len(results) == 1
    assert results[0].ioc_value == "10.0.0.1"
    # No API keys configured → unknown, verdict stays clean
    assert verdict == VERDICT_CLEAN
