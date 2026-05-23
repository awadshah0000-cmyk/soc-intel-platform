# Known Risks

## [2026-05-23] Phase 1 Risks

### 🟡 No Authentication (Medium)
- **Risk:** All routes are publicly accessible — no JWT validation or RBAC
- **Mitigation:** Routed as RBAC-ready (analyst_id field in schemas), auth middleware planned for next phase
- **Status:** Open, accepted for Phase 1

### 🟡 No Input Rate Limiting (Low)
- **Risk:** POST /api/routes/ingest has no rate limiting — could be abused
- **Mitigation:** Acceptable for dev phase; add middleware in production hardening
- **Status:** Open

### 🟡 Correlation Self-Match Edge Case (Low)
- **Risk:** Entity overlap query doesn't exclude current alert ID; works correctly due to incident_id check order but fragile
- **Mitigation:** Add `Alert.id != current_alert_id` filter when correlation runs before alert has incident_id
- **Status:** Open, minor

### 🟡 No IOC Enrichment (Medium)
- **Risk:** Scoring assumes ioc_present=False; all alerts scored without threat intel context
- **Mitigation:** IOC enrichment is Phase 2 deliverable
- **Status:** Open, planned

### 🟢 Decision System Operational (New)
- **Risk:** None — clean, surgical addition with full test coverage
- **Status:** Resolved, all 6 tests passing

### 🟡 SQLite for Development Only (Low)
- **Risk:** SQLite doesn't support concurrent writes — will block under load
- **Mitigation:** PostgreSQL configured in docker-compose.yml for production
- **Status:** Open, accepted

This file tracks:
- security risks
- technical debt
- unstable modules
- scaling bottlenecks
- dangerous assumptions
- temporary hacks

Agents must:
- classify severity
- include mitigation
- update status after fixes