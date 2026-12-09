import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from quantum_swarm.config.limits_cli import Paths, approve, propose
from quantum_swarm.config.risk_limits import file_sha256, load_risk_limits

ROOT = Path(__file__).resolve().parents[2]
T0 = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def paths(tmp_path):
    p = Paths.under(tmp_path)
    shutil.copy(ROOT / "config" / "risk_limits.yaml", p.yaml)
    shutil.copy(ROOT / "config" / "risk_limits.yaml", p.approved)
    p.lock.write_text(file_sha256(p.yaml))
    return p


def _edit(p, old, new):
    p.yaml.write_text(p.yaml.read_text().replace(old, new))


def test_committed_snapshot_matches_lock():
    assert file_sha256(ROOT / "config" / "risk_limits.approved.yaml") == \
        (ROOT / "config" / "risk_limits.lock").read_text().strip()


def test_tighten_only_change_is_approved_immediately_by_same_person(paths):
    _edit(paths, 'risk_per_trade_pct: "0.5"', 'risk_per_trade_pct: "0.25"')
    assert propose("me", "be safer", paths, now=T0) == 0
    assert approve("me", paths=paths, now=T0) == 0
    limits, _ = load_risk_limits(paths.yaml, paths.lock)
    assert str(limits.risk_per_trade_pct) == "0.25"


def test_loosening_by_same_person_needs_cooling_off(paths):
    _edit(paths, "max_open_positions: 3", "max_open_positions: 2")
    propose("me", "tighten", paths, now=T0)
    approve("me", paths=paths, now=T0)
    _edit(paths, "max_open_positions: 2", "max_open_positions: 3")  # loosen back
    propose("me", "loosen", paths, now=T0)
    assert approve("me", paths=paths, now=T0 + timedelta(hours=23)) == 2
    assert approve("me", paths=paths, now=T0 + timedelta(hours=24, minutes=1)) == 0


def test_loosening_by_different_person_is_immediate(paths):
    _edit(paths, 'gap_multiplier: "1.5"', 'gap_multiplier: "1.2"')
    propose("alice", "loosen", paths, now=T0)
    assert approve("bob", paths=paths, now=T0) == 0


def test_mixed_change_counts_as_loosening(paths):
    _edit(paths, 'risk_per_trade_pct: "0.5"', 'risk_per_trade_pct: "0.25"')
    _edit(paths, "min_independent_confirmations: 2", "min_independent_confirmations: 1")
    propose("me", "mixed", paths, now=T0)
    assert approve("me", paths=paths, now=T0) == 2


def test_missing_snapshot_fails_closed(paths):
    paths.approved.unlink()
    _edit(paths, 'risk_per_trade_pct: "0.5"', 'risk_per_trade_pct: "0.25"')
    propose("me", "tighten", paths, now=T0)
    assert approve("me", paths=paths, now=T0) == 2


def test_edit_after_proposal_rejected(paths):
    _edit(paths, 'risk_per_trade_pct: "0.5"', 'risk_per_trade_pct: "0.25"')
    propose("me", "tighten", paths, now=T0)
    _edit(paths, 'risk_per_trade_pct: "0.25"', 'risk_per_trade_pct: "0.9"')
    assert approve("me", paths=paths, now=T0) == 2
