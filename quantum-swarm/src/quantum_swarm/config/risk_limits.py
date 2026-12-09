"""Protected, deterministic risk-limit loading.

Two layers of protection (ADR-0005):

1. ``HARD_CEILINGS`` live in code. Config may only make limits tighter.
2. The YAML file is hash-locked. The loader refuses to return limits if the
   file's SHA-256 differs from the lock file.

Nothing in this module calls an LLM, the network or the broker.
"""

from __future__ import annotations

import hashlib
from decimal import Decimal
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

# Absolute ceilings for Phases 1–11. Changing these is a code change that
# needs review, tests and a new release; no config or agent can relax them.
HARD_CEILINGS: dict[str, Decimal | int | bool] = {
    "max_risk_per_trade_pct": Decimal("1.0"),
    "max_aggregate_open_risk_pct": Decimal("2.0"),
    "max_daily_loss_pct": Decimal("2.0"),
    "max_weekly_loss_pct": Decimal("4.0"),
    "max_drawdown_pct": Decimal("8.0"),
    "max_open_positions": 3,
    "max_gross_exposure_pct": Decimal("100"),
    "leverage_enabled": False,
}
MIN_GAP_MULTIPLIER = Decimal("1.0")


class RiskLimitsIntegrityError(RuntimeError):
    """Raised when the limits file does not match its lock. Fail closed."""


class RiskLimits(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: int = Field(ge=1)
    starting_equity_gbp: Decimal = Field(gt=0)
    risk_per_trade_pct: Decimal = Field(gt=0)
    max_risk_per_trade_pct: Decimal = Field(gt=0)
    max_aggregate_open_risk_pct: Decimal = Field(gt=0)
    max_daily_loss_pct: Decimal = Field(gt=0)
    max_weekly_loss_pct: Decimal = Field(gt=0)
    max_drawdown_pct: Decimal = Field(gt=0)
    max_open_positions: int = Field(ge=0)
    leverage_enabled: Literal[False]
    max_gross_exposure_pct: Decimal = Field(gt=0)
    gap_multiplier: Decimal
    max_cost_to_risk_ratio: Decimal = Field(gt=0, le=1)
    max_quote_age_seconds: int = Field(gt=0, le=3600)
    max_bar_age_hours: int = Field(gt=0, le=168)
    max_correlated_cluster_positions: int = Field(ge=1)
    correlation_cluster_threshold: Decimal = Field(gt=0, le=1)
    min_independent_confirmations: int = Field(ge=1)
    min_reward_to_risk: Decimal = Field(gt=0)
    prohibit_martingale: Literal[True]
    prohibit_averaging_down: Literal[True]
    prohibit_unvalidated_grid: Literal[True]

    @model_validator(mode="after")
    def _within_ceilings(self) -> "RiskLimits":
        errors: list[str] = []
        for name, ceiling in HARD_CEILINGS.items():
            value = getattr(self, name)
            if isinstance(ceiling, bool):
                if value != ceiling:
                    errors.append(f"{name} must be {ceiling}")
            elif value > ceiling:
                errors.append(f"{name}={value} exceeds hard ceiling {ceiling}")
        if self.risk_per_trade_pct > self.max_risk_per_trade_pct:
            errors.append("risk_per_trade_pct exceeds max_risk_per_trade_pct")
        if self.max_daily_loss_pct > self.max_weekly_loss_pct:
            errors.append("daily loss limit exceeds weekly loss limit")
        if self.max_weekly_loss_pct > self.max_drawdown_pct:
            errors.append("weekly loss limit exceeds drawdown limit")
        if self.gap_multiplier < MIN_GAP_MULTIPLIER:
            errors.append("gap_multiplier must be >= 1.0")
        if errors:
            raise ValueError("; ".join(errors))
        return self


# Direction in which each field becomes SAFER. Any field not listed here
# (e.g. starting_equity_gbp) counts as loosening whenever it changes.
_LOWER_IS_TIGHTER = frozenset({
    "risk_per_trade_pct", "max_risk_per_trade_pct", "max_aggregate_open_risk_pct",
    "max_daily_loss_pct", "max_weekly_loss_pct", "max_drawdown_pct", "max_open_positions",
    "max_gross_exposure_pct", "max_cost_to_risk_ratio", "max_quote_age_seconds",
    "max_bar_age_hours", "max_correlated_cluster_positions", "correlation_cluster_threshold",
})
_HIGHER_IS_TIGHTER = frozenset({"gap_multiplier", "min_independent_confirmations", "min_reward_to_risk"})
_IGNORED = frozenset({"version"})


def loosened_fields(old: RiskLimits, new: RiskLimits) -> list[str]:
    """Fields where ``new`` is riskier than ``old``. Empty list = tighten-only change."""
    out: list[str] = []
    for name in RiskLimits.model_fields:
        a, b = getattr(old, name), getattr(new, name)
        if name in _IGNORED or a == b:
            continue
        if name in _LOWER_IS_TIGHTER and b < a:
            continue
        if name in _HIGHER_IS_TIGHTER and b > a:
            continue
        out.append(name)
    return out


def parse_limits_file(path: Path) -> RiskLimits:
    raw = yaml.safe_load(path.read_text())
    return RiskLimits.model_validate({k: (str(v) if isinstance(v, float) else v) for k, v in raw.items()})


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_risk_limits(
    yaml_path: Path, lock_path: Path | None = None
) -> tuple[RiskLimits, str]:
    """Load and verify limits. Returns ``(limits, sha256)``.

    Raises ``RiskLimitsIntegrityError`` if the lock is missing or differs, and
    ``pydantic.ValidationError`` if any value breaks a ceiling.
    """
    lock_path = lock_path or yaml_path.with_suffix(".lock")
    if not lock_path.exists():
        raise RiskLimitsIntegrityError(f"lock file missing: {lock_path}")
    expected = lock_path.read_text().strip()
    actual = file_sha256(yaml_path)
    if actual != expected:
        raise RiskLimitsIntegrityError(
            "risk limits file has been modified without approval "
            f"(expected {expected[:12]}…, got {actual[:12]}…)"
        )
    raw = yaml.safe_load(yaml_path.read_text())
    # YAML may parse numbers as float; route through str so Decimal is exact.
    cleaned = {k: (str(v) if isinstance(v, float) else v) for k, v in raw.items()}
    return RiskLimits.model_validate(cleaned), actual
