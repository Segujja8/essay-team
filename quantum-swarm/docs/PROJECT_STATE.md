# QUANTUM SWARM — Project State

_Last updated: 2026-12-09 · Current phase: **1 (complete, awaiting review)** · Mode: no trading of any kind_

## Completed

### Phase 1 — Requirements, architecture, repository structure
- Architecture document with layers, data flow, 12-stage pipeline, independence accounting, risk-engine check order, cost and regulatory constraints (`docs/ARCHITECTURE.md`).
- Six ADRs (`docs/adr/`).
- Pydantic v2 contracts for all 17 payload types plus the envelope; JSON Schemas exported to `schemas/` (`docs/AGENT_CONTRACTS.md`).
- Agent registry for all 25 agents with permissions and governance validation.
- SQLite schema (25 tables) with DB-level guards: no self-approval, APPROVE needs risk approval, unique idempotency keys, active strategies need human approver, agents cannot change limits, append-only hash-chained audit log.
- Protected risk limits: YAML + SHA-256 lock + hard ceilings in code + two-step change CLI.
- Security and fail-safe design (`docs/SECURITY.md`).
- 65 automated tests, all passing.

## Outstanding (next: Phase 2)
- [ ] Choose free data sources per market; record licence terms.
- [ ] Data source adapter interface and first daily-bar adapter.
- [ ] Point-in-time `bars_as_of` query API.
- [ ] Data integrity checks (A15) writing `data_quality_flags`.
- [ ] News sanitiser + prompt-injection test corpus.
- [ ] Wire `limits_cli` steps into `limit_change_requests` and the audit log (planned for Phase 5).
- [ ] CI workflow (pytest, ruff, schema check, secret scan).

## Open questions for the operator
1. Which markets matter most first? Suggested order for £1,000: US/global ETFs and large-cap shares (fractional, no stamp duty) → major FX pairs → spot crypto → commodity ETFs.
2. Which brokers do you already hold accounts with? (Affects Phase 7 evaluation.)
3. Are you happy with a solo-operator approval rule (same person may approve a limit change after a 24-hour cooling-off period)?
4. Where will it run: your own computer, or a small VPS?

## Decision log
| Date | Decision | Ref |
|---|---|---|
| 2026-12-09 | Modular monolith, Python 3.11+ | ADR-0001 |
| 2026-12-09 | Deterministic risk engine with absolute veto | ADR-0002 |
| 2026-12-09 | Deterministic state machine, not LangGraph, for trading path | ADR-0003 |
| 2026-12-09 | SQLite first, decimals as TEXT, Postgres-portable | ADR-0004 |
| 2026-12-09 | Hash-locked limits with code hard ceilings | ADR-0005 |
| 2026-12-09 | Quantum research isolated; no assumed advantage | ADR-0006 |
| 2026-12-09 | Project lives in `quantum-swarm/` inside the `essay-team` repo for now; can be moved to its own repo later with history | — |

## Known limitations (Phase 1)
- No market data, strategies, backtests or trading yet. No performance numbers exist and none are claimed.
- The hash lock protects against accidental and agent edits, not against a person with shell access to the host. Signing with a key held off-host is planned for Phase 12.
- `limits_cli` writes files only; database/audit records for limit changes arrive in Phase 5.
- Import-boundary tests are simple AST checks; they will be tightened as layers get code.
