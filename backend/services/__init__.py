"""Services — re-exported for convenient access."""

from services.normalization import NormalizedEvent, normalize_event
from services.entities import ExtractedEntity, extract_entities
from services.fingerprinting import build_fingerprint
from services.correlation import correlate_for_incident
from services.scoring import ScoreInput, ScoreOutput, compute_triage_score
from services.ioc import (
    check_iocs_for_alert,
    determine_consensus_verdict,
    extract_ioc_values_from_entities,
    ioc_checker_pipeline,
    IOCConsensusResult,
)
from services.dlq import (
    list_dlq_entries,
    record_dlq_entry,
    resolve_dlq_entry,
)
from services.ai.enrichment import (
    AIEnrichmentInput,
    AIEnrichmentOutput,
    generate_ai_summary,
)

__all__ = [
    "NormalizedEvent",
    "normalize_event",
    "ExtractedEntity",
    "extract_entities",
    "build_fingerprint",
    "correlate_for_incident",
    "ScoreInput",
    "ScoreOutput",
    "compute_triage_score",
    "check_iocs_for_alert",
    "determine_consensus_verdict",
    "extract_ioc_values_from_entities",
    "ioc_checker_pipeline",
    "IOCConsensusResult",
    "list_dlq_entries",
    "record_dlq_entry",
    "resolve_dlq_entry",
    "AIEnrichmentInput",
    "AIEnrichmentOutput",
    "generate_ai_summary",
]
