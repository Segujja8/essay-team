import dataclasses

import pytest

from app.calc.finance import FinanceInputs, analyse
from app.calc.mortgage import monthly_payment
from app.domain.enums import DataStatus, Nation, Scenario, Strategy, Tenure
from app.domain.provenance import DataPoint


def rent(v):
    return DataPoint(value=v, status=DataStatus.USER_INPUT, source="test", confidence=1.0)


def base_inputs(**kw):
    d = dict(purchase_price=200_000, nation=Nation.ENGLAND, tenure=Tenure.FREEHOLD, monthly_rent=rent(1100.0))
    d.update(kw)
    return FinanceInputs(**d)


def test_mortgage_payment_repayment_known_value():
    # £100k, 5%, 25y repayment -> ~£584.59/month
    assert monthly_payment(100_000, 5.0, 25, False) == pytest.approx(584.59, abs=0.01)
    assert monthly_payment(100_000, 5.0, 25, True) == pytest.approx(416.67, abs=0.01)


def test_btl_realistic_hand_calculated():
    r = analyse(base_inputs()).scenarios[Scenario.REALISTIC]
    assert r.transaction_tax == 11_500
    assert r.total_cash_required == pytest.approx(66_395)
    assert r.monthly_mortgage_payment == pytest.approx(625.0)
    assert r.net_operating_income == pytest.approx(9_050.77, abs=0.05)
    assert r.annual_cash_flow == pytest.approx(1_550.77, abs=0.05)
    assert r.gross_yield_pct == pytest.approx(6.6)
    assert r.break_even_monthly_rent == pytest.approx(928.57, abs=0.05)


def test_break_even_rent_gives_zero_cash_flow():
    r = analyse(base_inputs()).scenarios[Scenario.REALISTIC]
    r0 = analyse(base_inputs(monthly_rent=rent(r.break_even_monthly_rent))).scenarios[Scenario.REALISTIC]
    assert r0.annual_cash_flow == pytest.approx(0, abs=0.01)


def test_break_even_rate_interest_only():
    r = analyse(base_inputs()).scenarios[Scenario.REALISTIC]
    assert r.break_even_interest_rate_pct == pytest.approx(r.net_operating_income / r.loan_amount * 100)


def test_scenarios_are_ordered():
    s = analyse(base_inputs()).scenarios
    assert s[Scenario.OPTIMISTIC].annual_cash_flow > s[Scenario.REALISTIC].annual_cash_flow
    assert s[Scenario.REALISTIC].annual_cash_flow > s[Scenario.PESSIMISTIC].annual_cash_flow


def test_missing_rent_does_not_invent_cash_flow():
    a = analyse(base_inputs(monthly_rent=None))
    r = a.scenarios[Scenario.REALISTIC]
    assert "monthly_rent" in a.missing_inputs and not a.complete
    assert r.monthly_cash_flow is None and r.gross_yield_pct is None


def test_leasehold_missing_service_charge_flagged_not_zeroed():
    a = analyse(base_inputs(tenure=Tenure.LEASEHOLD))
    assert {"service_charge_annual", "ground_rent_annual"} <= set(a.missing_inputs)
    r = a.scenarios[Scenario.REALISTIC]
    sc = next(i for i in r.annual_operating_costs if i.name == "service_charge")
    assert sc.status == DataStatus.MISSING and sc.amount is None
    assert any("upper bound" in w for w in r.warnings)


def test_auction_fees_included():
    r = analyse(base_inputs(is_auction=True)).scenarios[Scenario.REALISTIC]
    names = {i.name for i in r.upfront_costs}
    assert {"auction_buyers_premium", "auction_admin_fee"} <= names
    prem = next(i for i in r.upfront_costs if i.name == "auction_buyers_premium")
    assert prem.amount == 2_400  # 1.2% of 200k > £1,500 minimum


def test_flip_profit():
    inp = base_inputs(
        strategy=Strategy.FLIP,
        monthly_rent=None,
        refurb_cost=rent(20_000.0),
        post_refurb_value=rent(260_000.0),
    )
    a = analyse(inp)
    assert a.complete
    r = a.scenarios[Scenario.REALISTIC]
    assert r.flip_profit is not None
    # exit 260k - 2% selling - acquisition - 6 months holding
    acq = r.total_acquisition_cost
    holding = 625 * 6 + 900 / 2
    assert r.flip_profit == pytest.approx(260_000 * 0.98 - acq - holding, abs=1)
    assert a.scenarios[Scenario.PESSIMISTIC].flip_profit < r.flip_profit


def test_brr_cash_left_in():
    inp = base_inputs(strategy=Strategy.BRR, refurb_cost=rent(25_000.0), post_refurb_value=rent(250_000.0))
    r = analyse(inp).scenarios[Scenario.REALISTIC]
    assert r.brr_refinance_loan == pytest.approx(187_500)
    assert r.brr_cash_left_in_deal == pytest.approx(r.total_cash_required - (187_500 - 150_000))


def test_overrides_apply():
    inp = base_inputs(overrides={"financing": {"deposit_pct": 40}})
    r = analyse(inp).scenarios[Scenario.REALISTIC]
    assert r.loan_amount == 120_000


def test_scotland_uses_lbtt():
    r = analyse(dataclasses.replace(base_inputs(), nation=Nation.SCOTLAND)).scenarios[Scenario.REALISTIC]
    assert r.transaction_tax_name == "LBTT"
