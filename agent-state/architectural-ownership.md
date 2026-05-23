
---

# `agent-state/architectural-ownership.md`

```md
# ARCHITECTURAL OWNERSHIP

## Backend Agent
Owns:
- API
- DB
- Celery
- Redis
- SIEM connectors
- Correlation engine

## Frontend Agent
Owns:
- UI
- Dashboard
- Charts
- WebSocket rendering
- UX

## Security Agent
Owns:
- RBAC
- JWT
- Threat validation
- Route protection
- Secret handling

## Reviewer Agent
Owns:
- Architecture validation
- Dependency validation
- Diff review
- Guardrail enforcement

## Manager Agent
Owns:
- Task coordination
- Progress tracking
- Memory updates
- Workflow management