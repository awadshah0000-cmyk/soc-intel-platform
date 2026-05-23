# Testing Checklist

Before claiming completion:

## Backend

- run pytest
- verify imports
- validate migrations
- boot FastAPI
- verify Redis connectivity
- verify Celery worker startup

---

## Frontend

- run typecheck
- run lint
- verify routes
- verify API connectivity
- verify focus modes
- verify websocket connection

---

## Docker

- docker compose up
- confirm all services healthy
- confirm DB connectivity
- confirm Redis connectivity

---

## API Validation

Verify:
- auth works,
- RBAC works,
- invalid payloads fail safely,
- websocket authentication works.

---

## SOC Validation

Verify:
- enrichment pipeline works,
- IOC consensus is explainable,
- AI output is labeled,
- triage remains deterministic.

---

## FINAL RULE

Never claim:
- “working”
- “fixed”
- “production-ready”

without validation evidence.