"""Two-person change control for risk limits.

    python -m quantum_swarm.config.limits_cli propose --by alice --reason "..."
    python -m quantum_swarm.config.limits_cli approve --by bob
    python -m quantum_swarm.config.limits_cli verify

``propose`` records the hash of the edited YAML in a pending file.
``approve`` requires a different principal, re-validates the file against the
hard ceilings, and only then writes the lock. Both steps are meant to be run
by humans; no agent process is given this entry point. Phase 5 adds audit-log
and database records for each step.

For a solo operator, the "second person" can be the same human acting after a
cooling-off period; that is enforced with ``--min-wait-minutes``.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .risk_limits import RiskLimits, file_sha256, load_risk_limits

import yaml

ROOT = Path(__file__).resolve().parents[3]
YAML_PATH = ROOT / "config" / "risk_limits.yaml"
LOCK_PATH = ROOT / "config" / "risk_limits.lock"
PENDING_PATH = ROOT / "config" / "risk_limits.pending.json"


def _validate_only(path: Path) -> None:
    raw = yaml.safe_load(path.read_text())
    RiskLimits.model_validate({k: (str(v) if isinstance(v, float) else v) for k, v in raw.items()})


def propose(by: str, reason: str) -> int:
    _validate_only(YAML_PATH)
    PENDING_PATH.write_text(json.dumps({
        "sha256": file_sha256(YAML_PATH),
        "proposed_by": by,
        "reason": reason,
        "proposed_at": datetime.now(timezone.utc).isoformat(),
    }, indent=2))
    print(f"Proposed {file_sha256(YAML_PATH)[:12]}… by {by}. Awaiting approval.")
    return 0


def approve(by: str, min_wait_minutes: int) -> int:
    if not PENDING_PATH.exists():
        print("No pending change.", file=sys.stderr)
        return 2
    pending = json.loads(PENDING_PATH.read_text())
    if file_sha256(YAML_PATH) != pending["sha256"]:
        print("File changed since proposal. Propose again.", file=sys.stderr)
        return 2
    proposed_at = datetime.fromisoformat(pending["proposed_at"])
    waited = (datetime.now(timezone.utc) - proposed_at).total_seconds() / 60
    if by == pending["proposed_by"] and waited < min_wait_minutes:
        print(
            f"Same principal must wait {min_wait_minutes} min (waited {waited:.0f}).",
            file=sys.stderr,
        )
        return 2
    _validate_only(YAML_PATH)
    LOCK_PATH.write_text(pending["sha256"] + "\n")
    PENDING_PATH.unlink()
    print(f"Approved by {by}. Lock updated.")
    return 0


def verify() -> int:
    limits, digest = load_risk_limits(YAML_PATH, LOCK_PATH)
    print(f"OK {digest[:12]}… risk/trade {limits.risk_per_trade_pct}%")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="limits_cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    pp = sub.add_parser("propose")
    pp.add_argument("--by", required=True)
    pp.add_argument("--reason", required=True)
    pa = sub.add_parser("approve")
    pa.add_argument("--by", required=True)
    pa.add_argument("--min-wait-minutes", type=int, default=1440)
    sub.add_parser("verify")
    a = p.parse_args(argv)
    if a.cmd == "propose":
        return propose(a.by, a.reason)
    if a.cmd == "approve":
        return approve(a.by, a.min_wait_minutes)
    return verify()


if __name__ == "__main__":
    raise SystemExit(main())
