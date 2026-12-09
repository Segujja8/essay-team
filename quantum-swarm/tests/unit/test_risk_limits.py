import shutil
from decimal import Decimal
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from quantum_swarm.config.risk_limits import (
    RiskLimits, RiskLimitsIntegrityError, file_sha256, load_risk_limits,
)

ROOT = Path(__file__).resolve().parents[2]
YAML = ROOT / "config" / "risk_limits.yaml"


@pytest.fixture
def cfg(tmp_path):
    y, l = tmp_path / "risk_limits.yaml", tmp_path / "risk_limits.lock"
    shutil.copy(YAML, y)
    l.write_text(file_sha256(y))
    return y, l


def _raw():
    return {k: (str(v) if isinstance(v, float) else v) for k, v in yaml.safe_load(YAML.read_text()).items()}


def test_committed_limits_load_and_match_brief():
    limits, digest = load_risk_limits(YAML)
    assert len(digest) == 64
    assert limits.starting_equity_gbp == Decimal("1000")
    assert limits.risk_per_trade_pct == Decimal("0.5")
    assert limits.max_risk_per_trade_pct == Decimal("1.0")
    assert limits.max_aggregate_open_risk_pct == Decimal("2.0")
    assert limits.max_daily_loss_pct == Decimal("2.0")
    assert limits.max_weekly_loss_pct == Decimal("4.0")
    assert limits.max_drawdown_pct == Decimal("8.0")
    assert limits.max_open_positions == 3
    assert limits.leverage_enabled is False


def test_tampered_file_refused(cfg):
    y, l = cfg
    y.write_text(y.read_text().replace('risk_per_trade_pct: "0.5"', 'risk_per_trade_pct: "0.9"'))
    with pytest.raises(RiskLimitsIntegrityError):
        load_risk_limits(y, l)


def test_missing_lock_refused(cfg):
    y, l = cfg
    l.unlink()
    with pytest.raises(RiskLimitsIntegrityError):
        load_risk_limits(y, l)


@pytest.mark.parametrize("field,value", [
    ("max_risk_per_trade_pct", "1.5"),
    ("max_aggregate_open_risk_pct", "3"),
    ("max_daily_loss_pct", "2.5"),
    ("max_drawdown_pct", "20"),
    ("max_open_positions", 10),
    ("leverage_enabled", True),
    ("prohibit_martingale", False),
    ("prohibit_averaging_down", False),
    ("gap_multiplier", "0.5"),
])
def test_cannot_exceed_hard_ceilings_even_with_valid_lock(cfg, field, value):
    y, l = cfg
    raw = _raw()
    raw[field] = value
    y.write_text(yaml.safe_dump(raw))
    l.write_text(file_sha256(y))  # attacker also updates the lock
    with pytest.raises(ValidationError):
        load_risk_limits(y, l)


def test_risk_per_trade_cannot_exceed_its_own_max():
    raw = _raw()
    raw["risk_per_trade_pct"] = "0.8"
    raw["max_risk_per_trade_pct"] = "0.6"
    with pytest.raises(ValidationError):
        RiskLimits.model_validate(raw)


def test_tighter_limits_allowed():
    raw = _raw()
    raw["risk_per_trade_pct"] = "0.25"
    raw["max_open_positions"] = 2
    assert RiskLimits.model_validate(raw).max_open_positions == 2


def test_limits_object_is_frozen():
    limits, _ = load_risk_limits(YAML)
    with pytest.raises(ValidationError):
        limits.max_open_positions = 5
