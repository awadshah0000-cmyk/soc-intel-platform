# Changelog

## [0.3.0] — 2026-05-21 — Decision System

### Added
- **POST /api/routes/investigation/{incident_id}/action** — immutable analyst decision endpoint
  - Actions: escalate (→escalated), dismiss (→closed), investigate (→under_investigation)
  - Validates incident existence (404)
  - Validates action enum (422)
  - Append-only, timestamped, attributable
- **6 integration tests** — all actions, invalid action, not-found, append-only verification

### Changed
- `backend/api/__init__.py` — exported decision_router
- `backend/app/main.py` — registered decision_router

### Verified
- All 52 tests pass ✅
- Code review passed — clean, surgical addition ✅

## [0.4.0] — 2026-05-21 — IOC Enrichment Engine

### Added
- **`services/ioc/checker.py`** — Deterministic IOC enrichment engine with:
  - IOC type inference (ip, hash, domain)
  - Per-source stub checkers (virustotal, abuseipdb, otx, urlscan)
  - Consensus aggregation (majority rule, malicious > suspicious)
  - Overall verdict computation across multiple IOC values
- **`services/ioc/__init__.py`** — IOC service package exports
- **`workers/ioc_tasks.py`** — Celery task for async IOC enrichment
- **30 tests** for IOC checker (type inference, extraction, consensus, pipeline)

### Changed
- **`api/routes/ingest.py`** — IOC enrichment wired into ingest pipeline (Step 8):
  - Extracts IOC values from alert entities (IPs, hashes, domains)
  - Runs IOC checker pipeline synchronously
  - Persists IOCResult records per source per IOC value
  - Scoring uses actual `ioc_present` from IOC verdict instead of hardcoded False
- **`services/__init__.py`** — exports IOC service symbols

### Verified
- All 76 tests pass ✅ (46 existing + 30 new)
- Code review passed — deterministic, no AI, no fabricated intelligence ✅

## [0.5.0] — 2026-05-21 — Analyst Triage Queue

### Added
- **GET /api/routes/incidents** — paginated, filterable, sortable incident queue
  - Filters: status, severity, search (title)
  - Sort: created_at, updated_at, severity, confidence_score, alert_count
  - Pagination: limit (1-100), offset
  - Response includes alert_count, entity_count, top_severity, last_decision
  - Invalid filters return 422
- **`services/incidents/queue.py`** — incident list service with:
  - Separate entity count query (avoids MissingGreenlet from lazy loading)
  - Pre-formatted queue item dicts with computed fields
  - Case-based severity sorting
- **`tests/test_triage_queue.py`** — 11 integration tests
  - Search, filter by status/severity, sort by created_at/severity
  - Pagination (limit/offset), item shape validation
  - Invalid filter handling (422)

### Changed
- `backend/schemas/incident.py` — added `IncidentQueueItem`, `IncidentQueueResponse`
- `backend/api/routes/incidents.py` — new route file
- `services/incidents/__init__.py` — new service package
- `backend/tests/conftest.py` — shared `client` fixture (extracted from test_routes.py)
- `backend/api/__init__.py`, `app/main.py`, `schemas/__init__.py` — wiring

### Verified
- All 98 tests pass ✅ (+11 new triage queue tests)
- Code review passed — clean, no dead code, no lazy loading issues ✅

## [0.2.0] — 2026-05-23 — Phase 1: Core Backend Pipeline

### Added
- **Normalization service** (`services/normalization/`) — 5 SIEM mappers: Wazuh, Splunk, Elastic, QRadar, generic
- **Entity extraction service** (`services/entities/`) — IPs, domains, usernames, hashes, hostnames with dedup
- **Fingerprinting service** (`services/fingerprinting/`) — stable SHA-256 dedup hash
- **Correlation engine** (`services/correlation/`) — fingerprint match + entity overlap with time window
- **Deterministic scoring engine** (`services/scoring/`) — explainable, 5 inputs, no AI
- **POST /api/routes/ingest** — full pipeline endpoint, strict Pydantic validation
- **GET /api/routes/investigation/{incident_id}** — single-call investigation with alerts, entities, decisions, summaries, triage score
- **Alembic migration** — all 9 tables with indexes
- **46 tests** — normalization, entity extraction, fingerprinting, scoring, route integration

### Changed
- `backend/app/main.py` — registered ingest + investigation routers
- `backend/api/__init__.py` — exports route routers
- `backend/services/__init__.py` — re-exports all services
- `backend/schemas/incident.py` — added `entities`, `triage_score`, `triage_level` to `IncidentDetail`
- `backend/services/entities/extractor.py` — fixed `Callable` type annotation

### Verified
- All 46 tests pass ✅
- Code review passed — all issues resolved ✅
- Normalization deterministic ✅
- Scoring fully explainable with breakdown ✅
- Fingerprinting stable across identical inputs ✅

## [0.1.0] — 2026-05-21 — Project Foundation

### Added
- `.gitignore`, `.dockerignore`, `README.md` foundational files
- `backend/` — FastAPI skeleton with 8 service packages
- `frontend-next/` — Next.js 15 skeleton with App Router
- `docker-compose.yml` — backend + frontend orchestration
- `backend/Dockerfile`, `frontend-next/Dockerfile` — container builds
- `GET /health` endpoint → `{"status": "ok"}`
- `backend/tests/test_health.py` — health endpoint test
- `agent-state/verification-report.md` — initialization report

### Verified
- Backend boots on port 8000 ✅
- Health endpoint responds correctly ✅
- Backend tests pass ✅
- Frontend boots on port 3000 ✅
- Frontend dependencies install ✅
