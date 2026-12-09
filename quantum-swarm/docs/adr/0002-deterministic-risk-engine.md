# ADR-0002: Deterministic risk engine with absolute veto

**Status:** Accepted (Phase 1)

## Decision
The risk engine is a pure function over (proposal, portfolio state, market
snapshot, limits). It uses `Decimal`, has no I/O, no randomness, no LLM, and
recomputes position size itself. A veto cannot be overridden by any agent,
including the CIO. Only a human can change limits, through the protected
change process (ADR-0005).

## Consequences
- 100% branch coverage target for `risk/`.
- Property-based tests (Hypothesis) in Phase 5 to prove that no input can
  produce a planned loss above the ceiling.
