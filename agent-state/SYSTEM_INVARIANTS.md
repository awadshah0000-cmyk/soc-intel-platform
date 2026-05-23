# SYSTEM INVARIANTS

These rules can NEVER be broken.

- All routes require RBAC
- All alerts are immutable after ingestion
- All ingestion failures go to DLQ
- AI enrichment must never block ingestion
- WebSocket authentication is mandatory
- Frontend never directly accesses database
- All schemas must use Pydantic
- All DB access must use SQLAlchemy ORM
- No raw SQL allowed
- No secrets hardcoded
- JWT verification required everywhere
- Docker services must remain isolated
- Every schema change requires Alembic migration