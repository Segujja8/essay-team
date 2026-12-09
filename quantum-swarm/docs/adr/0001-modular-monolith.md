# ADR-0001: Modular monolith in Python

**Status:** Accepted (Phase 1)

## Context
Swing trading with 2–30 day holds needs decisions a few times a day, not in
milliseconds. Capital is £1,000, so infrastructure cost must be close to zero.

## Decision
One Python 3.11+ package (`quantum_swarm`) with strict internal layers, run as
a single process plus a scheduler. FastAPI is added only where an internal
HTTP boundary helps (dashboard ↔ core, Phase 8). No message broker, no
microservices, no Kubernetes.

## Consequences
- Cheap, simple to test and debug.
- Layer boundaries must be enforced by tests (import-linter style), not by
  network separation.
- The execution gateway can be split into its own process later (Phase 12) so
  credentials live in a smaller blast radius.
