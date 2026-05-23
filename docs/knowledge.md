# SOC Intel Platform — Operational Knowledge Base

Version: 1.0
Status: Active
Purpose: Persistent architectural memory and implementation contract for all AI agents and developers.

---

# PRIMARY DIRECTIVE

This platform prioritizes:

1. correctness
2. explainability
3. deterministic security logic
4. operational simplicity
5. maintainability
6. analyst usability

over:

- clever abstractions
- AI-generated complexity
- premature scaling
- excessive microservices
- unnecessary frameworks
- speculative architecture

Every implementation decision must support the SOC workflow first.

---

# SYSTEM PURPOSE

The platform is an enterprise-grade SOC Intelligence Platform.

Primary responsibilities:

- ingest security alerts,
- normalize and correlate events,
- enrich with IOC intelligence,
- assist analysts with explainable AI summaries,
- provide investigation workflows,
- maintain deterministic triage logic,
- stream real-time updates.

This is NOT:
- a generic SIEM,
- a no-code platform,
- an AI-first autonomous SOC,
- a plugin marketplace,
- a microservice experiment.

---

# CORE PRINCIPLES

## 1. AI IS NON-AUTHORITATIVE

AI may:
- summarize,
- explain,
- suggest hypotheses,
- propose MITRE mappings,
- recommend next steps.

AI may NOT:
- assign final severity,
- determine IOC verdicts,
- override analyst decisions,
- fabricate threat intelligence,
- generate fake attack chains.

All AI outputs must be visually and logically separated from deterministic evidence.

---

## 2. EXPLAINABILITY OVER MAGIC

Every:
- score,
- verdict,
- enrichment,
- correlation,
- recommendation

must be traceable and explainable.

No black-box security decisions.

---

## 3. SIMPLE > CLEVER

Prefer:
- direct code,
- readable flows,
- explicit logic,
- fewer abstractions.

Avoid:
- speculative frameworks,
- generic factories,
- plugin systems,
- event buses,
- unnecessary repositories.

---

## 4. SURGICAL MODIFICATIONS ONLY

When editing:
1. read the full file,
2. understand the architecture,
3. patch minimally,
4. preserve existing behavior.

Never rewrite entire modules unless explicitly instructed.

---

# MANDATORY READING ORDER

Before making changes, AI agents MUST read:

1. `/docs/knowledge.md`
2. `/docs/guardrails.md`
3. `/docs/architecture.md`
4. `/docs/backend-rules.md`
5. `/docs/frontend-rules.md`
6. `/docs/security-rules.md`
7. related ADR files

---

# STACK LOCK

Backend:
- Python 3.12
- FastAPI
- SQLAlchemy 2.0
- Pydantic v2
- Alembic
- Celery
- Redis
- PostgreSQL
- SQLite (dev only)

Frontend:
- Next.js 15
- React 19
- TypeScript 5.8
- Tailwind CSS v4

Legacy Frontend:
- React 18
- Vite 5

Infrastructure:
- Docker Compose
- Redis
- Celery Beat

No additional frameworks unless explicitly approved.

---

# FILE OWNERSHIP RULES

Never mix:
- Vite frontend syntax into Next.js,
- sync logic into async enrichment,
- AI reasoning into deterministic scoring.

Preserve architectural boundaries.

---

# IMPLEMENTATION PRIORITIES

Priority order:
1. stable ingestion
2. deterministic triage
3. investigation workflow
4. IOC explainability
5. analyst UX
6. performance
7. AI assistance

Never reverse this order.

---

# SUCCESS METRIC

The platform succeeds if:
- analysts can triage quickly,
- evidence is trustworthy,
- system behavior is predictable,
- debugging is simple,
- architecture remains maintainable.

Not by:
- number of features,
- AI complexity,
- architectural sophistication.