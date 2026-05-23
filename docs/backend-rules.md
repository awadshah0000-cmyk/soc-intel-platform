# Backend Rules

## SERVICE STRUCTURE

Allowed:
- routes/
- services/
- db/models/
- schemas/
- workers/

Avoid:
- unnecessary abstraction layers,
- repository patterns,
- service factories.

---

# ROUTE RULES

Routes should:
- validate input,
- call services,
- return schemas.

Routes should NOT:
- contain business logic,
- perform enrichment directly,
- manipulate DB heavily.

---

# DATABASE RULES

Use:
- SQLAlchemy ORM,
- typed models,
- relationships,
- indexes.

Every schema change:
- requires migration,
- requires backward compatibility consideration.

---

# ENRICHMENT RULES

IOC enrichment:
- async only,
- cached,
- explainable.

AI enrichment:
- optional,
- isolated,
- timeout-protected.

---

# CELERY RULES

Use Celery only for:
- enrichment,
- polling,
- scheduled jobs.

Never:
- offload lightweight synchronous operations.

---

# PERFORMANCE RULES

Avoid:
- N+1 queries,
- blocking HTTP calls,
- large joins without indexes.

Prefer:
- pagination,
- indexed lookups,
- caching,
- aggregation tables.