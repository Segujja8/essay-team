"""Stateless tools: calculators, provider catalogue, configuration, document extraction."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter

from app.agents.scoring import load_scoring_config, weights_for
from app.api.schemas import FinanceCalcIn, LegalPackIn, TaxCalcIn
from app.calc.finance import FinanceInputs, analyse, load_cost_assumptions
from app.calc.tax import BuyerProfile, calculate_transaction_tax, load_tax_config
from app.core.config import get_settings
from app.domain.enums import DataStatus, Strategy
from app.domain.provenance import DataPoint
from app.llm.client import LLMClient
from app.providers.registry import CATALOGUE

router = APIRouter(tags=["tools"])


def _user(v: float | None) -> DataPoint | None:
    return None if v is None else DataPoint(value=v, status=DataStatus.USER_INPUT, source="user", confidence=1.0)


@router.post("/calc/finance", summary="Run the three-scenario financial model on your own inputs")
def calc_finance(body: FinanceCalcIn):
    inp = FinanceInputs(
        purchase_price=body.purchase_price, nation=body.nation, strategy=body.strategy, tenure=body.tenure,
        buyer=BuyerProfile(**body.buyer.model_dump()), is_auction=body.is_auction,
        monthly_rent=_user(body.monthly_rent), service_charge_annual=_user(body.service_charge_annual),
        ground_rent_annual=_user(body.ground_rent_annual), refurb_cost=_user(body.refurb_cost),
        lease_extension_cost=_user(body.lease_extension_cost), post_refurb_value=_user(body.post_refurb_value),
        hmo_rooms=body.hmo_rooms, selective_licensing=body.selective_licensing,
        completion_date=body.completion_date, overrides=body.overrides,
    )
    return analyse(inp).to_dict()


@router.post("/calc/tax", summary="SDLT / LBTT / LTT calculator")
def calc_tax(body: TaxCalcIn):
    return asdict(calculate_transaction_tax(body.price, body.nation, BuyerProfile(**body.buyer.model_dump()),
                                            body.completion_date))


@router.get("/providers", summary="Data provider catalogue with honest integration status")
def providers():
    s = get_settings()
    configured = {
        "listings": s.listing_providers, "sold": s.sold_providers, "rent": s.rent_providers, "epc": s.epc_providers,
        "flood": s.flood_providers, "planning": s.planning_providers, "geocode": s.geocoder, "hpi": s.hpi_provider,
    }
    return {
        "configured": configured,
        "catalogue": [
            {**{k: v for k, v in asdict(c.info).items()}, "capabilities": [x.value for x in c.info.capabilities],
             "coverage": [x.value for x in c.info.coverage]}
            for c in CATALOGUE.values()
        ],
    }


@router.get("/config", summary="Active scoring, cost and tax configuration")
def config():
    sc = load_scoring_config()
    return {
        "scoring": sc,
        "effective_weights": {s.value: weights_for(s, sc) for s in Strategy},
        "cost_assumptions": load_cost_assumptions(),
        "tax_rates": load_tax_config(),
        "llm_enabled": LLMClient().enabled,
    }


@router.post("/documents/legal-pack/extract", summary="Extract facts from an auction legal pack or lease text")
def extract_legal_pack(body: LegalPackIn):
    res = LLMClient().extract_legal_pack(body.text)
    return {**res.model_dump(), "status": "estimated",
            "notice": "Automated extraction. A solicitor must verify every finding."}
