# ADR-003 — Entity-Centric Investigation

Status: Accepted

## Context

Analysts investigate entities, not isolated alerts.

## Decision

The investigation system centers around:
- IPs,
- users,
- hostnames.

Entity pivoting preserves:
- context,
- breadcrumbs,
- historical relationships.

## Consequences

Benefits:
- faster investigations,
- reduced analyst fatigue,
- better incident continuity.