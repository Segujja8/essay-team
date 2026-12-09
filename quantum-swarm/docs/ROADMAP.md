# QUANTUM SWARM — Development Plan

Each phase ends with a gate. A phase is "done" only when its acceptance
criteria pass in CI and the result is recorded in `PROJECT_STATE.md`.
Nothing touches real money before Phase 12, and Phase 12 needs explicit
written approval from the operator.

Cost column = expected **monthly** running cost at that phase, in GBP.
Target is £0 until the account is large enough that costs stay under 1% of
equity per year (see ARCHITECTURE §9).

| Phase | Goal | Key deliverables | Acceptance gate | Running cost |
|---|---|---|---|---|
| 1 | Requirements & architecture | Architecture, ADRs, contracts, DB schema, agent registry, protected limits, tests | 65+ tests green; schemas exported; registry governance check passes | £0 |
| 2 | Market data ingestion & storage | Instrument master, daily bar ingestion (free source), quote snapshots, point-in-time storage, data-quality checks (gaps, spikes, stale, split mismatch), news sanitiser | Re-ingest is idempotent; injected bad bars are flagged BLOCK; stale data test HALTs; sanitiser strips prompt-injection test corpus | £0 (free APIs) |
| 3 | Classical strategy engine | Indicator library, 10 strategy families as pure functions emitting signals with evidence metadata, cost model per market | Each strategy deterministic and unit-tested on synthetic series with known answers; no future data access (guard test) | £0 |
| 4 | Agent orchestration | 12-stage state machine, agent base class, persistence after each stage, LLM sandbox (schema-parsed output, input sanitised, cached by hash), CIO aggregation with independence accounting | Replay of a stored run reproduces identical decisions; malformed agent output → REJECT; correlated evidence counted once | £0–£3 (LLM calls in testing; cached) |
| 5 | Verification & risk engine | Agents 13–21 logic, deterministic risk engine, kill switch, HALT handling | Property tests: no input yields planned loss > ceiling; every veto path covered; kill switch blocks entries but allows exits | £0 |
| 6 | Backtesting & validation | Event-driven backtester, walk-forward, Monte Carlo, sensitivity, crash scenarios (2008, 2020, 2022), full metrics report, regime breakdown, deflated Sharpe / multiple-testing correction | Look-ahead and survivorship guard tests; a strategy is VALIDATED only if out-of-sample net-of-cost metrics beat benchmark with stated confidence | £0 |
| 7 | Broker-independent paper trading | Broker interface, paper broker simulator, broker evaluation matrix (UK availability, API, fractional, costs, withdrawal-disabled keys), credential vault, reconciliation, idempotent orders | Simulated broker failures (timeouts, partial fills, rejects, disconnects) never produce duplicate or unreconciled orders | £0 |
| 8 | Dashboard & monitoring | Streamlit dashboard (all panels in brief §11), alerts, health checks, emergency controls | Every displayed decision links to its evidence chain; kill switch works from the UI; read-only by default | £0 (local) – £5 (small VPS) |
| 9 | ML research | Feature store (point-in-time), GBM/RF/ensembles, regime classifier, anomaly detection, calibration (isotonic/Platt), model registry | Purged & embargoed CV; calibration reported; model promoted only if it improves validated strategy OOS after costs | £0 |
| 10 | Quantum research | QUBO formulation of selection/allocation, simulated annealing, QAOA on simulators, PennyLane experiments, benchmark harness vs classical | Benchmarks on identical data/objectives; results reported honestly including "no advantage" | £0 (simulators) |
| 11 | Forward testing & failure drills | ≥ 3 months paper trading, chaos drills (data outage, broker outage, clock skew, DB corruption), audit review | Paper results within expected range of backtest; all drills fail safe; no unexplained discrepancies | £0–£5 |
| 12 | Controlled live deployment | Live adapter, reduced limits (e.g. 0.25% risk), daily reconciliation, staged capital, rollback plan | Written operator approval; live/paper divergence monitored; automatic HALT on breach | £0–£10 + trading costs |

## Order of work inside Phase 2 (next)

1. Choose free data sources per market and record their licence terms.
2. `data/sources/` adapter interface + one adapter (daily bars).
3. Instrument master with delisted names kept.
4. Point-in-time query API: `bars_as_of(instrument, as_of)` never returns
   data ingested after `as_of`.
5. Data quality agent (A15) checks and `data_quality_flags` writes.
6. News sanitiser and a prompt-injection test corpus.

## Things deliberately left out

- High-frequency or intraday strategies (not the brief, and costs kill them at £1,000).
- Leverage, options, CFDs, spread bets (disabled by hard ceiling).
- Distributed infrastructure, message queues, Kubernetes.
- Paid data feeds until equity justifies them.
