# QUANTUM SWARM — Architecture (Phase 1)

Status: **Draft v0.1, Phase 1**. Nothing in this document trades real money.

## 1. Design principles

1. **Capital preservation first.** Cash is a valid position. The system never
   trades to hit a target or a quota.
2. **Deterministic core, probabilistic periphery.** Anything that can lose
   money (risk checks, sizing, order construction, kill switch) is plain,
   tested, deterministic Python. LLMs and ML models may *propose* and *explain*;
   they can never *approve*, *size* or *send* an order.
3. **The risk engine has absolute veto.** It runs last before execution, reads
   protected limits, and its REJECT/HALT cannot be overridden by any agent.
4. **Fail closed.** Missing data, stale prices, failed validation, broker
   errors or an integrity mismatch all mean *no new trades*. Exits remain
   allowed.
5. **Agreement is not evidence.** Confirmation counts only when it comes from
   independent information (different data source *and* different method).
6. **Everything is traceable.** Every decision links back to the evidence,
   the agents that produced it, the strategy version and the limit set in force.
7. **Cheap to run.** £1,000 of capital cannot carry large infrastructure or
   data bills (see §9). A modular monolith on one machine is the default.

## 2. System context

```
                ┌──────────────────────── QUANTUM SWARM (single process + scheduler) ───────────────────────┐
 Market data ──►│ data/      ingestion → validation → storage (SQLite)                                       │
 News/macro  ──►│ data/      sanitiser (strips instructions) → storage                                       │
                │                                                                                            │
                │ orchestration/   deterministic pipeline (12 stages, state machine)                         │
                │     ├── agents/  25 specialists (pure functions or sandboxed LLM calls, JSON in/out)        │
                │     ├── research/ml       (offline, promoted only via model registry)                     │
                │     └── research/quantum  (isolated, never imported by production path)                   │
                │                                                                                            │
                │ risk/      deterministic risk engine ── VETO ──┐                                           │
                │ execution/ order gateway (only accepts RiskApproved orders) ──► broker adapter ──► Broker  │
                │ audit/     append-only, hash-chained event log                                             │
                │ dashboard/ Streamlit, read-only by default; kill switch writes a HALT event               │
                └────────────────────────────────────────────────────────────────────────────────────────────┘
```

## 3. Layered module layout

| Layer | Package | Allowed to import | May touch broker? | May call LLM? |
|---|---|---|---|---|
| Contracts | `contracts/` | pydantic, stdlib | no | no |
| Config | `config/` | contracts | no | no |
| Storage | `storage/` | contracts | no | no |
| Data | `data/` | contracts, storage | no | no |
| Strategies | `strategies/` | contracts, numpy/pandas | no | no |
| Agents | `agents/` | contracts, strategies, data (read) | no | yes, sandboxed |
| Orchestration | `orchestration/` | everything above | no | via agents only |
| **Risk** | `risk/` | contracts, config | no | **never** |
| **Execution** | `execution/` | contracts, risk (type only) | **only layer that can** | **never** |
| Research | `research/` | anything | no | yes |
| Dashboard | `dashboard/` | storage (read), audit | no | no |

An import-boundary test (Phase 4) will fail the build if `risk/` or
`execution/` import anything LLM-related, or if production code imports
`research/quantum`.

## 4. The 25 agents

Agents are grouped into five departments. Each agent has a fixed ID, a
department, an output contract and a permission set (see
`src/quantum_swarm/agents/registry.py`, which is the source of truth).

| ID | Agent | Dept | Output contract | Kind |
|---|---|---|---|---|
| 01 | Global Market Scanner | MI | `OpportunityCandidate` | deterministic |
| 02 | Technical Analysis | MI | `AnalysisReport` | deterministic |
| 03 | Fundamental Analysis | MI | `AnalysisReport` | deterministic + LLM summary |
| 04 | Macroeconomic | MI | `AnalysisReport` | deterministic + LLM summary |
| 05 | News & Sentiment | MI | `AnalysisReport` | LLM (sanitised input) |
| 06 | Market Regime | MI | `RegimeClassification` | deterministic / ML |
| 07 | Statistical Analysis | QR | `AnalysisReport` | deterministic |
| 08 | Machine Learning | QR | `ModelPrediction` | ML (registry-pinned) |
| 09 | Quantum-Inspired Optimisation | QR | `OptimisationResult` | research only |
| 10 | Quantum Computing Research | QR | `OptimisationResult` | research only |
| 11 | Monte Carlo Simulation | QR | `SimulationReport` | deterministic |
| 12 | Strategy Selection | QR | `StrategySelection` | deterministic |
| 13 | Blind Trade Verification | IV | `VerificationResult` | deterministic + LLM |
| 14 | Adversarial Analysis | IV | `VerificationResult` | LLM + deterministic checks |
| 15 | Data Integrity | IV | `DataIntegrityReport` | deterministic |
| 16 | Statistical Validation | IV | `VerificationResult` | deterministic |
| 17 | Event Risk | IV | `VerificationResult` | deterministic + calendar |
| 18 | Position Risk | RM | `RiskAssessment` | **deterministic only** |
| 19 | Portfolio Risk | RM | `RiskAssessment` | **deterministic only** |
| 20 | Capital Protection | RM | `RiskAssessment` | **deterministic only** |
| 21 | Liquidity & Execution Cost | RM | `CostEstimate` | **deterministic only** |
| 22 | Chief Investment Officer | ME | `TradeDecision` | deterministic aggregation |
| 23 | Execution | ME | `ExecutionReport` | **deterministic only** |
| 24 | Position Management | ME | `PositionAction` | deterministic |
| 25 | Performance & Learning | ME | `LearningProposal` | deterministic + LLM |

MI = Market Intelligence, QR = Quantitative Research, IV = Independent
Verification, RM = Risk Management, ME = Management & Execution.

**Governance rules, enforced in code, not prompts:**

- No agent may approve a proposal it originated (`originating_agent` ≠ any
  approver; checked by the orchestrator and by a DB constraint).
- No agent has write access to `config/risk_limits.yaml`. Changes go through a
  `LimitChangeRequest` signed off by a human operator (two-step: propose, then
  approve by a different principal).
- Agent 25 produces `LearningProposal` objects only. Promotion needs validation,
  regression tests and explicit human approval (model/strategy registry).
- Agents 09 and 10 cannot emit anything the production pipeline consumes until a
  strategy/model with their output has been promoted through the registry.

## 5. Trade approval pipeline (data flow)

The orchestrator is a deterministic state machine. LangGraph was considered
and rejected for the trading path (see ADR-0003); it may be used inside
individual LLM agents later.

```
 Stage                        Agents             Produces                     Gate (fail → status)
 ───────────────────────────────────────────────────────────────────────────────────────────────────
 0  Pre-flight                15, 20             SystemHealth                 kill switch / stale data → HALT
 1  Discovery                 01                 OpportunityCandidate[]       none found → idle (cash)
 2  Regime                    06                 RegimeClassification         unknown regime → WATCH
 3  Analysis                  02,03,04,05,07     AnalysisReport[]             missing required report → REJECT
 4  Quant modelling           08,11,12           ModelPrediction, Simulation, no validated strategy for regime → REJECT
                                                 StrategySelection
    ── CIO drafts TradeProposal (status DRAFT) ──
 5  Blind verification        13                 VerificationResult           FAIL → REJECT
       (sees BlindVerificationRequest only: symbol, market, timestamp, data snapshot id;
        NOT direction, thesis, confidence or originating agent)
 6  Adversarial               14, 17             VerificationResult           blocking finding → REJECT
 7  Statistical validation    16                 VerificationResult           EV ≤ 0 after costs / uncalibrated → REJECT
 8  Risk assessment           21, 18, 19, 20     CostEstimate, RiskAssessment ANY veto → REJECT (absolute)
 9  Final decision            22                 TradeDecision                APPROVE / REJECT / WATCH
10  Execution                 23                 ExecutionReport              broker error → HALT new entries
11  Monitoring                24                 PositionAction               invalidation → EXIT / REDUCE
12  Post-trade review         25                 TradeReview, LearningProposal
```

Every stage writes its output to `agent_messages` and an event to the audit
log *before* the next stage runs, so a crash can resume or be investigated.

### 5.1 Independence accounting

Each `Evidence` item carries `data_sources` (e.g. `price:yahoo`,
`fundamentals:sec`) and `method_family` (e.g. `momentum`, `trend`,
`ml:gbm`). The CIO computes **independent confirmations** as the number of
distinct `(data_source_family, method_family)` clusters supporting the trade.
Two momentum indicators on the same price feed count as **one**. The minimum
required is a configurable protected limit (`min_independent_confirmations`,
default 2).

### 5.2 Risk engine (veto layer)

Pure function: `evaluate(proposal, portfolio_state, market_snapshot, limits) -> RiskDecision`.

Checks, in order, all of which must pass for a new entry:

1. Kill switch off and system not HALTED.
2. Data freshness (quote age ≤ `max_quote_age_seconds`), no unresolved integrity flags.
3. Daily / weekly / peak-to-trough drawdown below thresholds.
4. Open positions < `max_open_positions`.
5. Per-trade planned risk ≤ `risk_per_trade_pct` (hard ceiling 1%), **including
   a gap allowance**: planned loss = |entry − stop| × qty × `gap_multiplier` + costs.
6. Aggregate open risk + new risk ≤ `max_aggregate_open_risk_pct`.
7. Correlation cluster exposure ≤ limit.
8. Costs: round-trip cost ≤ `max_cost_to_risk_ratio` × planned risk, and the
   position clears broker minimum order size and notional.
9. Leverage: notional ≤ available cash (leverage disabled).
10. Prohibited patterns: no martingale sizing (size may not increase after a
    loss on the same instrument), no averaging down, no unvalidated grids.

Output is `APPROVED` with the *engine-computed* quantity (the proposal's size
is advisory only) or `VETOED` with reasons. The engine always recomputes size
itself.

## 6. Data model

See `src/quantum_swarm/storage/schema.sql` (authoritative). Summary:

| Table | Purpose |
|---|---|
| `instruments` | Symbol master: market, currency, tick size, min order, lot size, active/delisted dates (survivorship) |
| `price_bars` | OHLCV daily bars, `source`, `ingested_at`, `as_of` (point-in-time) |
| `quotes` | Latest bid/ask snapshots for cost and freshness checks |
| `news_items` | Sanitised headline/body, source, published_at, ingested_at, content hash |
| `macro_series` | Economic series with release time vs. reference period (avoids look-ahead) |
| `data_quality_flags` | Integrity issues per instrument/time range; unresolved flags block trading |
| `strategies` | Strategy registry: id, version, params hash, status (research/validated/active/retired) |
| `models` | ML/quantum model registry with artefact hash and validation report |
| `validation_runs` | Backtest / walk-forward / Monte Carlo results linked to strategy version |
| `pipeline_runs` | One row per orchestrator cycle |
| `agent_messages` | Every agent input/output envelope (JSON), schema version, hash |
| `trade_proposals` | Structured proposal (§3 of brief) with status |
| `verifications` | Per-stage verification results |
| `risk_decisions` | Risk engine output, limits hash in force |
| `trade_decisions` | Final decision |
| `orders` | Order intents, idempotency key (unique), broker ids, status |
| `fills` | Executions |
| `positions` | Open/closed positions with stop, target, invalidation |
| `equity_snapshots` | Equity, cash, drawdown over time |
| `trade_reviews` | Post-trade analysis, prediction error |
| `learning_proposals` | Proposed changes and their approval state |
| `limit_change_requests` | Risk-limit change requests with proposer/approver |
| `audit_log` | Append-only, hash-chained event log (triggers block UPDATE/DELETE) |
| `system_state` | Kill switch, HALT state, mode (backtest/paper/live) |

## 7. Agent communication

All messages use a common `AgentEnvelope` (see `contracts/envelope.py` and
`schemas/*.json`):

```json
{
  "message_id": "uuid",
  "schema_version": "1.0.0",
  "pipeline_run_id": "uuid",
  "correlation_id": "uuid (trade proposal or candidate id)",
  "sender": "A05",
  "stage": "ANALYSIS",
  "created_at": "2026-12-09T14:00:00Z",
  "data_snapshot_id": "sha256 of the inputs the agent saw",
  "payload_type": "AnalysisReport",
  "payload": { ... }
}
```

Rules: schemas are strict (`extra="forbid"`), timestamps are UTC and
timezone-aware, money is `Decimal`, probabilities are bounded [0, 1].
Any message that fails validation is dropped, logged, and the run for that
candidate is REJECTED (fail closed).

## 8. Security model (summary; detail in `SECURITY.md`)

- Broker credentials live only in the execution process environment / OS
  keyring, encrypted at rest (Fernet key outside the repo). Agents never
  receive them.
- Keys are trade-only, withdrawal disabled, IP-restricted where supported.
- Execution gateway accepts only `OrderIntent` objects that carry a valid
  `risk_decision_id` whose limits hash matches the live one, and an
  idempotency key not seen before.
- External text (news, filings) is treated as untrusted data: stripped of
  markup, length-limited, wrapped as quoted data in prompts, and LLM output is
  parsed into a strict schema. An LLM output can only ever lower conviction or
  add contradictory evidence to a deterministic pipeline; it cannot create
  an order.
- Risk limits file is hash-locked; the engine refuses to start on mismatch.
- Kill switch: dashboard button, CLI command and a file sentinel. Any of
  these sets HALT; only a human can clear it.

## 9. Cost and capital constraints (honest numbers)

With £1,000 and 0.5% risk per trade, the planned loss per trade is **£5**.
That has consequences the design must respect:

- **Costs dominate.** A £3 commission each way is £6 round trip, more than
  the whole risk budget. Brokers with zero or near-zero commission and tight
  spreads, plus fractional shares, are required. UK stamp duty (0.5% on most
  UK share purchases) makes short-holding UK single stocks expensive; ETFs
  and non-UK shares avoid it. The cost filter will reject many trades and
  that is correct behaviour.
- **Operating costs are a return drag.** £10/month of data or hosting is
  12% of capital per year. Phase 1–8 target **£0/month** (free data tiers, a
  local machine or the cheapest VPS). Paid data only once the account is large
  enough that cost < 1% of equity per year.
- **Statistical power is low.** With at most 3 positions and 2–30 day holds,
  the system may complete only ~30–80 trades a year. That is not enough to
  prove an edge quickly; validation must lean on long backtests and
  walk-forward tests across many instruments, and paper trading must run for
  months, not days.
- **Quantum hardware** time is not free and offers no proven advantage for
  3-asset allocation. Phase 10 uses local simulators only unless a free tier
  is available.

## 10. Regulatory notes (to confirm in Phase 7)

The operator is assumed to be UK-based. Items to check before broker
selection, not legal advice:

- FCA restricts retail crypto derivatives; spot crypto only.
- CFDs and spread bets are leveraged products; leverage is disabled anyway.
- Broker API availability for UK retail clients varies; Phase 7 includes a
  broker evaluation matrix (API, paper account, fractional shares, minimums,
  FX conversion fees, withdrawal-disabled keys).
- Tax: record-keeping in the audit log should support CGT reporting.

## 11. Architectural decisions

See `docs/adr/`. Current:

- ADR-0001 Modular monolith in Python
- ADR-0002 Deterministic risk engine with absolute veto
- ADR-0003 Deterministic state-machine orchestration (not LangGraph) for the trading path
- ADR-0004 SQLite first, PostgreSQL-compatible schema
- ADR-0005 Hash-locked risk limits with code-level hard ceilings
- ADR-0006 Quantum research isolated from production
- ADR-0007 Initial markets and broker shortlist
- ADR-0008 Run on own computer until Phase 11
