# API Contracts

Base prefix:
`/api/routes/`

---

# CONTRACT RULES

Never:
- remove response fields,
- silently rename properties,
- change enums without migration planning.

---

# TRIAGE QUEUE

GET `/triage/queue`

Purpose:
Return ranked alerts.

Must support:
- pagination
- filtering
- deterministic sorting

---

# INVESTIGATION

GET `/investigation/{id}`

Must return:
- alert
- enrichment
- timeline
- entities
- decisions

Single-call endpoint only.

---

# ENTITY PROFILE

GET `/entities/{value}`

Must support:
- pivoting
- historical context
- incident linkage

---

# DECISIONS

POST `/investigation/{id}/action`

Actions:
- escalate
- dismiss
- investigate

Decisions are immutable.