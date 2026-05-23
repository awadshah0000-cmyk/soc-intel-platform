# Current Task

**Date:** 2026-05-23
**Status:** COMPLETED ✓

---

## Phase 1 — Core Backend Operational Pipeline

### Goal
Build the first real operational pipeline: ingest → normalize → extract entities → fingerprint → correlate → score → persist → investigate.

### Completed
- [x] Normalization service — 5 SIEM mappers (Wazuh, Splunk, Elastic, QRadar, generic)
- [x] Entity extraction service — IPs, domains, usernames, hashes, hostnames with dedup
- [x] Fingerprinting service — stable SHA-256 hash-based dedup
- [x] Correlation engine — fingerprint match + entity overlap with time window
- [x] Deterministic triage scoring — explainable, no AI, 5 inputs
- [x] POST /api/routes/ingest — full pipeline, strict validation, 201 response
- [x] GET /api/routes/investigation/{incident_id} — single-call with alerts, entities, decisions
- [x] Alembic migrations for all 9 tables
- [x] 46 tests passing (services + routes)
- [x] Code review complete — all issues resolved

### Next Up
Phase 2 — Intelligence Layer:
1. IOC enrichment (VirusTotal, AbuseIPDB, OTX, URLScan)
2. AI enrichment (labeled, isolated, timeout-protected)
3. Entity registry (historical queries, pivoting)
4. Decision endpoint POST /api/routes/investigation/{id}/action
