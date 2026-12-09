# ADR-0003: Deterministic state machine for the trading pipeline

**Status:** Accepted (Phase 1)

## Options
1. LangGraph for the whole pipeline.
2. A hand-written deterministic state machine, with LLM calls inside some agents.

## Decision
Option 2. The 12-stage pipeline is fixed and auditable; graph-level
non-determinism adds risk with no benefit. LangGraph may be evaluated inside
individual LLM-backed agents (05, 13, 14, 25) where tool loops help.

## Consequences
- Each stage is a function `(state) -> state`, persisted after every step.
- Re-running a pipeline on the same snapshot gives the same deterministic
  outputs (LLM outputs are cached by input hash for replay).
