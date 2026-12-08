"""Deterministic financial model for a single property under three scenarios.

Design rules
------------
* Every cost line records where its number came from (data vs assumption).
* Missing *data* (e.g. a leasehold flat's service charge) is never silently set to a
  favourable value. The line is recorded as MISSING, excluded from the arithmetic, and
  listed in ``missing_inputs`` so downstream scoring lowers confidence.
* If the rent is unknown, rent-dependent metrics are ``None`` rather than guessed.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.calc.mortgage import interest_coverage_ratio, max_loan_by_icr, monthly_payment
from app.calc.tax import BuyerProfile, calculate_transaction_tax
from app.core.config import get_settings
from app.domain.enums import DataStatus, Nation, Scenario, Strategy, Tenure
from app.domain.provenance import DataPoint

ASSUMPTION = "assumption:cost_assumptions.yaml"


@lru_cache
def load_cost_assumptions(path: str | None = None) -> dict[str, Any]:
    p = Path(path) if path else get_settings().config_dir / "cost_assumptions.yaml"
    with p.open() as fh:
        return yaml.safe_load(fh)


@dataclass
class LineItem:
    name: str
    amount: float | None
    status: DataStatus
    source: str
    frequency: str = "one_off"  # one_off | annual | monthly
    note: str | None = None


@dataclass
class FinanceInputs:
    purchase_price: int
    nation: Nation
    strategy: Strategy = Strategy.BUY_TO_LET
    tenure: Tenure = Tenure.UNKNOWN
    buyer: BuyerProfile = field(default_factory=BuyerProfile)
    is_auction: bool = False
    monthly_rent: DataPoint[float] | None = None
    service_charge_annual: DataPoint[float] | None = None
    ground_rent_annual: DataPoint[float] | None = None
    refurb_cost: DataPoint[float] | None = None
    lease_extension_cost: DataPoint[float] | None = None
    post_refurb_value: DataPoint[float] | None = None
    hmo_rooms: int | None = None
    selective_licensing: bool | None = None
    completion_date: date | None = None
    overrides: dict[str, Any] = field(default_factory=dict)  # same keys as cost_assumptions.yaml


@dataclass
class ScenarioResult:
    scenario: Scenario
    assumptions_used: dict[str, Any]
    upfront_costs: list[LineItem]
    annual_operating_costs: list[LineItem]
    loan_amount: float
    mortgage_rate_pct: float
    monthly_mortgage_payment: float
    transaction_tax: int
    transaction_tax_name: str
    total_cash_required: float
    total_acquisition_cost: float
    monthly_rent: float | None
    effective_annual_rent: float | None
    annual_operating_cost_total: float
    net_operating_income: float | None
    monthly_cash_flow: float | None
    annual_cash_flow: float | None
    gross_yield_pct: float | None
    net_yield_pct: float | None
    cash_on_cash_pct: float | None
    break_even_monthly_rent: float | None
    break_even_interest_rate_pct: float | None
    break_even_void_weeks: float | None
    icr_at_stress_pct: float | None
    max_loan_by_icr: float | None
    flip_profit: float | None = None
    flip_roi_pct: float | None = None
    brr_cash_left_in_deal: float | None = None
    brr_refinance_loan: float | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class FinancialAnalysis:
    purchase_price: int
    nation: Nation
    strategy: Strategy
    scenarios: dict[Scenario, ScenarioResult]
    missing_inputs: list[str]
    tax_breakdown: dict[str, Any]
    complete: bool

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["scenarios"] = {k.value: asdict(v) for k, v in self.scenarios.items()}
        return d


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in base.items()}
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _dp_line(name: str, dp: DataPoint[float] | None, frequency: str, missing_note: str) -> LineItem:
    if dp is None or not dp.known:
        return LineItem(name, None, DataStatus.MISSING, dp.source if dp else "none", frequency, missing_note)
    return LineItem(name, float(dp.value), dp.status, dp.source, frequency, dp.note)


def _sum(items: list[LineItem]) -> float:
    return sum(i.amount for i in items if i.amount is not None)


def analyse(inputs: FinanceInputs, assumptions: dict[str, Any] | None = None) -> FinancialAnalysis:
    base = _merge(assumptions or load_cost_assumptions(), inputs.overrides)
    missing: list[str] = []
    is_leasehold = inputs.tenure in (Tenure.LEASEHOLD, Tenure.SHARE_OF_FREEHOLD)
    if inputs.monthly_rent is None or not inputs.monthly_rent.known:
        if inputs.strategy != Strategy.FLIP and inputs.strategy != Strategy.RESIDENTIAL:
            missing.append("monthly_rent")
    if is_leasehold:
        if inputs.service_charge_annual is None or not inputs.service_charge_annual.known:
            missing.append("service_charge_annual")
        if inputs.ground_rent_annual is None or not inputs.ground_rent_annual.known:
            missing.append("ground_rent_annual")
    if inputs.strategy in (Strategy.FLIP, Strategy.BRR):
        if inputs.post_refurb_value is None or not inputs.post_refurb_value.known:
            missing.append("post_refurb_value")
        if inputs.refurb_cost is None or not inputs.refurb_cost.known:
            missing.append("refurb_cost")

    tax = calculate_transaction_tax(inputs.purchase_price, inputs.nation, inputs.buyer, inputs.completion_date)

    scenarios = {
        sc: _run_scenario(inputs, base, sc, tax.total, tax.tax_name, is_leasehold) for sc in Scenario
    }
    return FinancialAnalysis(
        purchase_price=inputs.purchase_price,
        nation=inputs.nation,
        strategy=inputs.strategy,
        scenarios=scenarios,
        missing_inputs=missing,
        tax_breakdown={
            "name": tax.tax_name,
            "total": tax.total,
            "bands": tax.breakdown,
            "surcharges": tax.surcharges,
            "warnings": tax.warnings,
            "source_url": tax.source_url,
            "rates_effective_from": str(tax.rates_effective_from),
        },
        complete=not missing,
    )


def _run_scenario(
    inp: FinanceInputs,
    a: dict[str, Any],
    sc: Scenario,
    tax_total: int,
    tax_name: str,
    is_leasehold: bool,
) -> ScenarioResult:
    s = a["scenarios"][sc.value]
    fin, acq, op, exit_ = a["financing"], a["acquisition"], a["operating"], a["exit"]
    hmo = inp.strategy == Strategy.HMO
    warnings: list[str] = []
    price = float(inp.purchase_price)

    # ---- financing
    deposit = price * fin["deposit_pct"] / 100
    loan = price - deposit
    if inp.strategy == Strategy.RESIDENTIAL and not inp.buyer.additional_property:
        warnings.append("Residential purchase modelled with investor financing defaults; override as needed.")
    rate = max(0.0, fin["mortgage_rate_pct"] + s["rate_change_pct_points"])
    mortgage_m = monthly_payment(loan, rate, fin["mortgage_term_years"], fin["interest_only"])
    if inp.is_auction:
        warnings.append(
            "Auction completion is usually 28 days or less; standard mortgages may not complete in time "
            "(bridging finance costs are not modelled)."
        )

    # ---- upfront costs
    upfront: list[LineItem] = [
        LineItem("deposit", deposit, DataStatus.ESTIMATED, ASSUMPTION, note=f"{fin['deposit_pct']}% deposit"),
        LineItem(f"{tax_name.lower()}_transaction_tax", float(tax_total), DataStatus.ESTIMATED, "calc:tax"),
        LineItem(
            "solicitor_fees",
            acq["solicitor_fees"] + (acq["leasehold_solicitor_extra"] if is_leasehold else 0),
            DataStatus.ESTIMATED,
            ASSUMPTION,
        ),
        LineItem("survey_fees", acq["survey_fees"], DataStatus.ESTIMATED, ASSUMPTION),
        LineItem("lender_arrangement_fee", fin["lender_arrangement_fee"], DataStatus.ESTIMATED, ASSUMPTION),
        LineItem("broker_fee", fin["broker_fee"], DataStatus.ESTIMATED, ASSUMPTION),
    ]
    if inp.is_auction:
        premium = max(price * acq["auction_buyers_premium_pct"] / 100, acq["auction_buyers_premium_min"])
        upfront += [
            LineItem("auction_buyers_premium", premium, DataStatus.ESTIMATED, ASSUMPTION,
                     note="Check the auction house's terms and legal pack for actual fees"),
            LineItem("auction_admin_fee", acq["auction_admin_fee"], DataStatus.ESTIMATED, ASSUMPTION),
            LineItem("auction_legal_pack_review", acq["auction_legal_pack_review"], DataStatus.ESTIMATED, ASSUMPTION),
        ]
    refurb_line = _dp_line("refurbishment", inp.refurb_cost, "one_off", "Refurbishment cost unknown")
    if refurb_line.amount is not None and s["refurb_overrun_pct"]:
        refurb_line.amount *= 1 + s["refurb_overrun_pct"] / 100
        refurb_line.note = f"includes {s['refurb_overrun_pct']}% scenario overrun"
    if refurb_line.amount is not None or inp.strategy in (Strategy.FLIP, Strategy.BRR):
        upfront.append(refurb_line)
    if inp.lease_extension_cost is not None:
        upfront.append(_dp_line("lease_extension", inp.lease_extension_cost, "one_off", "Lease extension cost unknown"))
    if hmo:
        upfront.append(
            LineItem("hmo_licence_fee", op["hmo_licence_fee_total"], DataStatus.ESTIMATED, ASSUMPTION,
                     note="Council fees vary; check the local authority")
        )

    total_cash = _sum(upfront)
    acquisition_cost = total_cash - deposit + price  # price + all purchase costs incl. refurb

    # ---- rent
    rent_known = inp.monthly_rent is not None and inp.monthly_rent.known
    monthly_rent = float(inp.monthly_rent.value) * (1 + s["rent_change_pct"] / 100) if rent_known else None
    void_weeks = s["void_weeks_per_year"]
    eff_annual_rent = monthly_rent * 12 * (52 - void_weeks) / 52 if monthly_rent is not None else None

    # ---- operating costs
    mgmt_pct = op["hmo_management_pct_of_rent"] if hmo else op["letting_and_management_pct_of_rent"]
    maint_pct = s["maintenance_pct_of_rent"]
    pct_items: list[LineItem] = []
    if eff_annual_rent is not None:
        pct_items = [
            LineItem("letting_and_management", eff_annual_rent * mgmt_pct / 100, DataStatus.ESTIMATED,
                     ASSUMPTION, "annual", f"{mgmt_pct}% of collected rent"),
            LineItem("maintenance", eff_annual_rent * maint_pct / 100, DataStatus.ESTIMATED,
                     ASSUMPTION, "annual", f"{maint_pct}% of collected rent"),
        ]
    fixed_items: list[LineItem] = [
        LineItem("insurance", op["insurance_annual_hmo"] if hmo else op["insurance_annual"],
                 DataStatus.ESTIMATED, ASSUMPTION, "annual"),
        LineItem("compliance", op["hmo_compliance_annual"] if hmo else op["compliance_annual"],
                 DataStatus.ESTIMATED, ASSUMPTION, "annual"),
    ]
    if hmo:
        fixed_items.append(LineItem("hmo_licence_amortised", 0.0, DataStatus.ESTIMATED, ASSUMPTION, "annual",
                                    "Licence fee counted upfront"))
        if inp.hmo_rooms:
            fixed_items.append(LineItem("hmo_bills", op["hmo_bills_monthly_per_room"] * inp.hmo_rooms * 12,
                                        DataStatus.ESTIMATED, ASSUMPTION, "annual"))
        else:
            fixed_items.append(LineItem("hmo_bills", None, DataStatus.MISSING, "none", "annual",
                                        "Room count unknown; bills not modelled"))
    if inp.selective_licensing:
        fixed_items.append(LineItem("selective_licence_amortised",
                                    op["selective_licence_fee_total"] / op["selective_licence_years"],
                                    DataStatus.ESTIMATED, ASSUMPTION, "annual"))
    if is_leasehold:
        fixed_items.append(_dp_line("service_charge", inp.service_charge_annual, "annual",
                                    "Service charge unknown: cash flow EXCLUDES it and is overstated"))
        fixed_items.append(_dp_line("ground_rent", inp.ground_rent_annual, "annual",
                                    "Ground rent unknown: cash flow EXCLUDES it"))
        if any(i.status == DataStatus.MISSING for i in fixed_items[-2:]):
            warnings.append("Leasehold costs missing; cash flow is an upper bound, not an estimate.")

    annual_op_items = pct_items + fixed_items
    fixed_total = _sum(fixed_items)
    annual_op_total = _sum(annual_op_items)

    # ---- income metrics
    noi = cash_flow_y = cash_flow_m = gross = net = coc = None
    be_rent = be_rate = be_void = icr = max_loan = None
    if monthly_rent is not None and eff_annual_rent is not None:
        noi = eff_annual_rent - annual_op_total
        cash_flow_y = noi - mortgage_m * 12
        cash_flow_m = cash_flow_y / 12
        gross = monthly_rent * 12 / price * 100
        net = noi / acquisition_cost * 100 if acquisition_cost > 0 else None
        coc = cash_flow_y / total_cash * 100 if total_cash > 0 else None
        occupancy = (52 - void_weeks) / 52
        variable_share = 1 - (mgmt_pct + maint_pct) / 100
        denom = 12 * occupancy * variable_share
        be_rent = (fixed_total + mortgage_m * 12) / denom if denom > 0 else None
        be_rate = _break_even_rate(noi, loan, fin["mortgage_term_years"], fin["interest_only"])
        # weeks of void at which cash flow hits zero (rent otherwise per scenario)
        weekly_net = monthly_rent * 12 / 52 * variable_share
        if weekly_net > 0:
            full_year_cf = weekly_net * 52 - fixed_total - mortgage_m * 12
            be_void = max(0.0, min(52.0, full_year_cf / weekly_net))
        icr = interest_coverage_ratio(monthly_rent, loan, fin["stress_rate_pct"])
        max_loan = max_loan_by_icr(monthly_rent, fin["stress_rate_pct"], fin["icr_required_pct"])
        if max_loan < loan:
            warnings.append(
                f"Rent may not support the assumed loan at a {fin['stress_rate_pct']}% stress rate and "
                f"{fin['icr_required_pct']}% ICR (max ~£{max_loan:,.0f})."
            )

    # ---- strategy-specific exits
    flip_profit = flip_roi = brr_left = brr_loan = None
    prv = inp.post_refurb_value
    if prv is not None and prv.known:
        exit_value = float(prv.value) * (1 + s["exit_value_change_pct"] / 100)
        if inp.strategy == Strategy.FLIP:
            months = exit_["flip_holding_months"]
            holding = mortgage_m * months + fixed_total * months / 12
            selling = exit_value * exit_["selling_costs_pct"] / 100
            # acquisition_cost = price + purchase costs + refurb; the loan is repaid from sale proceeds
            flip_profit = exit_value - selling - acquisition_cost - holding
            flip_roi = flip_profit / (total_cash + holding) * 100 if (total_cash + holding) > 0 else None
        if inp.strategy == Strategy.BRR:
            brr_loan = exit_value * fin["refinance_ltv_pct"] / 100
            released = brr_loan - loan
            brr_left = total_cash - released
            if monthly_rent is not None and noi is not None:
                new_payment = monthly_payment(brr_loan, rate, fin["mortgage_term_years"], fin["interest_only"])
                cash_flow_y = noi - new_payment * 12
                cash_flow_m = cash_flow_y / 12
                coc = cash_flow_y / brr_left * 100 if brr_left > 0 else None
                warnings.append("BRR cash flow shown after refinance; cash-on-cash uses cash left in deal.")

    return ScenarioResult(
        scenario=sc,
        assumptions_used={"rate_pct": rate, "void_weeks": void_weeks, **s},
        upfront_costs=upfront,
        annual_operating_costs=annual_op_items,
        loan_amount=loan,
        mortgage_rate_pct=rate,
        monthly_mortgage_payment=round(mortgage_m, 2),
        transaction_tax=tax_total,
        transaction_tax_name=tax_name,
        total_cash_required=round(total_cash, 2),
        total_acquisition_cost=round(acquisition_cost, 2),
        monthly_rent=monthly_rent,
        effective_annual_rent=eff_annual_rent,
        annual_operating_cost_total=round(annual_op_total, 2),
        net_operating_income=noi,
        monthly_cash_flow=cash_flow_m,
        annual_cash_flow=cash_flow_y,
        gross_yield_pct=gross,
        net_yield_pct=net,
        cash_on_cash_pct=coc,
        break_even_monthly_rent=be_rent,
        break_even_interest_rate_pct=be_rate,
        break_even_void_weeks=be_void,
        icr_at_stress_pct=icr,
        max_loan_by_icr=max_loan,
        flip_profit=flip_profit,
        flip_roi_pct=flip_roi,
        brr_cash_left_in_deal=brr_left,
        brr_refinance_loan=brr_loan,
        warnings=warnings,
    )


def _break_even_rate(noi: float, loan: float, term_years: int, interest_only: bool) -> float | None:
    """Annual interest rate (%) at which mortgage payments consume all NOI."""
    if loan <= 0:
        return None
    if noi <= 0:
        return 0.0
    if interest_only:
        return noi / loan * 100
    lo, hi = 0.0, 50.0
    if monthly_payment(loan, hi, term_years, False) * 12 < noi:
        return hi
    if monthly_payment(loan, lo, term_years, False) * 12 > noi:
        return 0.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if monthly_payment(loan, mid, term_years, False) * 12 > noi:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2
