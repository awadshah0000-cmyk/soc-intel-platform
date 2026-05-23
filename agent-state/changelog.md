# Changelog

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
