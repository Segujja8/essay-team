"""Phase 1 walkthrough: shows the safety rules working. No data, no trading.

    python scripts/demo.py
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from pydantic import ValidationError  # noqa: E402

from quantum_swarm.agents.registry import AGENTS, validate_registry  # noqa: E402
from quantum_swarm.config.risk_limits import RiskLimitsIntegrityError, load_risk_limits  # noqa: E402
from quantum_swarm.contracts.enums import RiskVerdict  # noqa: E402
from quantum_swarm.storage.db import append_audit, connect, init_db, verify_audit_chain  # noqa: E402
from tests.unit.factories import decision, proposal, risk  # noqa: E402


def step(title: str) -> None:
    print(f"\n=== {title} ===")


def blocked(label: str, fn) -> None:
    try:
        fn()
        print(f"  [!!] {label}: NOT blocked (this would be a bug)")
    except (ValidationError, RiskLimitsIntegrityError) as e:
        first = e.errors()[0]["msg"] if isinstance(e, ValidationError) else str(e)
        print(f"  [OK] {label}: blocked -> {first[:90]}")


step("1. Risk limits load and pass the integrity check")
limits, digest = load_risk_limits(ROOT / "config" / "risk_limits.yaml")
print(f"  fingerprint {digest[:16]}...")
print(f"  risk per trade {limits.risk_per_trade_pct}% (= £{limits.starting_equity_gbp * limits.risk_per_trade_pct / 100})")
print(f"  max positions {limits.max_open_positions}, leverage {limits.leverage_enabled}")

step("2. Someone edits the limits file without approval")
with tempfile.TemporaryDirectory() as d:
    y = Path(d) / "risk_limits.yaml"
    shutil.copy(ROOT / "config" / "risk_limits.yaml", y)
    shutil.copy(ROOT / "config" / "risk_limits.lock", Path(d) / "risk_limits.lock")
    y.write_text(y.read_text().replace('risk_per_trade_pct: "0.5"', 'risk_per_trade_pct: "0.9"'))
    blocked("tampered limits file", lambda: load_risk_limits(y))

step("3. The 25 agents and their governance rules")
print(f"  {len(AGENTS)} agents registered, violations: {validate_registry() or 'none'}")

step("4. A trade that passes every gate")
d = decision()
print(f"  {d.proposal.symbol} {d.proposal.direction.value} entry {d.proposal.entry_price} "
      f"stop {d.proposal.stop_loss} target {d.proposal.take_profit} -> {d.decision.value}")

step("5. Trades the system refuses to approve")
p = proposal()
blocked("approve after risk veto", lambda: decision(p, risk=risk(p, verdict=RiskVerdict.VETOED)))
blocked("agent approving its own idea", lambda: decision(proposal(originating_agent="A22")))
blocked("negative expected value", lambda: decision(proposal(expected_value_after_costs=-1)))
blocked("stop-loss above entry on a long", lambda: proposal(stop_loss=105))
blocked("1-day hold (not swing)", lambda: proposal(holding_period_days=(1, 1)))

step("6. Tamper-evident audit log")
conn = connect()
init_db(conn)
for i in range(3):
    append_audit(conn, "system", "DEMO", {"event": i})
print(f"  chain intact: {verify_audit_chain(conn)[0]}")
conn.execute("DROP TRIGGER trg_audit_no_update")
conn.execute("UPDATE audit_log SET payload_json='{\"event\":99}' WHERE seq=2")
ok, bad = verify_audit_chain(conn)
print(f"  after secretly editing row 2: intact={ok}, first bad row={bad}")

print("\nDemo finished. No data was fetched and no orders were placed.")
