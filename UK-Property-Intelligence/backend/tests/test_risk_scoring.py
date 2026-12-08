from datetime import date

import pytest

from app.agents.risk import PropertyRiskAnalyst
from app.agents.scoring import InvestmentScoringAgent, ScoringInputs, curve, load_scoring_config, weights_for
from app.calc.lease import estimate_lease_extension, relativity
from app.domain.enums import DataStatus, Nation, PropertyType, RiskSeverity, SaleMethod, Strategy, Tenure
from app.domain.models import GeoPoint, Listing
from app.domain.provenance import DataPoint
from app.llm.client import keyword_extract
from app.providers.registry import ProviderSet


def rep(v):
    return DataPoint(value=v, status=DataStatus.REPORTED, source="test", confidence=0.6)


def make_listing(**kw):
    d = dict(provider="t", provider_listing_id="L1", address="1 Test Road", postcode="ZZ1 1AA",
             nation=Nation.ENGLAND, location=GeoPoint(lat=53.48, lon=-2.24), property_type=PropertyType.FLAT,
             bedrooms=2, tenure=Tenure.LEASEHOLD, asking_price=rep(150_000))
    d.update(kw)
    return Listing(**d)


def items_by_check(ra):
    out = {}
    for i in ra.items:
        out.setdefault(i.check, []).append(i)
    return out


def test_missing_leasehold_data_is_unknown_not_safe():
    ra = PropertyRiskAnalyst(ProviderSet()).assess(make_listing(), Strategy.BUY_TO_LET, None, None, 0, None)
    c = items_by_check(ra)
    for check in ("lease_length", "ground_rent", "service_charge", "building_safety", "epc", "flood", "planning"):
        assert c[check][0].severity == RiskSeverity.UNKNOWN, check
        assert c[check][0].status == DataStatus.MISSING
    assert ra.coverage < 0.3
    assert ra.risk_score < 60  # missing data is penalised


def test_short_lease_escalating_ground_rent_cladding():
    lst = make_listing(lease_years_remaining=rep(68), ground_rent_annual=rep(400),
                       ground_rent_review="Doubles every 10 years", service_charge_annual=rep(3600),
                       description="Purpose built block; cladding remediation ongoing.")
    ra = PropertyRiskAnalyst(ProviderSet()).assess(lst, Strategy.BUY_TO_LET, None, 900.0, 20, 160_000)
    c = items_by_check(ra)
    assert c["lease_length"][0].severity == RiskSeverity.CRITICAL
    assert c["ground_rent"][0].severity == RiskSeverity.HIGH
    assert c["service_charge"][0].severity == RiskSeverity.HIGH  # 3600 / 10800 = 33%
    assert c["building_safety"][0].severity == RiskSeverity.HIGH
    assert "Lease: 68 years" in ra.top_risks


def test_mock_hmo_in_article4(providers, mock):
    from app.domain.models import SearchCriteria

    lst = make_listing(location=GeoPoint(lat=53.4830, lon=-2.2350), property_type=PropertyType.TERRACED,
                       tenure=Tenure.FREEHOLD, is_synthetic=True)
    ra = PropertyRiskAnalyst(providers).assess(lst, Strategy.HMO, None, None, 20, None)
    c = items_by_check(ra)
    assert any("Article 4" in i.title and i.severity == RiskSeverity.HIGH for i in c["planning"])
    assert c["hmo_licensing"][0].severity == RiskSeverity.MEDIUM
    _ = SearchCriteria  # keep import used


def test_auction_without_legal_pack_is_flagged():
    lst = make_listing(tenure=Tenure.FREEHOLD, property_type=PropertyType.TERRACED, sale_method=SaleMethod.AUCTION)
    ra = PropertyRiskAnalyst(ProviderSet()).assess(lst, Strategy.FLIP, None, None, 0, None)
    item = items_by_check(ra)["auction_legal_pack"][0]
    assert item.status == DataStatus.MISSING and item.severity == RiskSeverity.UNKNOWN


def test_auction_with_legal_pack():
    lst = make_listing(tenure=Tenure.FREEHOLD, property_type=PropertyType.TERRACED, sale_method=SaleMethod.AUCTION)
    lp = keyword_extract("Buyer to pay a contribution to the seller's costs of £2,000. Arrears of £800 are payable."
                         " Completion 20 days after exchange. Possessory title only.")
    ra = PropertyRiskAnalyst(ProviderSet()).assess(lst, Strategy.FLIP, None, None, 0, None, lp)
    item = items_by_check(ra)["auction_legal_pack"][0]
    assert item.severity == RiskSeverity.HIGH and "£2,000" in item.detail


def test_curve_interpolation_and_clamping():
    pts = [[0, 0], [10, 100]]
    assert curve(pts, -5) == 0 and curve(pts, 5) == 50 and curve(pts, 50) == 100


def test_default_weights_match_brief():
    w = weights_for(Strategy.BUY_TO_LET, load_scoring_config())
    assert w == {"discount": 25, "yield": 20, "cash_flow": 15, "location_demand": 15, "risk": 10,
                 "capital_growth": 10, "exit": 5}
    for s in Strategy:
        assert sum(weights_for(s, load_scoring_config()).values()) == pytest.approx(100)


def base_inputs(**kw):
    d = dict(strategy=Strategy.BUY_TO_LET, discount_pct=10, valuation_confidence=0.8, gross_yield_pct=7,
             monthly_cash_flow=200, pessimistic_monthly_cash_flow=50, flip_roi_pct=None, finance_confidence=0.8,
             rental_evidence_count=25, rent_confidence=0.8, risk_score=80, risk_coverage=0.8, hpi_cagr_pct=3,
             sales_last_12m=10)
    d.update(kw)
    return ScoringInputs(**d)


def test_score_is_explainable_sum():
    res = InvestmentScoringAgent().score(base_inputs())
    assert res.investment_score == pytest.approx(sum(c.points for c in res.components), abs=0.05)
    # discount 10% -> 70, yield 7 -> 70, cf 200 -> 70, demand 25 -> 90, risk 80, growth 3 -> 65, exit 10 -> 65
    expected = (25 * 70 + 20 * 70 + 15 * 70 + 15 * 90 + 10 * 80 + 10 * 65 + 5 * 65) / 100
    assert res.investment_score == pytest.approx(expected, abs=0.05)


def test_missing_inputs_never_raise_score():
    full = InvestmentScoringAgent().score(base_inputs())
    missing = InvestmentScoringAgent().score(base_inputs(discount_pct=None, gross_yield_pct=None,
                                                         monthly_cash_flow=None, hpi_cagr_pct=None))
    assert missing.investment_score < full.investment_score
    assert missing.confidence_score < full.confidence_score
    disc = next(c for c in missing.components if c.component == "discount")
    assert disc.score is None and disc.points == 0 and disc.explanation.startswith("MISSING")


def test_pessimistic_negative_cash_flow_caps_score():
    res = InvestmentScoringAgent().score(base_inputs(discount_pct=30, gross_yield_pct=12, monthly_cash_flow=600,
                                                     pessimistic_monthly_cash_flow=-50, risk_score=100))
    assert res.investment_score == 75 and res.caps_applied


def test_strategy_changes_ranking():
    flip_like = base_inputs(discount_pct=25, gross_yield_pct=4, monthly_cash_flow=-50, flip_roi_pct=30)
    yield_like = base_inputs(discount_pct=0, gross_yield_pct=11, monthly_cash_flow=500, flip_roi_pct=5)
    agent = InvestmentScoringAgent()
    btl = [agent.score(base_inputs(**{**x.__dict__, "strategy": Strategy.BUY_TO_LET})) for x in (flip_like, yield_like)]
    flip = [agent.score(base_inputs(**{**x.__dict__, "strategy": Strategy.FLIP})) for x in (flip_like, yield_like)]
    assert btl[1].investment_score > btl[0].investment_score
    assert flip[0].investment_score > flip[1].investment_score


def test_lease_extension_estimate():
    assert relativity(80) == pytest.approx(0.92)
    short = estimate_lease_extension(200_000, 70, ground_rent=250)
    long_ = estimate_lease_extension(200_000, 95, ground_rent=250)
    assert short.marriage_value_share > 0 and long_.marriage_value_share == 0
    assert short.total > long_.total > 0


def test_unknown_weight_component_rejected():
    from app.core.errors import ValidationFailed

    with pytest.raises(ValidationFailed):
        weights_for(Strategy.FLIP, load_scoring_config(), {"vibes": 10})
    _ = date


def test_no_rent_source_means_unknown_demand_not_high_risk():
    ra = PropertyRiskAnalyst(ProviderSet()).assess(make_listing(), Strategy.BUY_TO_LET, None, None, None, None)
    item = next(i for i in ra.items if i.check == "rental_demand")
    assert item.severity == RiskSeverity.UNKNOWN and item.status == DataStatus.MISSING
