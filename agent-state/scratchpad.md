# Scratchpad

Temporary working memory for agents.

Rules:
- disposable notes only
- may contain partial reasoning
- may contain TODO chains
- may contain temporary debugging notes
- NEVER store verified architecture decisions here
- NEVER store credentials, tokens, or secrets
- clean frequently
- not considered source of truth

## Phase 1 Complete — 2026-05-23

### What was built
- 5 services: normalization, entities, fingerprinting, correlation, scoring
- 2 endpoints: POST /api/routes/ingest, GET /api/routes/investigation/{id}
- 46 tests, all passing

### Key architectural notes
- All services are pure/deterministic — no AI, no randomness
- Scoring is fully explainable via `breakdown` dict
- Fingerprinting uses stable SHA-256 across canonical fields
- Correlation uses fingerprint match first, entity overlap second
- No raw SQL anywhere — ORM only
- No auth yet — routes are open

### Phase 1 Complete ✅
- Ingest ✅ → Investigate ✅ → Decide ✅
- The full ingest→investigate→decide workflow is now operational

### Phase 2 Started ✅
- IOC enrichment engine built with deterministic consensus logic
- IOC pipeline wired into ingest — scoring now uses actual IOC verdicts
- Celery task available for async enrichment
- Stub checkers return "unknown" until real API keys are configured

### Phase 3 Complete ✅ — Entity Registry
- Entity search, profile, timeline endpoints built and tested
- 11 integration tests added

### Phase 4 Complete ✅ — Analyst Triage Queue
- GET /api/routes/incidents — paginated, filterable, sortable incident queue
- 11 integration tests added

### Pending
- Real API connector implementations for VirusTotal, AbuseIPDB, OTX, URLScan
- AI enrichment (labeled, isolated, timeout-protected)
- Authentication (JWT + RBAC)
- WebSocket streaming
- Frontend features