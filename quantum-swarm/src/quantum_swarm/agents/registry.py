"""Source of truth for the 25 agents: identity, department, outputs, permissions.

Permissions are enforced by the orchestrator (Phase 4) and checked by tests.
An agent's prompt can never grant it a permission that is not listed here.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from ..contracts.enums import Department as D


class Permission(str, Enum):
    READ_MARKET_DATA = "READ_MARKET_DATA"
    READ_NEWS = "READ_NEWS"
    READ_PORTFOLIO = "READ_PORTFOLIO"
    CALL_LLM = "CALL_LLM"
    PROPOSE_TRADE = "PROPOSE_TRADE"
    VERIFY = "VERIFY"
    RISK_VETO = "RISK_VETO"
    DECIDE = "DECIDE"
    SUBMIT_ORDER = "SUBMIT_ORDER"
    MANAGE_POSITION = "MANAGE_POSITION"
    PROPOSE_CHANGE = "PROPOSE_CHANGE"
    RESEARCH_ONLY = "RESEARCH_ONLY"


# Permissions that no agent may ever hold. Changes to limits, deployment of
# strategies/models, and clearing a HALT are human-only actions.
FORBIDDEN_FOR_ALL_AGENTS = frozenset({"MODIFY_RISK_LIMITS", "DEPLOY_MODEL", "CLEAR_HALT"})

# Permissions that must never be combined with CALL_LLM.
LLM_INCOMPATIBLE = frozenset({Permission.RISK_VETO, Permission.SUBMIT_ORDER})

P = Permission


@dataclass(frozen=True)
class AgentSpec:
    agent_id: str
    name: str
    department: D
    outputs: tuple[str, ...]
    permissions: frozenset[Permission]
    deterministic_only: bool


def _a(aid, name, dept, outputs, perms, det=False):
    return AgentSpec(aid, name, dept, tuple(outputs), frozenset(perms), det)


AGENTS: dict[str, AgentSpec] = {s.agent_id: s for s in [
    # Market Intelligence
    _a("A01", "Global Market Scanner", D.MARKET_INTELLIGENCE, ["OpportunityCandidate"], [P.READ_MARKET_DATA], True),
    _a("A02", "Technical Analysis Specialist", D.MARKET_INTELLIGENCE, ["AnalysisReport"], [P.READ_MARKET_DATA], True),
    _a("A03", "Fundamental Analysis Specialist", D.MARKET_INTELLIGENCE, ["AnalysisReport"], [P.READ_MARKET_DATA, P.CALL_LLM]),
    _a("A04", "Macroeconomic Specialist", D.MARKET_INTELLIGENCE, ["AnalysisReport"], [P.READ_MARKET_DATA, P.CALL_LLM]),
    _a("A05", "News and Sentiment Specialist", D.MARKET_INTELLIGENCE, ["AnalysisReport"], [P.READ_NEWS, P.CALL_LLM]),
    _a("A06", "Market Regime Specialist", D.MARKET_INTELLIGENCE, ["RegimeClassification"], [P.READ_MARKET_DATA], True),
    # Quantitative Research
    _a("A07", "Statistical Analysis Specialist", D.QUANT_RESEARCH, ["AnalysisReport"], [P.READ_MARKET_DATA], True),
    _a("A08", "Machine Learning Specialist", D.QUANT_RESEARCH, ["ModelPrediction"], [P.READ_MARKET_DATA], True),
    _a("A09", "Quantum-Inspired Optimisation Specialist", D.QUANT_RESEARCH, ["OptimisationResult"], [P.READ_MARKET_DATA, P.RESEARCH_ONLY], True),
    _a("A10", "Quantum Computing Research Specialist", D.QUANT_RESEARCH, ["OptimisationResult"], [P.READ_MARKET_DATA, P.RESEARCH_ONLY], True),
    _a("A11", "Monte Carlo Simulation Specialist", D.QUANT_RESEARCH, ["SimulationReport"], [P.READ_MARKET_DATA, P.READ_PORTFOLIO], True),
    _a("A12", "Strategy Selection Specialist", D.QUANT_RESEARCH, ["StrategySelection"], [P.READ_MARKET_DATA, P.PROPOSE_TRADE], True),
    # Independent Verification
    _a("A13", "Blind Trade Verification Specialist", D.INDEPENDENT_VERIFICATION, ["VerificationResult"], [P.READ_MARKET_DATA, P.CALL_LLM, P.VERIFY]),
    _a("A14", "Adversarial Analysis Specialist", D.INDEPENDENT_VERIFICATION, ["VerificationResult"], [P.READ_MARKET_DATA, P.READ_NEWS, P.CALL_LLM, P.VERIFY]),
    _a("A15", "Data Integrity Specialist", D.INDEPENDENT_VERIFICATION, ["DataIntegrityReport"], [P.READ_MARKET_DATA, P.READ_NEWS, P.VERIFY], True),
    _a("A16", "Statistical Validation Specialist", D.INDEPENDENT_VERIFICATION, ["VerificationResult"], [P.READ_MARKET_DATA, P.VERIFY], True),
    _a("A17", "Event Risk Specialist", D.INDEPENDENT_VERIFICATION, ["VerificationResult"], [P.READ_MARKET_DATA, P.READ_NEWS, P.VERIFY], True),
    # Risk Management (deterministic only, never LLM)
    _a("A18", "Position Risk Specialist", D.RISK_MANAGEMENT, ["RiskAssessment"], [P.READ_MARKET_DATA, P.READ_PORTFOLIO, P.RISK_VETO], True),
    _a("A19", "Portfolio Risk Specialist", D.RISK_MANAGEMENT, ["RiskAssessment"], [P.READ_MARKET_DATA, P.READ_PORTFOLIO, P.RISK_VETO], True),
    _a("A20", "Capital Protection Specialist", D.RISK_MANAGEMENT, ["RiskAssessment"], [P.READ_PORTFOLIO, P.RISK_VETO], True),
    _a("A21", "Liquidity and Execution Cost Specialist", D.RISK_MANAGEMENT, ["CostEstimate"], [P.READ_MARKET_DATA, P.RISK_VETO], True),
    # Management and Execution
    _a("A22", "Chief Investment Officer", D.MANAGEMENT_EXECUTION, ["TradeProposal", "TradeDecision"], [P.READ_PORTFOLIO, P.DECIDE], True),
    _a("A23", "Execution Specialist", D.MANAGEMENT_EXECUTION, ["ExecutionReport"], [P.SUBMIT_ORDER, P.READ_PORTFOLIO], True),
    _a("A24", "Position Management Specialist", D.MANAGEMENT_EXECUTION, ["PositionAction"], [P.READ_MARKET_DATA, P.READ_PORTFOLIO, P.MANAGE_POSITION], True),
    _a("A25", "Performance and Learning Specialist", D.MANAGEMENT_EXECUTION, ["LearningProposal"], [P.READ_PORTFOLIO, P.CALL_LLM, P.PROPOSE_CHANGE]),
]}


def validate_registry() -> list[str]:
    """Return a list of governance violations (empty means OK)."""
    problems: list[str] = []
    if len(AGENTS) != 25:
        problems.append(f"expected 25 agents, found {len(AGENTS)}")
    for spec in AGENTS.values():
        if P.CALL_LLM in spec.permissions and spec.permissions & LLM_INCOMPATIBLE:
            problems.append(f"{spec.agent_id} combines CALL_LLM with veto/order rights")
        if spec.deterministic_only and P.CALL_LLM in spec.permissions:
            problems.append(f"{spec.agent_id} is deterministic_only but may call an LLM")
        if spec.department is D.RISK_MANAGEMENT and not spec.deterministic_only:
            problems.append(f"{spec.agent_id} risk agent must be deterministic_only")
        if {p.value for p in spec.permissions} & FORBIDDEN_FOR_ALL_AGENTS:
            problems.append(f"{spec.agent_id} holds a human-only permission")
        if P.RESEARCH_ONLY in spec.permissions and spec.permissions & {P.PROPOSE_TRADE, P.DECIDE, P.SUBMIT_ORDER}:
            problems.append(f"{spec.agent_id} is research-only but can affect trading")
    submitters = [s for s in AGENTS.values() if P.SUBMIT_ORDER in s.permissions]
    if [s.agent_id for s in submitters] != ["A23"]:
        problems.append("only A23 may hold SUBMIT_ORDER")
    deciders = [s for s in AGENTS.values() if P.DECIDE in s.permissions]
    if [s.agent_id for s in deciders] != ["A22"]:
        problems.append("only A22 may hold DECIDE")
    return problems
