# Operational Guardrails

## HARD CONSTRAINTS

### 1. DATABASE SAFETY

Never:
- write raw SQL strings,
- bypass ORM,
- execute direct SQL manually.

Always:
- use SQLAlchemy 2.0 ORM,
- generate Alembic migrations,
- preserve schema integrity.

---

### 2. API SAFETY

Never:
- silently change contracts,
- remove fields,
- rename enums,
- change routes without migration planning.

All API changes must be documented.

---

### 3. SECURITY LOGIC SAFETY

Never invent:
- CVEs,
- IOC verdicts,
- MITRE mappings,
- threat actor attribution,
- confidence scores.

If uncertain:
- return `unknown`,
- return `unverified`,
- require analyst review.

---

### 4. DEPENDENCY LOCKDOWN

Do not add:
- npm packages,
- pip packages,
- third-party SDKs

unless explicitly instructed.

---

### 5. FRONTEND ISOLATION

Never mix:
- Next.js code into Vite frontend,
- Vite syntax into Next.js App Router.

---

### 6. AUTHENTICATION

All routes must:
- validate JWT,
- pass RBAC checks,
- verify permissions.

Never trust frontend roles.

---

### 7. WEBSOCKET SECURITY

`/ws/alerts` must:
- authenticate clients,
- reject unauthorized users,
- never expose sensitive internal errors.

---

### 8. FAILURE HANDLING

Failed ingestion:
- must go to `dlq:ingestion`,
- must preserve payload,
- must preserve timestamps.

Never silently discard alerts.

---

### 9. LOGGING RULES

Never log:
- passwords,
- JWTs,
- secrets,
- API keys.

---

### 10. AI OUTPUT LABELING

AI-generated content must:
- be clearly labeled,
- be collapsible,
- never appear as authoritative evidence.