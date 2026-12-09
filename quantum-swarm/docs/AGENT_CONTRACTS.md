# Agent Communication Contracts

Source of truth: `src/quantum_swarm/contracts/`. JSON Schemas are generated
into `schemas/` by `scripts/export_json_schemas.py`; CI fails if they are
stale.

## Envelope

Every message is an `AgentEnvelope` with a discriminated `payload`
(`payload_type`). Schema version `1.0.0`.

## Payloads by pipeline stage

| Stage | Sender(s) | Payload |
|---|---|---|
| PREFLIGHT | A15, A20 | `DataIntegrityReport`, `RiskAssessment` (system-level) |
| DISCOVERY | A01 | `OpportunityCandidate` |
| REGIME | A06 | `RegimeClassification` |
| ANALYSIS | A02–A05, A07 | `AnalysisReport` (contains `Evidence[]`) |
| QUANT_MODELLING | A08, A11, A12 | `ModelPrediction`, `SimulationReport`, `StrategySelection` |
| (draft) | A22 | `TradeProposal` |
| BLIND_VERIFICATION | orchestrator → A13 | `BlindVerificationRequest` → `VerificationResult` |
| ADVERSARIAL | A14, A17 | `VerificationResult` |
| STATISTICAL_VALIDATION | A16 | `VerificationResult` |
| RISK_ASSESSMENT | A21, A18–A20 | `CostEstimate`, `RiskAssessment` |
| FINAL_DECISION | A22 | `TradeDecision` |
| EXECUTION | A23 | `ExecutionReport` |
| MONITORING | A24 | `PositionAction` |
| POST_TRADE_REVIEW | A25 | `LearningProposal` |
| research only | A09, A10 | `OptimisationResult` (`research_only` is always `true`) |

## Invariants enforced by the schema

- Unknown fields are rejected; objects are immutable.
- Timestamps must be timezone-aware and are normalised to UTC.
- Money uses `Decimal` (serialised as strings in JSON).
- Probabilities are within [0, 1].
- `TradeProposal`: LONG requires stop < entry < target; SHORT the reverse;
  holding period within 2–30 days; at least one invalidation condition.
- `VerificationResult`: a FAIL must give a blocking finding. INCONCLUSIVE is
  not a PASS.
- `RiskAssessment`: VETOED needs reasons and zero quantity; APPROVED needs all
  checks true.
- `TradeDecision` with APPROVE requires: risk APPROVED for the same trade id,
  all three verifications PASS, positive EV after costs, and the decider is
  not the originating agent.
- `BlindVerificationRequest` has no direction, thesis, confidence, strategy or
  originator fields; adding one is a validation error.
- `LearningProposal.auto_deploy` can only be `false`.

## Brief §3 field mapping (`TradeProposal` / `TradeDecision`)

| Brief field | Contract field |
|---|---|
| Unique trade ID | `TradeProposal.trade_id` |
| Timestamp | `created_at` |
| Asset symbol and market | `symbol`, `market` |
| Strategy identifier and version | `strategy_id`, `strategy_version` |
| Trade direction | `direction` |
| Current market price | `current_price` |
| Proposed entry / stop / take-profit | `entry_price`, `stop_loss`, `take_profit` |
| Position size | `position_size` (advisory) → `RiskAssessment.approved_quantity` (binding) |
| Estimated holding period | `holding_period_days` (min, max) |
| Maximum planned monetary loss | `max_planned_loss` → `RiskAssessment.planned_loss` (binding, includes gap allowance) |
| Estimated trading costs | `estimated_costs`, detailed in `CostEstimate` |
| Expected value after costs | `expected_value_after_costs` |
| Calibrated probability / uncertainty | `probability`, `probability_uncertainty` |
| Risk-to-reward ratio | `risk_reward_ratio` |
| Supporting / contradictory evidence | `supporting_evidence`, `contradictory_evidence` |
| Market regime | `regime`, `volatility_regime` |
| Correlation exposure | `correlation_exposure` |
| Invalidation conditions | `invalidation_conditions` |
| Independent verification result | `TradeDecision.blind_verification` |
| Adversarial analysis result | `TradeDecision.adversarial` |
| Risk approval result | `TradeDecision.risk` |
| Final decision | `TradeDecision.decision` |
