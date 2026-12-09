# ADR-0008: Run on the operator's own computer until Phase 11

**Status:** Accepted (2026-12-09, operator delegated the choice)

## Decision
Phases 2–10 run on the operator's own computer (£0/month). Swing trading
on daily bars needs one run a day after the market closes, so missing a day
is a small delay, not a failure, and the system catches up on the next run.

For Phase 11 (three-month forward test) and Phase 12 (live), move to a small
always-on Linux server (about £4–6/month) so runs never depend on a laptop
being switched on. That is ~6% of £1,000 a year, so it is only worth it once
the system is close to live; revisit if equity grows.

## Consequences
- Docker image keeps the move to a server simple.
- Scheduler must handle "missed run" safely: recompute from stored data,
  never fire stale signals.
