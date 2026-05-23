# Frontend Rules

## NEXT.JS IS PRIMARY

Primary frontend:
- Next.js 15
- App Router
- TypeScript strict mode

Legacy Vite frontend exists only for compatibility.

---

# UI PRINCIPLES

UI must be:
- fast,
- clean,
- analyst-focused,
- low-noise.

Avoid:
- flashy animations,
- dashboard clutter,
- unnecessary charts.

---

# INVESTIGATION FLOW

Analyst should:
1. identify severity,
2. understand evidence,
3. make a decision,

within 30 seconds.

---

# STATE MANAGEMENT

Prefer:
- local state,
- server-driven data,
- lightweight context.

Avoid:
- Redux,
- overengineered global stores.

---

# COMPONENT RULES

Components should:
- do one thing,
- stay small,
- remain composable.

Never generate giant monolithic pages.

---

# API RULES

Frontend must:
- consume typed contracts,
- handle failures gracefully,
- avoid waterfall requests.

Investigation data should load via single endpoint.