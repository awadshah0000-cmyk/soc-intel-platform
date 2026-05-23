# Security Rules

## SECURITY FIRST

Correctness > convenience.

---

# AUTHORIZATION

All protected routes require:
- JWT validation,
- RBAC enforcement,
- permission checks.

---

# INPUT VALIDATION

All inputs:
- validated via Pydantic,
- sanitized,
- type-safe.

Never trust frontend input.

---

# SECRET MANAGEMENT

Secrets must:
- live in environment variables,
- never appear in code,
- never appear in logs.

---

# IOC VERIFICATION

IOC verdicts must originate from:
- VirusTotal,
- AbuseIPDB,
- OTX,
- URLScan,
- deterministic consensus logic.

Never fabricate intelligence.

---

# AI SAFETY

AI output:
- labeled,
- non-authoritative,
- isolated from scoring.

---

# AUDITABILITY

All analyst actions:
- immutable,
- timestamped,
- attributable.

No silent modifications.

---

# FAILURE SAFETY

Failures must:
- fail closed,
- preserve evidence,
- preserve ingestion payloads.

Never silently recover from security failures.