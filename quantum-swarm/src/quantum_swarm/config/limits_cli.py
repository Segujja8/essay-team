"""Change control for risk limits.

    python -m quantum_swarm.config.limits_cli propose --by alice --reason "..."
    python -m quantum_swarm.config.limits_cli approve --by alice
    python -m quantum_swarm.config.limits_cli verify

Rules (solo-operator mode, chosen 2026-12-09):

* A change that only makes limits **tighter** can be approved straight away,
  by anyone, including the person who proposed it. Safety should never wait.
* A change that makes **any** limit looser needs either a different person, or
  the same person after a cooling-off period (default 24 hours).
* Nothing can go past the hard ceilings in ``risk_limits.py``.

The last approved file is kept in ``risk_limits.approved.yaml`` so changes can
be compared. If that snapshot is missing or does not match the lock, every
change is treated as loosening (fail closed).

Only humans run this. No agent process is given this entry point.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .risk_limits import file_sha256, load_risk_limits, loosened_fields, parse_limits_file

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MIN_WAIT_MINUTES = 24 * 60


@dataclass(frozen=True)
class Paths:
    yaml: Path
    lock: Path
    pending: Path
    approved: Path

    @classmethod
    def under(cls, config_dir: Path) -> "Paths":
        return cls(
            yaml=config_dir / "risk_limits.yaml",
            lock=config_dir / "risk_limits.lock",
            pending=config_dir / "risk_limits.pending.json",
            approved=config_dir / "risk_limits.approved.yaml",
        )


DEFAULT_PATHS = Paths.under(ROOT / "config")


def _loosened(paths: Paths) -> list[str]:
    new = parse_limits_file(paths.yaml)
    if not paths.approved.exists() or not paths.lock.exists():
        return ["<no approved snapshot>"]
    if file_sha256(paths.approved) != paths.lock.read_text().strip():
        return ["<approved snapshot does not match lock>"]
    return loosened_fields(parse_limits_file(paths.approved), new)


def propose(by: str, reason: str, paths: Paths = DEFAULT_PATHS,
            now: datetime | None = None) -> int:
    parse_limits_file(paths.yaml)  # must pass hard ceilings before it can even be proposed
    loosened = _loosened(paths)
    paths.pending.write_text(json.dumps({
        "sha256": file_sha256(paths.yaml),
        "proposed_by": by,
        "reason": reason,
        "proposed_at": (now or datetime.now(timezone.utc)).isoformat(),
        "loosened": loosened,
    }, indent=2))
    kind = f"LOOSENS {', '.join(loosened)}" if loosened else "tighten-only"
    print(f"Proposed {file_sha256(paths.yaml)[:12]}… by {by} ({kind}). Awaiting approval.")
    return 0


def approve(by: str, min_wait_minutes: int = DEFAULT_MIN_WAIT_MINUTES,
            paths: Paths = DEFAULT_PATHS, now: datetime | None = None) -> int:
    if not paths.pending.exists():
        print("No pending change.", file=sys.stderr)
        return 2
    pending = json.loads(paths.pending.read_text())
    if file_sha256(paths.yaml) != pending["sha256"]:
        print("File changed since proposal. Propose again.", file=sys.stderr)
        return 2
    parse_limits_file(paths.yaml)
    loosened = _loosened(paths)  # recompute; never trust the pending file's claim
    if loosened and by == pending["proposed_by"]:
        waited = ((now or datetime.now(timezone.utc))
                  - datetime.fromisoformat(pending["proposed_at"])).total_seconds() / 60
        if waited < min_wait_minutes:
            print(
                f"This change loosens {', '.join(loosened)}. Same person must wait "
                f"{min_wait_minutes} min after proposing (waited {waited:.0f}).",
                file=sys.stderr,
            )
            return 2
    paths.lock.write_text(pending["sha256"] + "\n")
    shutil.copyfile(paths.yaml, paths.approved)
    paths.pending.unlink()
    print(f"Approved by {by}. Lock updated.")
    return 0


def verify(paths: Paths = DEFAULT_PATHS) -> int:
    limits, digest = load_risk_limits(paths.yaml, paths.lock)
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
    pa.add_argument("--min-wait-minutes", type=int, default=DEFAULT_MIN_WAIT_MINUTES)
    sub.add_parser("verify")
    a = p.parse_args(argv)
    if a.cmd == "propose":
        return propose(a.by, a.reason)
    if a.cmd == "approve":
        return approve(a.by, a.min_wait_minutes)
    return verify()


if __name__ == "__main__":
    raise SystemExit(main())
