-- QUANTUM SWARM storage schema v1 (SQLite; PostgreSQL-portable types)
-- Conventions: UUIDs and money as TEXT (exact decimals), timestamps as
-- ISO-8601 UTC TEXT, JSON as TEXT. Every table records when we learnt a fact
-- (ingested_at) separately from when it was true (as_of) to prevent
-- look-ahead bias in backtests.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- ---------------------------------------------------------------- reference
CREATE TABLE IF NOT EXISTS instruments (
    instrument_id   TEXT PRIMARY KEY,                 -- e.g. "EQUITY:AAPL"
    symbol          TEXT NOT NULL,
    market          TEXT NOT NULL CHECK (market IN ('EQUITY','ETF','INDEX','FOREX','CRYPTO','COMMODITY')),
    exchange        TEXT,
    currency        TEXT NOT NULL,
    tick_size       TEXT,
    lot_size        TEXT,
    min_order_qty   TEXT,
    min_notional    TEXT,
    fractional_ok   INTEGER NOT NULL DEFAULT 0,
    listed_from     TEXT,
    delisted_at     TEXT,                             -- kept, never deleted (survivorship)
    metadata_json   TEXT NOT NULL DEFAULT '{}'
);

-- ---------------------------------------------------------------- market data
CREATE TABLE IF NOT EXISTS price_bars (
    instrument_id TEXT NOT NULL REFERENCES instruments(instrument_id),
    timeframe     TEXT NOT NULL DEFAULT '1d',
    bar_time      TEXT NOT NULL,                      -- bar close time, UTC
    open TEXT NOT NULL, high TEXT NOT NULL, low TEXT NOT NULL, close TEXT NOT NULL,
    adj_close     TEXT,
    volume        TEXT,
    source        TEXT NOT NULL,
    ingested_at   TEXT NOT NULL,
    PRIMARY KEY (instrument_id, timeframe, bar_time, source)
);

CREATE TABLE IF NOT EXISTS quotes (
    instrument_id TEXT NOT NULL REFERENCES instruments(instrument_id),
    quote_time    TEXT NOT NULL,
    bid TEXT, ask TEXT, last TEXT,
    source        TEXT NOT NULL,
    ingested_at   TEXT NOT NULL,
    PRIMARY KEY (instrument_id, quote_time, source)
);

CREATE TABLE IF NOT EXISTS news_items (
    news_id        TEXT PRIMARY KEY,
    content_sha256 TEXT NOT NULL UNIQUE,
    source         TEXT NOT NULL,
    published_at   TEXT NOT NULL,
    ingested_at    TEXT NOT NULL,
    symbols_json   TEXT NOT NULL DEFAULT '[]',
    headline       TEXT NOT NULL,                     -- sanitised
    body           TEXT,                              -- sanitised, length-limited
    injection_flag INTEGER NOT NULL DEFAULT 0         -- sanitiser found instruction-like text
);

CREATE TABLE IF NOT EXISTS macro_series (
    series_id      TEXT NOT NULL,
    reference_date TEXT NOT NULL,                     -- period the value describes
    released_at    TEXT NOT NULL,                     -- when it became public
    value          TEXT NOT NULL,
    vintage        INTEGER NOT NULL DEFAULT 0,        -- revisions
    source         TEXT NOT NULL,
    PRIMARY KEY (series_id, reference_date, vintage)
);

CREATE TABLE IF NOT EXISTS data_quality_flags (
    flag_id       TEXT PRIMARY KEY,
    instrument_id TEXT,
    detected_at   TEXT NOT NULL,
    detected_by   TEXT NOT NULL,                      -- agent id
    severity      TEXT NOT NULL CHECK (severity IN ('INFO','WARN','BLOCK')),
    description   TEXT NOT NULL,
    resolved_at   TEXT,
    resolved_by   TEXT
);
CREATE INDEX IF NOT EXISTS ix_dq_open ON data_quality_flags(resolved_at, severity);

-- ---------------------------------------------------------------- registries
CREATE TABLE IF NOT EXISTS strategies (
    strategy_id   TEXT NOT NULL,
    version       TEXT NOT NULL,
    family        TEXT NOT NULL,                      -- trend, momentum, breakout, ...
    params_json   TEXT NOT NULL,
    params_sha256 TEXT NOT NULL,
    code_git_sha  TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('RESEARCH','VALIDATED','ACTIVE','SUSPENDED','RETIRED')),
    regimes_json  TEXT NOT NULL DEFAULT '[]',
    created_at    TEXT NOT NULL,
    approved_by   TEXT,                               -- human principal, required for ACTIVE
    approved_at   TEXT,
    PRIMARY KEY (strategy_id, version),
    CHECK (status != 'ACTIVE' OR approved_by IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS models (
    model_id        TEXT NOT NULL,
    version         TEXT NOT NULL,
    kind            TEXT NOT NULL,                    -- gbm, rf, regime_hmm, qubo, qaoa, ...
    artefact_sha256 TEXT NOT NULL,
    train_start TEXT, train_end TEXT, test_start TEXT, test_end TEXT,
    status          TEXT NOT NULL CHECK (status IN ('RESEARCH','VALIDATED','ACTIVE','SUSPENDED','RETIRED')),
    research_only   INTEGER NOT NULL DEFAULT 1,
    approved_by     TEXT,
    created_at      TEXT NOT NULL,
    PRIMARY KEY (model_id, version),
    CHECK (status != 'ACTIVE' OR (approved_by IS NOT NULL AND research_only = 0))
);

CREATE TABLE IF NOT EXISTS validation_runs (
    run_id         TEXT PRIMARY KEY,
    subject_kind   TEXT NOT NULL CHECK (subject_kind IN ('STRATEGY','MODEL')),
    subject_id     TEXT NOT NULL,
    subject_version TEXT NOT NULL,
    method         TEXT NOT NULL,                     -- backtest, walk_forward, monte_carlo, sensitivity, crash_sim
    data_start TEXT NOT NULL, data_end TEXT NOT NULL,
    in_sample      INTEGER NOT NULL,
    metrics_json   TEXT NOT NULL,                     -- sharpe, sortino, maxdd, pf, expectancy, ...
    cost_model_json TEXT NOT NULL,
    seed           INTEGER,
    started_at     TEXT NOT NULL,
    finished_at    TEXT,
    passed         INTEGER
);

-- ---------------------------------------------------------------- pipeline
CREATE TABLE IF NOT EXISTS pipeline_runs (
    pipeline_run_id TEXT PRIMARY KEY,
    mode            TEXT NOT NULL CHECK (mode IN ('BACKTEST','PAPER','LIVE')),
    started_at      TEXT NOT NULL,
    finished_at     TEXT,
    status          TEXT NOT NULL,
    limits_sha256   TEXT NOT NULL,
    code_git_sha    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_messages (
    message_id      TEXT PRIMARY KEY,
    pipeline_run_id TEXT NOT NULL REFERENCES pipeline_runs(pipeline_run_id),
    correlation_id  TEXT NOT NULL,
    sender          TEXT NOT NULL,
    stage           TEXT NOT NULL,
    payload_type    TEXT NOT NULL,
    schema_version  TEXT NOT NULL,
    data_snapshot_id TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    envelope_json   TEXT NOT NULL,
    envelope_sha256 TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_msg_corr ON agent_messages(correlation_id, stage);

CREATE TABLE IF NOT EXISTS trade_proposals (
    trade_id         TEXT PRIMARY KEY,
    pipeline_run_id  TEXT NOT NULL REFERENCES pipeline_runs(pipeline_run_id),
    instrument_id    TEXT NOT NULL REFERENCES instruments(instrument_id),
    strategy_id      TEXT NOT NULL,
    strategy_version TEXT NOT NULL,
    direction        TEXT NOT NULL CHECK (direction IN ('LONG','SHORT')),
    originating_agent TEXT NOT NULL,
    status           TEXT NOT NULL,                   -- DRAFT, IN_REVIEW, DECIDED
    proposal_json    TEXT NOT NULL,
    created_at       TEXT NOT NULL,
    FOREIGN KEY (strategy_id, strategy_version) REFERENCES strategies(strategy_id, version)
);

CREATE TABLE IF NOT EXISTS verifications (
    verification_id TEXT PRIMARY KEY,
    trade_id        TEXT REFERENCES trade_proposals(trade_id),   -- NULL until blind result is linked
    blind_request_id TEXT,
    stage           TEXT NOT NULL,
    agent           TEXT NOT NULL,
    outcome         TEXT NOT NULL CHECK (outcome IN ('PASS','FAIL','INCONCLUSIVE')),
    result_json     TEXT NOT NULL,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS risk_decisions (
    risk_decision_id TEXT PRIMARY KEY,
    trade_id         TEXT NOT NULL REFERENCES trade_proposals(trade_id),
    verdict          TEXT NOT NULL CHECK (verdict IN ('APPROVED','VETOED')),
    approved_quantity TEXT NOT NULL,
    planned_loss     TEXT NOT NULL,
    limits_sha256    TEXT NOT NULL,
    checks_json      TEXT NOT NULL,
    veto_reasons_json TEXT NOT NULL DEFAULT '[]',
    created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trade_decisions (
    decision_id      TEXT PRIMARY KEY,
    trade_id         TEXT NOT NULL UNIQUE REFERENCES trade_proposals(trade_id),
    risk_decision_id TEXT NOT NULL REFERENCES risk_decisions(risk_decision_id),
    decision         TEXT NOT NULL CHECK (decision IN ('APPROVE','REJECT','WATCH','HOLD','EXIT','REDUCE','HALT')),
    decided_by       TEXT NOT NULL,
    independent_confirmations INTEGER NOT NULL,
    decision_json    TEXT NOT NULL,
    created_at       TEXT NOT NULL
);

-- An agent may never decide on its own proposal (defence in depth).
CREATE TRIGGER IF NOT EXISTS trg_no_self_approval
BEFORE INSERT ON trade_decisions
WHEN NEW.decided_by = (SELECT originating_agent FROM trade_proposals WHERE trade_id = NEW.trade_id)
BEGIN
    SELECT RAISE(ABORT, 'self-approval is prohibited');
END;

-- APPROVE requires an APPROVED risk decision for the same trade.
CREATE TRIGGER IF NOT EXISTS trg_approve_needs_risk
BEFORE INSERT ON trade_decisions
WHEN NEW.decision = 'APPROVE' AND NOT EXISTS (
    SELECT 1 FROM risk_decisions r
    WHERE r.risk_decision_id = NEW.risk_decision_id
      AND r.trade_id = NEW.trade_id AND r.verdict = 'APPROVED')
BEGIN
    SELECT RAISE(ABORT, 'APPROVE requires risk engine approval');
END;

-- ---------------------------------------------------------------- execution
CREATE TABLE IF NOT EXISTS orders (
    order_id         TEXT PRIMARY KEY,
    idempotency_key  TEXT NOT NULL UNIQUE,            -- duplicate-order prevention
    decision_id      TEXT REFERENCES trade_decisions(decision_id),
    position_id      TEXT,
    instrument_id    TEXT NOT NULL REFERENCES instruments(instrument_id),
    side             TEXT NOT NULL CHECK (side IN ('BUY','SELL')),
    order_type       TEXT NOT NULL,
    quantity         TEXT NOT NULL,
    limit_price      TEXT,
    stop_price       TEXT,
    broker           TEXT NOT NULL,
    broker_order_id  TEXT,
    status           TEXT NOT NULL,
    mode             TEXT NOT NULL CHECK (mode IN ('BACKTEST','PAPER','LIVE')),
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    CHECK (decision_id IS NOT NULL OR position_id IS NOT NULL)  -- entries need a decision; exits need a position
);

CREATE TABLE IF NOT EXISTS fills (
    fill_id       TEXT PRIMARY KEY,
    order_id      TEXT NOT NULL REFERENCES orders(order_id),
    broker_fill_id TEXT,
    quantity      TEXT NOT NULL,
    price         TEXT NOT NULL,
    fees          TEXT NOT NULL,
    filled_at     TEXT NOT NULL,
    UNIQUE (order_id, broker_fill_id)
);

CREATE TABLE IF NOT EXISTS positions (
    position_id    TEXT PRIMARY KEY,
    trade_id       TEXT NOT NULL REFERENCES trade_proposals(trade_id),
    instrument_id  TEXT NOT NULL REFERENCES instruments(instrument_id),
    direction      TEXT NOT NULL,
    quantity       TEXT NOT NULL,
    avg_entry      TEXT NOT NULL,
    stop_loss      TEXT NOT NULL,
    take_profit    TEXT NOT NULL,
    invalidation_json TEXT NOT NULL,
    opened_at      TEXT NOT NULL,
    closed_at      TEXT,
    realised_pnl   TEXT,
    status         TEXT NOT NULL CHECK (status IN ('OPEN','CLOSED'))
);

CREATE TABLE IF NOT EXISTS equity_snapshots (
    snapshot_at    TEXT PRIMARY KEY,
    equity         TEXT NOT NULL,
    cash           TEXT NOT NULL,
    unrealised_pnl TEXT NOT NULL,
    realised_pnl_today TEXT NOT NULL,
    peak_equity    TEXT NOT NULL,
    drawdown_pct   TEXT NOT NULL,
    mode           TEXT NOT NULL
);

-- ---------------------------------------------------------------- learning
CREATE TABLE IF NOT EXISTS trade_reviews (
    review_id      TEXT PRIMARY KEY,
    trade_id       TEXT NOT NULL REFERENCES trade_proposals(trade_id),
    outcome        TEXT NOT NULL,                     -- WIN, LOSS, SCRATCH, NOT_TAKEN
    predicted_prob TEXT,
    realised_r     TEXT,
    prediction_error TEXT,
    failure_reasons_json TEXT NOT NULL DEFAULT '[]',
    regime_at_entry TEXT,
    review_json    TEXT NOT NULL,
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS learning_proposals (
    proposal_id    TEXT PRIMARY KEY,
    target         TEXT NOT NULL,
    summary        TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('PROPOSED','VALIDATING','REJECTED','APPROVED','DEPLOYED')),
    validation_run_id TEXT REFERENCES validation_runs(run_id),
    approved_by    TEXT,
    created_at     TEXT NOT NULL,
    CHECK (status NOT IN ('APPROVED','DEPLOYED') OR (approved_by IS NOT NULL AND validation_run_id IS NOT NULL))
);

-- ---------------------------------------------------------------- governance
CREATE TABLE IF NOT EXISTS limit_change_requests (
    request_id     TEXT PRIMARY KEY,
    new_sha256     TEXT NOT NULL,
    diff_text      TEXT NOT NULL,
    reason         TEXT NOT NULL,
    proposed_by    TEXT NOT NULL,
    proposed_at    TEXT NOT NULL,
    approved_by    TEXT,
    approved_at    TEXT,
    status         TEXT NOT NULL CHECK (status IN ('PENDING','APPROVED','REJECTED')),
    CHECK (proposed_by NOT GLOB 'A[0-9][0-9]'),               -- agents cannot propose limit changes
    CHECK (approved_by IS NULL OR approved_by NOT GLOB 'A[0-9][0-9]')
);

CREATE TABLE IF NOT EXISTS system_state (
    id             INTEGER PRIMARY KEY CHECK (id = 1),
    mode           TEXT NOT NULL CHECK (mode IN ('BACKTEST','PAPER','LIVE')),
    halted         INTEGER NOT NULL DEFAULT 0,
    halt_reason    TEXT,
    halted_at      TEXT,
    kill_switch    INTEGER NOT NULL DEFAULT 0,
    updated_at     TEXT NOT NULL
);

-- Append-only audit log. Each row stores the hash of the previous row so
-- any tampering breaks the chain.
CREATE TABLE IF NOT EXISTS audit_log (
    seq            INTEGER PRIMARY KEY AUTOINCREMENT,
    event_time     TEXT NOT NULL,
    actor          TEXT NOT NULL,                     -- agent id, 'system' or human principal
    event_type     TEXT NOT NULL,
    subject_id     TEXT,
    payload_json   TEXT NOT NULL,
    prev_hash      TEXT NOT NULL,
    row_hash       TEXT NOT NULL UNIQUE
);

CREATE TRIGGER IF NOT EXISTS trg_audit_no_update
BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;

CREATE TRIGGER IF NOT EXISTS trg_audit_no_delete
BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;
