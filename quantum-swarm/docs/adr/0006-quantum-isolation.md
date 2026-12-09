# ADR-0006: Quantum research isolated from production

**Status:** Accepted (Phase 1)

## Decision
`research/quantum` is never imported by production modules (enforced by test).
Every quantum or quantum-inspired method is benchmarked against a classical
baseline (e.g. exhaustive search or mean-variance via SciPy for small
universes; simulated annealing for QUBOs) on identical data, objective and
constraints, measuring solution quality, out-of-sample performance, runtime,
cost and stability across seeds. No quantum advantage is assumed. A method
is eligible for promotion only if it beats the classical baseline out of
sample with statistical significance and acceptable cost.

## Note
For a universe of 3 open positions, the allocation problem is tiny and
classical solvers are exact and instant. Quantum work here is research value,
not expected production value, at this capital size.
