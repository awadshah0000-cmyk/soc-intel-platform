# ADR-001 — AI Is Non-Authoritative

Status: Accepted

## Context

LLMs hallucinate security conclusions and produce inconsistent SOC logic.

## Decision

AI may:
- summarize,
- explain,
- suggest.

AI may NOT:
- score alerts,
- determine verdicts,
- override analysts.

## Consequences

Benefits:
- deterministic triage,
- explainable workflows,
- analyst trust.

Tradeoff:
- AI appears less “powerful”.

This tradeoff is intentional.