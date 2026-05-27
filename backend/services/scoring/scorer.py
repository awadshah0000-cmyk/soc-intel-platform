"""Deterministic, explainable triage scoring engine.

Scoring inputs (from ADR-002):

* severity             → base score
* repeated entities    → persistence bonus
* IOC presence         → threat boost
* event frequency      → velocity multiplier
* incident growth rate → escalation factor

All scores are traceable to their inputs.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from services.observability import SCORING_DURATION_SECONDS, SCORING_DISTRIBUTION

# ── Severity weights ──────────────────────────────────────────────────

_SEVERITY_BASE: dict[str, float] = {
    "low": 10.0,
    "medium": 30.0,
    "high": 60.0,
    "critical": 85.0,
}

# ── Triage levels ─────────────────────────────────────────────────────

_TRIAGE_LEVELS: list[tuple[float, str]] = [
    (80.0, "critical"),
    (55.0, "high"),
    (25.0, "medium"),
    (0.0, "low"),
]


@dataclass
class ScoreInput:
    """All inputs required to compute a triage score."""

    severity: str  # low | medium | high | critical
    repeated_entity_count: int = 0
    ioc_present: bool = False
    event_frequency_last_hour: int = 0
    incident_alert_count: int = 1


@dataclass
class ScoreOutput:
    """Final score with a human-readable breakdown."""

    priority_score: float
    triage_level: str
    breakdown: dict[str, float]


def compute_triage_score(inputs: ScoreInput) -> ScoreOutput:
    """Compute a deterministic triage score.

    The score is a float between 0 and 100:
    * 0-24   → low
    * 25-54  → medium
    * 55-79  → high
    * 80-100 → critical

    Each input component is documented in the returned ``breakdown`` dict.
    """
    _start = time.monotonic()
    breakdown: dict[str, float] = {}

    # 1. Base severity score
    base = _SEVERITY_BASE.get(inputs.severity.lower(), 10.0)
    breakdown["base_severity"] = base

    # 2. Entity recurrence bonus
    entity_bonus = min(inputs.repeated_entity_count * 5.0, 20.0)
    if entity_bonus > 0:
        breakdown["entity_recurrence"] = entity_bonus

    # 3. IOC presence boost
    ioc_boost = 15.0 if inputs.ioc_present else 0.0
    if ioc_boost > 0:
        breakdown["ioc_presence"] = ioc_boost

    # 4. Event frequency velocity
    freq_bonus = min(inputs.event_frequency_last_hour * 2.0, 15.0)
    if freq_bonus > 0:
        breakdown["event_frequency"] = freq_bonus

    # 5. Incident growth factor
    growth_bonus = min((inputs.incident_alert_count - 1) * 3.0, 10.0)
    if growth_bonus > 0:
        breakdown["incident_growth"] = growth_bonus

    # Compute final score (capped at 100)
    raw = base + entity_bonus + ioc_boost + freq_bonus + growth_bonus
    priority_score = min(raw, 100.0)
    breakdown["total"] = priority_score

    # Map to triage level
    triage_level = "low"
    for threshold, level in _TRIAGE_LEVELS:
        if priority_score >= threshold:
            triage_level = level
            break

    SCORING_DURATION_SECONDS.observe(time.monotonic() - _start)
    SCORING_DISTRIBUTION.observe(priority_score)

    return ScoreOutput(
        priority_score=round(priority_score, 1),
        triage_level=triage_level,
        breakdown=breakdown,
    )
