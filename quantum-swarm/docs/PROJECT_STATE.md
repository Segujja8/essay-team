# QUANTUM SWARM — Project State

_Last updated: 2026-12-09 · Current phase: **1 (complete, awaiting review)** · Mode: no trading of any kind_

## Completed

### Phase 1 — Requirements, architecture, repository structure
- Architecture document with layers, data flow, 12-stage pipeline, independence accounting, risk-engine check order, cost and regulatory constraints (`docs/ARCHITECTURE.md`).
- Eight ADRs (`docs/adr/`).
- Pydantic v2 contracts for all 17 payload types plus the envelope; JSON Schemas exported to `schemas/` (`docs/AGENT_CONTRACTS.md`).
- Agent registry for all 25 agents with permissions and governance validation.
- SQLite schema (25 tables) with DB-level guards: no self-approval, APPROVE needs risk approval, unique idempotency keys, active strategies need human approver, agents cannot change limits, append-only hash-chained audit log.
- Protected risk limits: YAML + SHA-256 lock + hard ceilings in code + two-step change CLI.
- Security and fail-safe design (`docs/SECURITY.md`).
- 72 automated tests, all passing.
- `scripts/demo.py` walkthrough of the safety rules.

## Outstanding (next: Phase 2)
- [ ] Choose free data sources for UCITS ETFs/ETCs, FX and macro series; record licence terms.
- [ ] Define the Tier 1 universe (~20–30 ETFs/ETCs).
- [ ] Data source adapter interface and first daily-bar adapter.
- [ ] Point-in-time `bars_as_of` query API.
- [ ] Data integrity checks (A15) writing `data_quality_flags`.
- [ ] News sanitiser + prompt-injection test corpus.
- [ ] Wire `limits_cli` steps into `limit_change_requests` and the audit log (planned for Phase 5).
- [ ] CI workflow (pytest, ruff, schema check, secret scan).

## Operator choices (delegated to the team, 2026-12-09)
1. **Markets:** LSE-listed UCITS ETFs/ETCs first (indices, sectors, bonds, commodities); then BTC/ETH spot; then US large-cap shares. FX used as data only, not traded (UK retail FX is leveraged). See ADR-0007.
2. **Brokers:** built-in paper simulator until Phase 11. Shortlist for Phase 7: Trading 212 and Interactive Brokers UK (ETFs/shares), Kraken (crypto). See ADR-0007.
3. **Limit changes:** solo-operator rule. Tighter-only changes apply immediately; any loosening needs a 24-hour cooling-off. Implemented in `limits_cli`.
4. **Hosting:** own computer until Phase 11, then a small always-on server (~£4–6/month). See ADR-0008.

## Decision log
| Date | Decision | Ref |
|---|---|---|
| 2026-12-09 | Modular monolith, Python 3.11+ | ADR-0001 |
| 2026-12-09 | Deterministic risk engine with absolute veto | ADR-0002 |
| 2026-12-09 | Deterministic state machine, not LangGraph, for trading path | ADR-0003 |
| 2026-12-09 | SQLite first, decimals as TEXT, Postgres-portable | ADR-0004 |
| 2026-12-09 | Hash-locked limits with code hard ceilings | ADR-0005 |
| 2026-12-09 | Quantum research isolated; no assumed advantage | ADR-0006 |
| 2026-12-09 | Markets: UCITS ETFs/ETCs first, FX data-only | ADR-0007 |
| 2026-12-09 | Own computer until Phase 11 | ADR-0008 |
| 2026-12-09 | Tighten-now / loosen-after-24h limit rule | ADR-0005 |
| 2026-12-09 | Project lives in `quantum-swarm/` inside the `essay-team` repo for now; can be moved to its own repo later with history | — |

## Known limitations (Phase 1)
- No market data, strategies, backtests or trading yet. No performance numbers exist and none are claimed.
- The hash lock protects against accidental and agent edits, not against a person with shell access to the host. Signing with a key held off-host is planned for Phase 12.
- `limits_cli` writes files only; database/audit records for limit changes arrive in Phase 5.
- Import-boundary tests are simple AST checks; they will be tightened as layers get code.
