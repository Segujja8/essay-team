"""Search service: builds providers, runs the agent pipeline and persists results."""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from functools import lru_cache
from typing import Any

from sqlalchemy.orm import Session

from app.agents.finder import FoundListing
from app.agents.pipeline import AnalysisOptions, Orchestrator, SearchOutcome
from app.calc.tax import BuyerProfile
from app.core.errors import ValidationFailed
from app.db import models as m
from app.domain.enums import DataStatus, Strategy
from app.domain.geo import nation_from_postcode, normalise_address, normalise_postcode
from app.domain.models import Listing, SearchCriteria
from app.domain.provenance import DataPoint
from app.providers.registry import ProviderSet, build_providers


@lru_cache
def default_providers() -> ProviderSet:
    return build_providers()


def options_from_dict(d: dict[str, Any] | None) -> AnalysisOptions:
    d = d or {}
    buyer = BuyerProfile(**d.get("buyer", {}))
    return AnalysisOptions(
        buyer=buyer,
        cost_overrides=d.get("cost_overrides", {}),
        weight_override=d.get("weight_override"),
        user_inputs=d.get("user_inputs", {}),
        legal_packs=d.get("legal_packs", {}),
        explain=d.get("explain", True),
    )


def run_and_save(
    db: Session,
    criteria: SearchCriteria,
    options: dict[str, Any] | None = None,
    saved: m.SavedSearch | None = None,
    providers: ProviderSet | None = None,
    today: date | None = None,
) -> tuple[m.SearchRun, SearchOutcome]:
    from app.services.persistence import save_outcome

    orch = Orchestrator(providers or default_providers(), today=today)
    outcome = orch.run_search(criteria, options_from_dict(options))
    run = save_outcome(db, outcome, saved)
    return run, outcome


MANUAL_PROVIDER = "manual"
# Figures the user may supply for one property; they override estimates and are marked user_input.
MANUAL_INPUT_FIELDS = ("monthly_rent", "refurb_cost", "post_refurb_value", "service_charge_annual",
                       "ground_rent_annual", "lease_extension_cost")


def manual_listing(prop: dict[str, Any]) -> Listing:
    """Build a Listing from details the user typed in. Every figure is marked as the user's input."""
    postcode = normalise_postcode(prop["postcode"])
    nation, _ = nation_from_postcode(postcode)
    if prop.get("nation"):
        nation = prop["nation"]
    address = prop.get("address") or postcode
    # Same address + postcode -> same id, so repeat analyses build a price/score history.
    pid = hashlib.sha1(f"{normalise_address(address)}|{postcode}".encode()).hexdigest()[:16]

    def dp(key: str, cast=float) -> DataPoint | None:
        v = prop.get(key)
        if v is None:
            return None
        return DataPoint(value=cast(v), status=DataStatus.USER_INPUT, source="user", confidence=0.9,
                         retrieved_at=datetime.now(UTC))

    price = dp("asking_price", int)
    if price is None:
        raise ValidationFailed("asking_price is required")
    return Listing(
        provider=MANUAL_PROVIDER, provider_listing_id=pid, url=prop.get("url"), address=address,
        postcode=postcode, nation=nation, property_type=prop["property_type"], bedrooms=prop.get("bedrooms"),
        bathrooms=prop.get("bathrooms"), floor_area_sqm=dp("floor_area_sqm"), tenure=prop.get("tenure") or "unknown",
        lease_years_remaining=dp("lease_years_remaining", int), asking_price=price,
        sale_method=prop.get("sale_method") or "unknown", auction_date=prop.get("auction_date"),
        service_charge_annual=dp("service_charge_annual"), ground_rent_annual=dp("ground_rent_annual"),
        ground_rent_review=prop.get("ground_rent_review"), description=prop.get("description"),
        needs_refurbishment=prop.get("needs_refurbishment"), epc_rating=dp("epc_rating", str),
        first_seen_at=datetime.now(UTC),
    )


def analyse_property_and_save(
    db: Session,
    prop: dict[str, Any],
    strategy: Strategy,
    options: dict[str, Any] | None = None,
    providers: ProviderSet | None = None,
    today: date | None = None,
) -> tuple[m.SearchRun, SearchOutcome]:
    """Run agents 2-6 on one property the user entered (no listing feed needed)."""
    from app.services.persistence import save_outcome

    lst = manual_listing(prop)
    opts = options_from_dict(options)
    supplied = {k: prop[k] for k in MANUAL_INPUT_FIELDS if prop.get(k) is not None}
    opts.user_inputs = {**opts.user_inputs, lst.provider_listing_id: {
        **opts.user_inputs.get(lst.provider_listing_id, {}), **supplied}}
    if prop.get("legal_pack_text"):
        opts.legal_packs = {**opts.legal_packs, lst.provider_listing_id: prop["legal_pack_text"]}

    orch = Orchestrator(providers or default_providers(), today=today)
    analysis = orch.analyse(FoundListing(lst, flags=["Entered manually"]), strategy, opts)
    if opts.explain:
        analysis.explanation_method, analysis.explanation = orch.llm.explain(analysis.summary())
    criteria = SearchCriteria(postcode=lst.postcode, strategy=strategy)
    ps = providers or default_providers()
    outcome = SearchOutcome(criteria, [analysis], {}, [], ps.synthetic)
    return save_outcome(db, outcome), outcome
