# Database Rules

## DATABASES

Production:
- PostgreSQL 16

Development:
- SQLite WAL mode

---

# REQUIRED TABLES

Core:
- alerts
- enriched_alerts
- incidents
- incident_summaries
- entities
- alert_entity_map
- decisions
- feedback_rules
- ioc_results

---

# MIGRATION RULES

Every schema change:
- requires Alembic migration,
- requires downgrade support,
- must preserve existing data.

---

# ENTITY RULES

Entities must:
- deduplicate correctly,
- preserve timestamps,
- support historical queries.

---

# DECISION RULES

Decisions:
- immutable,
- append-only,
- timestamped.

No update/delete.

---

# INDEXING RULES

Required:
- created_at indexes
- severity indexes
- entity lookup indexes
- foreign key indexes

Avoid table scans.