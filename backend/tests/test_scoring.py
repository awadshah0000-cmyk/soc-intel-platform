"""Tests for deterministic triage scoring service."""

import pytest
from services.scoring import ScoreInput, compute_triage_score


class TestTriageScoring:
    """Deterministic scoring engine tests."""

    def test_low_severity_low_score(self):
        result = compute_triage_score(ScoreInput(severity="low"))
        assert result.priority_score < 25.0
        assert result.triage_level == "low"

    def test_medium_severity(self):
        result = compute_triage_score(ScoreInput(severity="medium"))
        assert 25.0 <= result.priority_score < 55.0
        assert result.triage_level == "medium"

    def test_high_severity(self):
        result = compute_triage_score(ScoreInput(severity="high"))
        assert 55.0 <= result.priority_score < 80.0
        assert result.triage_level == "high"

    def test_critical_severity(self):
        result = compute_triage_score(ScoreInput(severity="critical"))
        assert result.priority_score >= 80.0
        assert result.triage_level == "critical"

    def test_entity_recurrence_bonus(self):
        base = compute_triage_score(ScoreInput(severity="medium", repeated_entity_count=0))
        with_recurrence = compute_triage_score(ScoreInput(severity="medium", repeated_entity_count=3))
        assert with_recurrence.priority_score > base.priority_score

    def test_ioc_boost(self):
        without = compute_triage_score(ScoreInput(severity="medium", ioc_present=False))
        with_ioc = compute_triage_score(ScoreInput(severity="medium", ioc_present=True))
        assert with_ioc.priority_score > without.priority_score
        assert "ioc_presence" in with_ioc.breakdown

    def test_score_capped_at_100(self):
        result = compute_triage_score(ScoreInput(
            severity="critical",
            repeated_entity_count=10,
            ioc_present=True,
            event_frequency_last_hour=50,
            incident_alert_count=20,
        ))
        assert result.priority_score <= 100.0

    def test_breakdown_is_explainable(self):
        result = compute_triage_score(ScoreInput(
            severity="high",
            repeated_entity_count=2,
            ioc_present=True,
        ))
        assert "base_severity" in result.breakdown
        assert "entity_recurrence" in result.breakdown
        assert "ioc_presence" in result.breakdown
        assert "total" in result.breakdown
        # Verify the breakdown adds up
        assert result.breakdown["total"] == result.priority_score

    def test_deterministic_output(self):
        inputs = ScoreInput(severity="high", repeated_entity_count=2, ioc_present=True)
        r1 = compute_triage_score(inputs)
        r2 = compute_triage_score(inputs)
        assert r1.priority_score == r2.priority_score
        assert r1.triage_level == r2.triage_level
