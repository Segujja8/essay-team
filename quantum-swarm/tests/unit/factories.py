"""Builders for valid contract objects. Tests override one field at a time."""
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from quantum_swarm.contracts import (
    Evidence, RiskAssessment, TradeDecision, TradeProposal, VerificationResult,
)
from quantum_swarm.contracts.enums import (
    Direction, FinalDecision, Market, Regime, RiskVerdict, Stage, VerificationOutcome, VolatilityRegime,
)

NOW = datetime(2026, 12, 9, 14, 0, tzinfo=timezone.utc)
HASH = "a" * 64


def evidence(**kw):
    base = dict(agent="A02", claim="Price above 50-day MA", supports=True,
                data_sources=("price:test",), method_family="trend", observed_at=NOW)
    return Evidence(**{**base, **kw})


def proposal(**kw):
    base = dict(
        symbol="SPY", market=Market.ETF, strategy_id="trend_follow", strategy_version="1.0.0",
        direction=Direction.LONG, current_price=Decimal("100"), entry_price=Decimal("100"),
        stop_loss=Decimal("95"), take_profit=Decimal("110"), position_size=Decimal("1"),
        holding_period_days=(5, 20), max_planned_loss=Decimal("5"), estimated_costs=Decimal("0.2"),
        expected_value_after_costs=Decimal("1.1"), probability=0.45, probability_uncertainty=0.08,
        risk_reward_ratio=2.0, supporting_evidence=(evidence(),),
        contradictory_evidence=(evidence(supports=False, claim="RSI overbought", method_family="mean_reversion"),),
        regime=Regime.BULL, volatility_regime=VolatilityRegime.NORMAL,
        invalidation_conditions=("Daily close below 95",), originating_agent="A12",
    )
    return TradeProposal(**{**base, **kw})


def verification(stage, outcome=VerificationOutcome.PASS, **kw):
    findings = ("contradiction found",) if outcome is VerificationOutcome.FAIL else ()
    base = dict(proposal_id=None, stage=stage, outcome=outcome, blocking_findings=findings)
    return VerificationResult(**{**base, **kw})


def risk(p, verdict=RiskVerdict.APPROVED, **kw):
    if verdict is RiskVerdict.APPROVED:
        base = dict(approved_quantity=Decimal("1"), checks={"drawdown": True, "size": True})
    else:
        base = dict(approved_quantity=Decimal("0"), checks={"drawdown": False}, veto_reasons=("drawdown limit",))
    base.update(proposal_id=p.trade_id, verdict=verdict, planned_loss=Decimal("5"),
                planned_loss_pct_equity=0.5, aggregate_open_risk_pct=0.5, limits_hash=HASH)
    return RiskAssessment(**{**base, **kw})


def decision(p=None, **kw):
    p = p or proposal()
    base = dict(
        proposal=p,
        blind_verification=verification(Stage.BLIND_VERIFICATION),
        adversarial=verification(Stage.ADVERSARIAL),
        statistical_validation=verification(Stage.STATISTICAL_VALIDATION),
        risk=risk(p), independent_confirmations=2, decision=FinalDecision.APPROVE, rationale="All gates passed",
    )
    return TradeDecision(**{**base, **kw})
