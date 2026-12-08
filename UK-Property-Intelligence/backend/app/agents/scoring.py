"""Agent 5 - Investment Scoring Agent (deterministic, explainable).

score = sum(weight_i * component_i) / 100, each component in 0..100.
confidence = sum(weight_i * confidence_i) / 100, with missing components at confidence 0.

Every component reports its input metric, the curve used, the points awarded and the data
status of its input, so the score can be audited line by line.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.core.config import get_settings
from app.core.errors import ValidationFailed
from app.domain.enums import Strategy

COMPONENTS = ("discount", "yield", "cash_flow", "location_demand", "risk", "capital_growth", "exit")


@lru_cache
def load_scoring_config(path: str | None = None) -> dict[str, Any]:
    p = Path(path) if path else get_settings().config_dir / "scoring.yaml"
    with p.open() as fh:
        return yaml.safe_load(fh)


def weights_for(strategy: Strategy, cfg: dict[str, Any], override: dict[str, float] | None = None) -> dict[str, float]:
    w = dict(cfg["weights"]["default"])
    w.update(cfg["weights"].get(strategy.value) or {})
    if override:
        unknown = set(override) - set(COMPONENTS)
        if unknown:
            raise ValidationFailed(f"Unknown scoring components: {sorted(unknown)}")
        w.update(override)
    total = sum(w.values())
    if total <= 0:
        raise ValidationFailed("Scoring weights must sum to a positive number")
    return {k: float(w.get(k, 0)) * 100 / total for k in COMPONENTS}  # normalise to 100


def curve(points: list[list[float]], x: float) -> float:
    pts = sorted(points)
    if x <= pts[0][0]:
        return float(pts[0][1])
    if x >= pts[-1][0]:
        return float(pts[-1][1])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:], strict=False):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return float(pts[-1][1])


@dataclass
class ComponentScore:
    component: str
    weight: float
    score: float | None  # None = missing input (scored as missing_component_score)
    points: float  # weight * effective score / 100
    confidence: float
    metric: str
    metric_value: Any
    explanation: str


@dataclass
class ScoringInputs:
    strategy: Strategy
    discount_pct: float | None
    valuation_confidence: float
    gross_yield_pct: float | None
    monthly_cash_flow: float | None
    pessimistic_monthly_cash_flow: float | None
    flip_roi_pct: float | None
    finance_confidence: float
    rental_evidence_count: int | None
    rent_confidence: float
    risk_score: float | None
    risk_coverage: float
    hpi_cagr_pct: float | None
    sales_last_12m: int | None
    synthetic: bool = False


@dataclass
class ScoreResult:
    strategy: Strategy
    investment_score: float
    confidence_score: float
    components: list[ComponentScore]
    caps_applied: list[str]
    weights: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["investment_score"] = round(self.investment_score, 1)
        d["confidence_score"] = round(self.confidence_score, 1)
        return d


class InvestmentScoringAgent:
    name = "investment_scoring_agent"

    def __init__(self, cfg: dict[str, Any] | None = None, weight_override: dict[str, float] | None = None) -> None:
        self.cfg = cfg or load_scoring_config()
        self.weight_override = weight_override

    def score(self, x: ScoringInputs) -> ScoreResult:
        c = self.cfg["curves"]
        w = weights_for(x.strategy, self.cfg, self.weight_override)
        miss = float(self.cfg.get("missing_component_score", 0))
        comps: list[ComponentScore] = []

        def add(name: str, metric: str, value: Any, curve_key: str | None, conf: float, expl: str,
                raw: float | None = None) -> None:
            if value is None and raw is None:
                s = None
                conf = 0.0
            else:
                s = raw if raw is not None else curve(c[curve_key], float(value))
            eff = s if s is not None else miss
            comps.append(ComponentScore(name, round(w[name], 2), None if s is None else round(s, 1),
                                        round(w[name] * eff / 100, 2), round(conf, 3), metric, value,
                                        expl if s is not None else f"MISSING: {expl}"))

        add("discount", "discount_pct", x.discount_pct, "discount_pct", x.valuation_confidence,
            "Asking price vs comparable-sales fair value (positive = below market).")
        if x.strategy == Strategy.FLIP:
            add("yield", "flip_roi_pct", x.flip_roi_pct, "flip_roi_pct", x.finance_confidence,
                "Flip return on cash invested (realistic scenario).")
        else:
            add("yield", "gross_yield_pct", x.gross_yield_pct, "gross_yield_pct",
                min(x.rent_confidence, x.finance_confidence), "Gross rental yield (realistic scenario).")
        add("cash_flow", "monthly_cash_flow", x.monthly_cash_flow, "monthly_cash_flow",
            min(x.rent_confidence, x.finance_confidence), "Monthly cash flow after all costs (realistic).")
        add("location_demand", "rental_evidence_count", x.rental_evidence_count, "rental_evidence",
            0.4 if x.rental_evidence_count is not None else 0.0,
            "Proxy: depth of rental evidence nearby (no direct demand data integrated).")
        add("risk", "risk_score", x.risk_score, None, x.risk_coverage,
            "Property risk checks; missing checks are penalised.", raw=x.risk_score)
        add("capital_growth", "hpi_5y_cagr_pct", x.hpi_cagr_pct, "hpi_cagr_pct",
            0.5 if x.hpi_cagr_pct is not None else 0.0,
            "Past 5-year house price growth for the area (not a forecast).")
        add("exit", "comparable_sales_last_12m", x.sales_last_12m, "sales_last_12m",
            0.5 if x.sales_last_12m is not None else 0.0, "Market liquidity: similar sales in the last 12 months.")

        total = sum(cs.points for cs in comps)
        conf = sum(w[cs.component] * cs.confidence for cs in comps) / 100 * 100
        caps: list[str] = []
        cap = self.cfg.get("pessimistic_negative_cash_flow_cap")
        if (cap is not None and x.strategy in (Strategy.BUY_TO_LET, Strategy.HMO, Strategy.BRR)
                and x.pessimistic_monthly_cash_flow is not None and x.pessimistic_monthly_cash_flow < 0
                and total > cap):
            caps.append(f"Capped at {cap}: pessimistic scenario has negative monthly cash flow.")
            total = float(cap)
        if x.synthetic:
            caps.append("Scored on SYNTHETIC data; not a real opportunity.")
        return ScoreResult(x.strategy, max(0.0, min(100.0, total)), max(0.0, min(100.0, conf)), comps, caps, w)
