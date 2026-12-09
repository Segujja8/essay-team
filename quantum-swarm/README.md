# QUANTUM SWARM

A multi-agent swing-trading **research** platform: 25 specialist agents, a
deterministic risk engine with absolute veto, and isolated ML and quantum
research layers. Capital preservation comes first; holding cash is a valid
decision.

> **Status: Phase 1 of 12.** Architecture, contracts, database schema and
> protected risk limits only. It does not fetch data or trade. No results or
> profitability are claimed.

## Quick start

```bash
cd quantum-swarm
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
python -m quantum_swarm.config.limits_cli verify
```

## Layout

```
quantum-swarm/
├── config/            risk_limits.yaml (protected) + .lock (SHA-256)
├── docs/              ARCHITECTURE, AGENT_CONTRACTS, SECURITY, ROADMAP, PROJECT_STATE, adr/
├── schemas/           generated JSON Schemas for every agent message
├── scripts/           export_json_schemas.py
├── src/quantum_swarm/
│   ├── contracts/     Pydantic models: envelope + 17 payload types
│   ├── config/        protected limit loader, two-step change CLI
│   ├── agents/        registry of the 25 agents and their permissions
│   ├── storage/       SQLite schema, connection, hash-chained audit log
│   ├── audit/
│   ├── data/          Phase 2
│   ├── strategies/    Phase 3
│   ├── orchestration/ Phase 4
│   ├── risk/          Phase 5 (deterministic, no LLM imports)
│   ├── execution/     Phase 7 (only layer with broker access)
│   ├── dashboard/     Phase 8
│   └── research/      ml/ (Phase 9), quantum/ (Phase 10) — never imported by production
└── tests/unit/
```

Start with `docs/ARCHITECTURE.md`, then `docs/PROJECT_STATE.md`.

## Risk limits (initial, paper only)

0.5% planned risk per trade (1% absolute ceiling), 2% aggregate open risk,
2% daily / 4% weekly loss, 8% drawdown, max 3 positions, no leverage, no
martingale, no averaging down, no unvalidated grids. These can be made
tighter in config but never looser than the ceilings in code.

## Disclaimer

Research software. Not financial advice. Trading can lose money, including
more than a planned stop-loss amount when prices gap.
