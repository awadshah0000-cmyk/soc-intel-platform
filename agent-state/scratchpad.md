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

### Pending for Phase 2
- IOC enrichment (VirusTotal, AbuseIPDB, OTX, URLScan)
- AI enrichment (labeled, isolated, timeout-protected)
- Entity registry services (historical queries, pivoting)
- Decision endpoint (POST /api/routes/investigation/{id}/action)
- Authentication (JWT + RBAC)
- WebSocket streaming