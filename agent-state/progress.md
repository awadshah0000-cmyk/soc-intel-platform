# Progress Log

## Format Rule
- Only record completed work
- Must include date
- Must include proof/verification result
- Never include planned tasks

---

## [2026-05-21] Project Foundation Initialized
Status: COMPLETED ✓

### What was done
- Created `.gitignore`, `.dockerignore`, `README.md`
- Created backend skeleton (FastAPI, 10 packages, health endpoint)
- Created frontend-next skeleton (Next.js 15, App Router, TypeScript strict)
- Created Docker foundation (docker-compose.yml, both Dockerfiles)
- Added `GET /health` endpoint returning `{"status": "ok"}`

### Verification Results
- Backend boot: ✅ uvicorn started on port 8000
- Health endpoint: ✅ `GET /health` → `{"status":"ok"}`
- Backend test: ✅ `pytest tests/test_health.py` passed
- Frontend boot: ✅ `npm run dev` started on port 3000
- Frontend deps: ✅ `npm install` completed

### Unresolved
- `python3-venv` not available (`--break-system-packages` used)
- Tailwind v4 engine warning (Node 18, requires 20)
- No database configured yet

---

---

## [2026-05-23] Phase 1 — Core Backend Operational Pipeline
Status: COMPLETED ✓

### What was done
- 5 backend services: normalization, entity extraction, fingerprinting, correlation, deterministic scoring
- POST /api/routes/ingest — full ingestion pipeline (normalize → extract → fingerprint → correlate → score → persist)
- GET /api/routes/investigation/{incident_id} — single-call investigation with alerts, entities, decisions, summaries, triage score
- Alembic migration for all 9 tables
- 46 tests across all services and routes

### Verification Results
- All 46 tests pass ✅ (2.15s)
- Normalization handles 5 SIEM sources (Wazuh, Splunk, Elastic, QRadar, generic) ✅
- Entity extraction deduplicates correctly ✅
- Fingerprinting is deterministic and stable ✅
- Correlation correctly matches via fingerprint and entity overlap ✅
- Scoring is explainable with full breakdown ✅
- Ingest returns proper 201 with alert_id, incident_id, fingerprint, score ✅
- Investigation returns full incident context from single endpoint ✅
- Invalid payloads return 422 validation errors ✅
- Code review passed — all issues resolved ✅

### Unresolved
- No authentication (JWT/RBAC) — routes are open
- No IOC enrichment connectors (VirusTotal, AbuseIPDB, OTX, URLScan)
- No AI enrichment
- No WebSocket streaming
- No frontend features

---

## [2026-05-21] Phase 1.1 — Decision System
Status: COMPLETED ✓

### What was done
- POST /api/routes/investigation/{incident_id}/action — records immutable analyst decisions
- Actions: escalate (→escalated), dismiss (→closed), investigate (→under_investigation)
- 6 new integration tests covering all actions, invalid actions, 404, and append-only semantics

### Verification Results
- All 52 tests pass ✅ (8.79s)
- Code review passed — clean, surgical addition, no bloat ✅

### Unresolved
- No authentication (JWT/RBAC) — routes are open
- No IOC enrichment connectors
- No AI enrichment
- No WebSocket streaming
- No frontend features

## [2026-05-21] Phase 3 — Entity Registry
Status: COMPLETED ✓

### What was done
- `services/entities/registry.py` — entity search, profile, timeline queries
- `GET /api/routes/entities` — search/filter entities with pagination
- `GET /api/routes/entities/{entity_id}` — full profile with alerts + incidents
- `GET /api/routes/entities/{entity_id}/timeline` — chronological alert history
- 11 integration tests covering all endpoints

### Verification Results
- All 87 tests pass ✅ (11 new entity registry tests)
- Code review passed ✅

---

## [2026-05-21] Phase 4 — Analyst Triage Queue
Status: COMPLETED ✓

### What was done
- `services/incidents/queue.py` — incident list service with filters, sort, pagination
- `GET /api/routes/incidents` — analyst triage queue endpoint
  - Filters: status, severity, search (title)
  - Sort: created_at, updated_at, severity, confidence_score, alert_count
  - Pagination: limit (1-100), offset
  - Response: alert_count, entity_count, top_severity, last_decision
- `tests/conftest.py` — shared client fixture extracted
- 11 integration tests

### Verification Results
- All 98 tests pass ✅ (+11 new triage queue tests)
- Code review passed — no lazy loading issues, clean patterns ✅

---

## Completed Milestones

- [2026-05-21] **Phase 0 — Project Foundation** ✅
- [2026-05-23] **Phase 1 — Core Pipeline** ✅
- [2026-05-21] **Phase 2 — IOC Enrichment** ✅
- [2026-05-21] **Phase 3 — Entity Registry** ✅
- [2026-05-21] **Phase 4 — Analyst Triage Queue** ✅