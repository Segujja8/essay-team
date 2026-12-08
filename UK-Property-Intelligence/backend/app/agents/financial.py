"""Agent 3 - Financial Analyst.

Turns a listing plus valuation/rent outputs into :class:`FinanceInputs` and runs the
deterministic model in :mod:`app.calc.finance` for three scenarios. Any value it has to
assume (refurbishment cost, refurbished value, lease extension) is labelled ESTIMATED with
its method and low confidence; nothing is presented as market data.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.agents.comparables import RentEstimate, ValuationResult
from app.calc.finance import FinanceInputs, FinancialAnalysis, analyse, load_cost_assumptions
from app.calc.lease import estimate_lease_extension
from app.calc.tax import BuyerProfile
from app.domain.enums import DataStatus, SaleMethod, Scenario, Strategy, Tenure
from app.domain.models import Listing
from app.domain.provenance import DataPoint


@dataclass
class FinancialResult:
    analysis: FinancialAnalysis
    derived_inputs: dict[str, Any]
    confidence: float
    rent: DataPoint | None = None  # the rent the model used, with its provenance

    def to_dict(self) -> dict[str, Any]:
        d = self.analysis.to_dict()
        d["derived_inputs"] = self.derived_inputs
        d["confidence"] = round(self.confidence, 3)
        return d

    @property
    def realistic(self):
        return self.analysis.scenarios[Scenario.REALISTIC]


class FinancialAnalyst:
    name = "financial_analyst"

    def __init__(self, buyer: BuyerProfile | None = None, overrides: dict[str, Any] | None = None) -> None:
        self.buyer = buyer or BuyerProfile()
        self.overrides = overrides or {}

    def analyse(
        self,
        listing: Listing,
        strategy: Strategy,
        valuation: ValuationResult | None,
        rent: RentEstimate | None,
        hmo_rooms: int | None = None,
        selective_licensing: bool | None = None,
        user_inputs: dict[str, float] | None = None,
    ) -> FinancialResult:
        a = load_cost_assumptions()
        derived: dict[str, Any] = {}
        user_inputs = user_inputs or {}

        def user_dp(key: str) -> DataPoint | None:
            if key in user_inputs and user_inputs[key] is not None:
                return DataPoint(value=float(user_inputs[key]), status=DataStatus.USER_INPUT, source="user",
                                 confidence=0.9)
            return None

        monthly_rent = user_dp("monthly_rent") or (rent.monthly_rent if rent and rent.monthly_rent.known else None)
        if strategy == Strategy.HMO and not user_dp("monthly_rent"):
            # Whole-property rent comparables understate HMO income, and room-rent data is not integrated.
            monthly_rent = None
            derived["monthly_rent"] = "HMO room rents not available from configured providers; supply monthly_rent."

        # Refurbishment
        refurb = user_dp("refurb_cost")
        needs = listing.needs_refurbishment or strategy in (Strategy.FLIP, Strategy.BRR)
        area = listing.floor_area_sqm.value if listing.floor_area_sqm and listing.floor_area_sqm.known else None
        if refurb is None and needs:
            if area:
                level = "medium_per_sqm" if listing.needs_refurbishment else "light_per_sqm"
                cost = area * a["refurbishment"][level] * (1 + a["refurbishment"]["contingency_pct"] / 100)
                refurb = DataPoint.estimated(round(cost, -2), "assumption:refurb_per_sqm", 0.25,
                                             f"{level.split('_')[0]} refurb x {area} sqm + contingency; get quotes")
                derived["refurb_cost"] = refurb.note
            else:
                derived["refurb_cost"] = "Floor area unknown; refurbishment cost not estimated."

        # Post-refurbishment value (flip / BRR)
        prv = user_dp("post_refurb_value")
        if prv is None and strategy in (Strategy.FLIP, Strategy.BRR) and valuation and valuation.high:
            prv = DataPoint.estimated(valuation.high, "comparables:upper_quartile", round(valuation.confidence * 0.6, 3),
                                      "Upper-quartile comparable value used as proxy for refurbished value")
            derived["post_refurb_value"] = prv.note

        # Lease extension
        lease_ext = user_dp("lease_extension_cost")
        lease = listing.lease_years_remaining
        if (lease_ext is None and listing.tenure == Tenure.LEASEHOLD and lease and lease.known and lease.value < 85
                and valuation and valuation.fair_value.known):
            gr = listing.ground_rent_annual.value if listing.ground_rent_annual and listing.ground_rent_annual.known \
                else 0.0
            est = estimate_lease_extension(float(valuation.fair_value.value), float(lease.value), float(gr))
            lease_ext = DataPoint.estimated(est.total, "calc:lease_extension_illustrative", est.confidence, est.note)
            derived["lease_extension"] = {"premium": est.premium, "fees": est.fees,
                                          "marriage_value_share": est.marriage_value_share, "note": est.note}

        inputs = FinanceInputs(
            purchase_price=int(listing.asking_price.value),
            nation=listing.nation,
            strategy=strategy,
            tenure=listing.tenure,
            buyer=self.buyer,
            is_auction=listing.sale_method in (SaleMethod.AUCTION, SaleMethod.MODERN_AUCTION),
            monthly_rent=monthly_rent,
            service_charge_annual=user_dp("service_charge_annual") or listing.service_charge_annual,
            ground_rent_annual=user_dp("ground_rent_annual") or listing.ground_rent_annual,
            refurb_cost=refurb,
            lease_extension_cost=lease_ext,
            post_refurb_value=prv,
            hmo_rooms=hmo_rooms or (listing.bedrooms if strategy == Strategy.HMO else None),
            selective_licensing=selective_licensing,
            overrides=self.overrides,
        )
        fa = analyse(inputs)
        confs = [monthly_rent.confidence if monthly_rent else 0.0]
        if strategy in (Strategy.FLIP, Strategy.BRR):
            confs = [prv.confidence if prv else 0.0, refurb.confidence if refurb else 0.0]
        conf = sum(confs) / len(confs) * (1.0 if fa.complete else 0.6)
        return FinancialResult(fa, derived, conf, monthly_rent)
