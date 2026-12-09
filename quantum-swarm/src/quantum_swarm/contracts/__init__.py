"""Machine-readable contracts for all agent communication."""

from .base import SCHEMA_VERSION, Contract
from .enums import *  # noqa: F401,F403
from .messages import (
    AgentEnvelope,
    AnalysisReport,
    BlindVerificationRequest,
    CostEstimate,
    DataIntegrityReport,
    Evidence,
    ExecutionReport,
    LearningProposal,
    ModelPrediction,
    OpportunityCandidate,
    OptimisationResult,
    PositionAction,
    RegimeClassification,
    RiskAssessment,
    SimulationReport,
    StrategySelection,
    TradeDecision,
    TradeProposal,
    VerificationResult,
)

ALL_PAYLOADS = (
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
)

__all__ = [
    "SCHEMA_VERSION",
    "Contract",
    "AgentEnvelope",
    "Evidence",
    "ALL_PAYLOADS",
    *[p.__name__ for p in ALL_PAYLOADS],
]
