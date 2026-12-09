from datetime import datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from quantum_swarm.contracts import AgentEnvelope, BlindVerificationRequest, LearningProposal, OptimisationResult
from quantum_swarm.contracts.enums import Direction, FinalDecision, RiskVerdict, Stage, VerificationOutcome

from .factories import HASH, NOW, decision, evidence, proposal, risk, verification


def test_valid_proposal_builds():
    p = proposal()
    assert p.trade_id and p.created_at.tzinfo is not None


def test_unknown_fields_rejected():
    with pytest.raises(ValidationError):
        proposal(secret_override=True)


def test_naive_timestamp_rejected():
    with pytest.raises(ValidationError):
        evidence(observed_at=datetime(2026, 12, 9, 14, 0))


def test_contracts_are_immutable():
    p = proposal()
    with pytest.raises(ValidationError):
        p.stop_loss = Decimal("1")


@pytest.mark.parametrize("stop,tp", [(Decimal("105"), Decimal("110")), (Decimal("95"), Decimal("99"))])
def test_long_geometry_enforced(stop, tp):
    with pytest.raises(ValidationError):
        proposal(stop_loss=stop, take_profit=tp)


def test_short_geometry_enforced():
    proposal(direction=Direction.SHORT, stop_loss=Decimal("105"), take_profit=Decimal("90"))
    with pytest.raises(ValidationError):
        proposal(direction=Direction.SHORT)  # stop below entry for a short


@pytest.mark.parametrize("period", [(1, 5), (5, 31), (10, 5)])
def test_holding_period_is_swing_only(period):
    with pytest.raises(ValidationError):
        proposal(holding_period_days=period)


def test_proposal_needs_invalidation_condition():
    with pytest.raises(ValidationError):
        proposal(invalidation_conditions=())


def test_probability_bounds():
    with pytest.raises(ValidationError):
        proposal(probability=1.2)


def test_bad_agent_id_rejected():
    with pytest.raises(ValidationError):
        proposal(originating_agent="A26")


def test_approve_happy_path():
    assert decision().decision is FinalDecision.APPROVE


def test_cannot_approve_when_risk_vetoed():
    p = proposal()
    with pytest.raises(ValidationError, match="vetoed"):
        decision(p, risk=risk(p, verdict=RiskVerdict.VETOED))


def test_reject_allowed_when_risk_vetoed():
    p = proposal()
    d = decision(p, risk=risk(p, verdict=RiskVerdict.VETOED), decision=FinalDecision.REJECT)
    assert d.decision is FinalDecision.REJECT


@pytest.mark.parametrize("field,stage", [
    ("blind_verification", Stage.BLIND_VERIFICATION),
    ("adversarial", Stage.ADVERSARIAL),
    ("statistical_validation", Stage.STATISTICAL_VALIDATION),
])
@pytest.mark.parametrize("outcome", [VerificationOutcome.FAIL, VerificationOutcome.INCONCLUSIVE])
def test_cannot_approve_without_all_verifications_passing(field, stage, outcome):
    with pytest.raises(ValidationError):
        decision(**{field: verification(stage, outcome)})


def test_cannot_approve_negative_ev():
    with pytest.raises(ValidationError, match="expected value"):
        decision(proposal(expected_value_after_costs=Decimal("-0.01")))


def test_no_self_approval():
    with pytest.raises(ValidationError, match="own proposal"):
        decision(proposal(originating_agent="A22"))


def test_risk_for_other_proposal_rejected():
    p, other = proposal(), proposal()
    with pytest.raises(ValidationError, match="different proposal"):
        decision(p, risk=risk(other))


def test_vetoed_risk_must_have_reason_and_zero_qty():
    p = proposal()
    with pytest.raises(ValidationError):
        risk(p, verdict=RiskVerdict.VETOED, veto_reasons=())
    with pytest.raises(ValidationError):
        risk(p, verdict=RiskVerdict.VETOED, approved_quantity=Decimal("1"))


def test_approved_risk_cannot_have_failed_check():
    with pytest.raises(ValidationError):
        risk(proposal(), checks={"drawdown": False})


def test_fail_verification_needs_finding():
    with pytest.raises(ValidationError):
        verification(Stage.ADVERSARIAL, VerificationOutcome.FAIL, blocking_findings=())


def test_blind_request_hides_thesis():
    fields = set(BlindVerificationRequest.model_fields)
    for leaked in ("direction", "probability", "originating_agent", "supporting_evidence", "strategy_id"):
        assert leaked not in fields
    with pytest.raises(ValidationError):
        BlindVerificationRequest(symbol="SPY", market="ETF", as_of=NOW, data_snapshot_id=HASH, direction="LONG")


def test_learning_cannot_auto_deploy():
    with pytest.raises(ValidationError):
        LearningProposal(target="x@1", change_summary="tweak", evidence_trade_ids=(), auto_deploy=True)


def test_optimisation_result_is_research_only():
    with pytest.raises(ValidationError):
        OptimisationResult(method="qaoa", baseline_method="slsqp", objective_value=1, baseline_objective_value=1,
                           runtime_seconds=1, weights={}, research_only=False)


def test_envelope_round_trip_json():
    d = decision()
    env = AgentEnvelope(pipeline_run_id=uuid4(), correlation_id=d.proposal.trade_id, sender="A22",
                        stage=Stage.FINAL_DECISION, data_snapshot_id=HASH, payload=d)
    again = AgentEnvelope.model_validate_json(env.model_dump_json())
    assert again == env
    assert again.payload.proposal.stop_loss == Decimal("95")


def test_envelope_rejects_unknown_payload_type():
    with pytest.raises(ValidationError):
        AgentEnvelope.model_validate({
            "pipeline_run_id": str(uuid4()), "correlation_id": str(uuid4()), "sender": "A01",
            "stage": "DISCOVERY", "data_snapshot_id": HASH,
            "payload": {"payload_type": "PlaceOrderNow", "symbol": "SPY"},
        })
