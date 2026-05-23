# System Architecture

## Core Pipeline

Ingest
→ Normalize
→ Fingerprint
→ Correlate
→ Enrich
→ Score
→ Persist
→ Notify

---

# INGESTION FLOW

POST /ingest
    ↓
normalize_event()
    ↓
build_fingerprint()
    ↓
correlate_for_incident()
    ↓
IOC enrichment
    ↓
AI enrichment
    ↓
triage scoring
    ↓
persist alert
    ↓
stream websocket update

---

# TRIAGE PHILOSOPHY

Triage scoring is deterministic.

Inputs:
- IOC consensus
- event severity
- correlation count
- entity recurrence
- confidence weighting

AI summaries are NEVER scoring inputs.

---

# INVESTIGATION MODEL

Investigation is:
- single-page,
- context-preserving,
- entity-driven.

Entity pivoting must never destroy analyst context.

---

# ENTITY MODEL

Entities:
- IP
- user
- hostname

Entities must:
- persist historical relationships,
- support pivoting,
- preserve timeline continuity.

---

# TIMELINE MODEL

Timeline clusters:
- burst
- spread
- repeated_failure
- distributed_scan
- cross_source

Raw event spam is forbidden.

---

# WEBSOCKET MODEL

WebSocket path:
`/ws/alerts`

Purpose:
- real-time alert streaming,
- triage updates,
- live investigation refreshes.

Must remain lightweight.

---

# ARCHITECTURAL BOUNDARIES

Backend responsibilities:
- ingestion,
- enrichment,
- persistence,
- scoring,
- authorization.

Frontend responsibilities:
- rendering,
- interaction,
- focus modes,
- analyst workflow.

Never move business logic into frontend.