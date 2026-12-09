"""Agent output payloads and the common envelope.

Every inter-agent message is an ``AgentEnvelope`` whose ``payload`` is one of
the payload models below. The orchestrator rejects any envelope that fails
validation (fail closed).
"""

from __future__ import annotations

from typing import Annotated, Literal, Union
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from .base import (
    SCHEMA_VERSION,
    AgentId,
    Contract,
    Money,
    NonNegMoney,
    PositiveMoney,
    Probability,
    Sha256Hex,
    Symbol,
    UtcDatetime,
    utc_now,
)
from .enums import (
    Direction,
    FinalDecision,
    Market,
    Regime,
    RiskVerdict,
    Stage,
    VerificationOutcome,
    VolatilityRegime,
)

# --------------------------------------------------------------------------- #
# Evidence
# --------------------------------------------------------------------------- #


class Evidence(Contract):
    """One piece of evidence. ``data_sources`` and ``method_family`` drive
    independence accounting: two items sharing both count as one confirmation."""

    agent: AgentId
    claim: str = Field(min_length=3, max_length=1000)
    supports: bool  # True = supports the trade, False = contradicts it
    data_sources: tuple[str, ...] = Field(min_length=1)  # e.g. ("price:yahoo",)
    method_family: str = Field(min_length=2, max_length=64)  # e.g. "momentum", "ml:gbm"
    weight: Probability = 0.5
    observed_at: UtcDatetime


# --------------------------------------------------------------------------- #
# Payloads
# --------------------------------------------------------------------------- #


class OpportunityCandidate(Contract):
    payload_type: Literal["OpportunityCandidate"] = "OpportunityCandidate"
    candidate_id: UUID = Field(default_factory=uuid4)
    symbol: Symbol
    market: Market
    trigger: str = Field(max_length=200)
    last_price: PositiveMoney
    price_as_of: UtcDatetime


class RegimeClassification(Contract):
    payload_type: Literal["RegimeClassification"] = "RegimeClassification"
    scope: str = Field(max_length=64)  # "GLOBAL", a market, or a symbol
    trend_regime: Regime
    volatility_regime: VolatilityRegime
    probability: Probability
    model_id: str
    as_of: UtcDatetime


class AnalysisReport(Contract):
    payload_type: Literal["AnalysisReport"] = "AnalysisReport"
    symbol: Symbol
    analysis_kind: Literal["TECHNICAL", "FUNDAMENTAL", "MACRO", "SENTIMENT", "STATISTICAL"]
    summary: str = Field(max_length=2000)
    evidence: tuple[Evidence, ...] = ()
    data_complete: bool


class ModelPrediction(Contract):
    payload_type: Literal["ModelPrediction"] = "ModelPrediction"
    symbol: Symbol
    model_id: str
    model_version: str
    horizon_days: int = Field(ge=1, le=60)
    prob_up: Probability
    calibrated: bool
    calibration_error: Probability | None = None  # e.g. expected calibration error


class SimulationReport(Contract):
    payload_type: Literal["SimulationReport"] = "SimulationReport"
    subject: str
    n_paths: int = Field(ge=100)
    seed: int
    expected_return_pct: float
    var_95_pct: float
    cvar_95_pct: float
    prob_stop_hit: Probability
    max_drawdown_p95_pct: float


class StrategySelection(Contract):
    payload_type: Literal["StrategySelection"] = "StrategySelection"
    regime: Regime
    selected: tuple[str, ...]  # strategy_id@version, only VALIDATED/ACTIVE
    excluded_reasons: dict[str, str] = Field(default_factory=dict)


class OptimisationResult(Contract):
    payload_type: Literal["OptimisationResult"] = "OptimisationResult"
    method: str  # e.g. "classical:slsqp", "qubo:simulated_annealing", "qaoa:qiskit-aer"
    baseline_method: str
    objective_value: float
    baseline_objective_value: float
    runtime_seconds: float = Field(ge=0)
    weights: dict[str, float]
    research_only: Literal[True] = True


class DataIntegrityReport(Contract):
    payload_type: Literal["DataIntegrityReport"] = "DataIntegrityReport"
    symbol: Symbol | None
    passed: bool
    quote_age_seconds: float | None = Field(default=None, ge=0)
    issues: tuple[str, ...] = ()


class BlindVerificationRequest(Contract):
    """What Agent 13 is allowed to see. Deliberately has NO direction, thesis,
    confidence or originating agent: the information barrier is the schema."""

    payload_type: Literal["BlindVerificationRequest"] = "BlindVerificationRequest"
    request_id: UUID = Field(default_factory=uuid4)
    symbol: Symbol
    market: Market
    as_of: UtcDatetime
    data_snapshot_id: Sha256Hex


class VerificationResult(Contract):
    payload_type: Literal["VerificationResult"] = "VerificationResult"
    proposal_id: UUID | None  # None for blind verification (agent does not know it)
    request_id: UUID | None = None
    stage: Stage
    outcome: VerificationOutcome
    independent_direction: Direction | None = None  # blind verifier's own view
    blocking_findings: tuple[str, ...] = ()
    evidence: tuple[Evidence, ...] = ()

    @model_validator(mode="after")
    def _fail_needs_reason(self) -> "VerificationResult":
        if self.outcome is VerificationOutcome.FAIL and not self.blocking_findings:
            raise ValueError("a FAIL must list at least one blocking finding")
        return self


class CostEstimate(Contract):
    payload_type: Literal["CostEstimate"] = "CostEstimate"
    symbol: Symbol
    commission: NonNegMoney
    spread_cost: NonNegMoney
    slippage: NonNegMoney
    taxes: NonNegMoney  # e.g. UK stamp duty
    financing: NonNegMoney
    fx_conversion: NonNegMoney
    min_order_notional: NonNegMoney
    min_order_qty: NonNegMoney

    @property
    def round_trip_total(self) -> Money:
        return (
            self.commission + self.spread_cost + self.slippage
            + self.taxes + self.financing + self.fx_conversion
        )


class RiskAssessment(Contract):
    payload_type: Literal["RiskAssessment"] = "RiskAssessment"
    proposal_id: UUID
    verdict: RiskVerdict
    approved_quantity: NonNegMoney
    planned_loss: NonNegMoney  # includes gap allowance and costs
    planned_loss_pct_equity: float = Field(ge=0)
    aggregate_open_risk_pct: float = Field(ge=0)
    limits_hash: Sha256Hex
    checks: dict[str, bool]
    veto_reasons: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _consistency(self) -> "RiskAssessment":
        if self.verdict is RiskVerdict.VETOED:
            if not self.veto_reasons:
                raise ValueError("VETOED requires veto_reasons")
            if self.approved_quantity != 0:
                raise ValueError("VETOED must have approved_quantity 0")
        if self.verdict is RiskVerdict.APPROVED and not all(self.checks.values()):
            raise ValueError("APPROVED but a check failed")
        return self


class PositionAction(Contract):
    payload_type: Literal["PositionAction"] = "PositionAction"
    position_id: UUID
    action: Literal[FinalDecision.HOLD, FinalDecision.EXIT, FinalDecision.REDUCE]
    reason: str = Field(max_length=500)
    reduce_fraction: Probability | None = None


class ExecutionReport(Contract):
    payload_type: Literal["ExecutionReport"] = "ExecutionReport"
    order_id: UUID
    idempotency_key: Sha256Hex
    broker_order_id: str | None
    status: str
    filled_qty: NonNegMoney
    avg_fill_price: NonNegMoney | None
    fees: NonNegMoney
    error: str | None = None


class LearningProposal(Contract):
    payload_type: Literal["LearningProposal"] = "LearningProposal"
    proposal_id: UUID = Field(default_factory=uuid4)
    target: str  # strategy or model id@version
    change_summary: str = Field(max_length=2000)
    evidence_trade_ids: tuple[UUID, ...]
    auto_deploy: Literal[False] = False  # learning agents can never self-deploy


# --------------------------------------------------------------------------- #
# Trade proposal and decision (brief section 3)
# --------------------------------------------------------------------------- #


class TradeProposal(Contract):
    payload_type: Literal["TradeProposal"] = "TradeProposal"
    trade_id: UUID = Field(default_factory=uuid4)
    created_at: UtcDatetime = Field(default_factory=utc_now)
    symbol: Symbol
    market: Market
    strategy_id: str
    strategy_version: str
    direction: Direction
    current_price: PositiveMoney
    entry_price: PositiveMoney
    stop_loss: PositiveMoney
    take_profit: PositiveMoney
    position_size: NonNegMoney  # advisory; risk engine recomputes
    holding_period_days: tuple[int, int]
    max_planned_loss: NonNegMoney
    estimated_costs: NonNegMoney
    expected_value_after_costs: Money
    probability: Probability | None = None
    probability_uncertainty: Probability | None = None
    risk_reward_ratio: float = Field(gt=0)
    supporting_evidence: tuple[Evidence, ...]
    contradictory_evidence: tuple[Evidence, ...]
    regime: Regime
    volatility_regime: VolatilityRegime
    correlation_exposure: dict[str, float] = Field(default_factory=dict)
    invalidation_conditions: tuple[str, ...] = Field(min_length=1)
    originating_agent: AgentId

    @model_validator(mode="after")
    def _geometry(self) -> "TradeProposal":
        lo, hi = self.holding_period_days
        if not (2 <= lo <= hi <= 30):
            raise ValueError("holding period must be within 2–30 days")
        e, s, t = self.entry_price, self.stop_loss, self.take_profit
        if self.direction is Direction.LONG and not (s < e < t):
            raise ValueError("LONG requires stop < entry < take_profit")
        if self.direction is Direction.SHORT and not (t < e < s):
            raise ValueError("SHORT requires take_profit < entry < stop")
        return self


class TradeDecision(Contract):
    payload_type: Literal["TradeDecision"] = "TradeDecision"
    decision_id: UUID = Field(default_factory=uuid4)
    proposal: TradeProposal
    blind_verification: VerificationResult
    adversarial: VerificationResult
    statistical_validation: VerificationResult
    risk: RiskAssessment
    independent_confirmations: int = Field(ge=0)
    decision: FinalDecision
    rationale: str = Field(max_length=2000)
    decided_by: AgentId = "A22"

    @model_validator(mode="after")
    def _approval_rules(self) -> "TradeDecision":
        if self.decided_by == self.proposal.originating_agent:
            raise ValueError("an agent cannot decide on its own proposal")
        if self.decision is FinalDecision.APPROVE:
            if self.risk.verdict is not RiskVerdict.APPROVED:
                raise ValueError("cannot APPROVE: risk engine vetoed")
            if self.risk.proposal_id != self.proposal.trade_id:
                raise ValueError("risk assessment is for a different proposal")
            for v in (self.blind_verification, self.adversarial, self.statistical_validation):
                if v.outcome is not VerificationOutcome.PASS:
                    raise ValueError(f"cannot APPROVE: {v.stage.value} did not PASS")
            if self.proposal.expected_value_after_costs <= 0:
                raise ValueError("cannot APPROVE: expected value after costs is not positive")
        return self


Payload = Annotated[
    Union[
        OpportunityCandidate,
        RegimeClassification,
        AnalysisReport,
        ModelPrediction,
        SimulationReport,
        StrategySelection,
        OptimisationResult,
        DataIntegrityReport,
        BlindVerificationRequest,
        VerificationResult,
        CostEstimate,
        RiskAssessment,
        PositionAction,
        ExecutionReport,
        LearningProposal,
        TradeProposal,
        TradeDecision,
    ],
    Field(discriminator="payload_type"),
]


class AgentEnvelope(Contract):
    message_id: UUID = Field(default_factory=uuid4)
    schema_version: Literal["1.0.0"] = SCHEMA_VERSION
    pipeline_run_id: UUID
    correlation_id: UUID
    sender: AgentId
    stage: Stage
    created_at: UtcDatetime = Field(default_factory=utc_now)
    data_snapshot_id: Sha256Hex
    payload: Payload
