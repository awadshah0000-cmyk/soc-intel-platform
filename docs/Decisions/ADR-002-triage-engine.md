# ADR-002 — Deterministic Triage

Status: Accepted

## Context

SOC analysts require predictable scoring behavior.

## Decision

Triage scores derive from:
- IOC consensus,
- event severity,
- correlation count,
- recurrence,
- deterministic weighting.

AI output excluded from scoring.

## Consequences

Benefits:
- explainability,
- stable prioritization,
- auditability.