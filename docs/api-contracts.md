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

GET `/incidents` (primary, newer)
GET `/triage/queue` (alias, backward-compatible)

Purpose:
Return ranked incidents for analyst triage.

Must support:
- pagination
- filtering
- deterministic sorting

Notes:
- ``GET /triage/queue`` is maintained as an alias for backward
  compatibility with the original contract. Both routes resolve
  to the identical handler.
- The ``/incidents`` route is the canonical path.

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