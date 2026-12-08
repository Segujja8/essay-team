"""Persist search outcomes: properties, listings, price history, provenance, analyses, alerts."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.pipeline import ENGINE_VERSION, PropertyAnalysis, SearchOutcome
from app.agents.reporting import full_report
from app.core.config import get_settings
from app.core.logging import get_logger
from app.db import models as m
from app.domain.enums import AlertType
from app.domain.geo import normalise_address, normalise_postcode
from app.domain.models import Listing as DomainListing
from app.domain.provenance import DataPoint

log = get_logger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


def upsert_property(db: Session, lst: DomainListing) -> m.Property:
    norm, pc = normalise_address(lst.address), normalise_postcode(lst.postcode)
    prop = db.scalar(select(m.Property).where(m.Property.address_normalised == norm, m.Property.postcode == pc))
    if prop is None:
        prop = m.Property(address=lst.address, address_normalised=norm, postcode=pc, nation=lst.nation.value,
                          property_type=lst.property_type.value, bedrooms=lst.bedrooms, tenure=lst.tenure.value,
                          is_synthetic=lst.is_synthetic)
        db.add(prop)
    if lst.location:
        prop.lat, prop.lon = lst.location.lat, lst.location.lon
    db.flush()
    return prop


def upsert_listing(db: Session, prop: m.Property, lst: DomainListing) -> tuple[m.Listing, int | None]:
    """Returns (listing row, previous asking price if it changed in this observation)."""
    row = db.scalar(select(m.Listing).where(m.Listing.provider == lst.provider,
                                            m.Listing.provider_listing_id == lst.provider_listing_id))
    price = int(lst.asking_price.value)
    previous: int | None = None
    if row is None:
        row = m.Listing(property_id=prop.id, provider=lst.provider, provider_listing_id=lst.provider_listing_id,
                        url=lst.url, asking_price=price, sale_method=lst.sale_method.value,
                        auction_date=lst.auction_date, is_synthetic=lst.is_synthetic,
                        first_seen_at=lst.first_seen_at or _now(), raw=lst.model_dump(mode="json"))
        db.add(row)
        db.flush()
        for ev in sorted(lst.price_history, key=lambda e: e.observed_at):
            db.add(m.ListingPrice(listing_id=row.id, price=ev.price, observed_at=ev.observed_at, source=ev.source))
        if not lst.price_history:
            db.add(m.ListingPrice(listing_id=row.id, price=price, observed_at=_now(), source=lst.provider))
    else:
        if row.asking_price != price:
            previous = row.asking_price
            db.add(m.ListingPrice(listing_id=row.id, price=price, observed_at=_now(), source=lst.provider))
            row.asking_price = price
        row.last_seen_at = _now()
        row.raw = lst.model_dump(mode="json")
        row.status = "active"
    db.flush()
    return row, previous


def _record(db: Session, prop_id: str, analysis_id: str, field: str, dp: DataPoint | None) -> None:
    if dp is None:
        return
    v = dp.value
    db.add(m.DataPointRecord(
        property_id=prop_id, analysis_id=analysis_id, field=field,
        value_num=float(v) if isinstance(v, int | float) else None,
        value_text=None if isinstance(v, int | float) or v is None else str(v),
        status=dp.status.value, source=dp.source, source_url=dp.source_url, retrieved_at=dp.retrieved_at,
        confidence=dp.confidence, note=dp.note,
    ))


def save_analysis(db: Session, a: PropertyAnalysis, run_id: str | None, rank: int | None) -> tuple[m.Analysis, int | None]:
    prop = upsert_property(db, a.listing)
    listing, previous_price = upsert_listing(db, prop, a.listing)
    s = a.summary()
    row = m.Analysis(
        run_id=run_id, property_id=prop.id, listing_id=listing.id, rank=rank, strategy=s["strategy"],
        investment_score=s["score"], confidence_score=s["confidence"], asking_price=int(s["asking_price"]),
        fair_value=s["fair_value"], discount_pct=s["discount_pct"], gross_yield_pct=s["gross_yield_pct"],
        monthly_cash_flow=s["monthly_cash_flow"], summary=s, report=full_report(a), engine_version=ENGINE_VERSION,
        is_synthetic=a.synthetic,
    )
    db.add(row)
    db.flush()
    lst = a.listing
    for field, dp in [
        ("asking_price", lst.asking_price),
        ("floor_area_sqm", lst.floor_area_sqm),
        ("lease_years_remaining", lst.lease_years_remaining),
        ("service_charge_annual", lst.service_charge_annual),
        ("ground_rent_annual", lst.ground_rent_annual),
        ("fair_value", a.valuation.fair_value),
        ("monthly_rent_estimate", a.rent.monthly_rent),
    ]:
        _record(db, prop.id, row.id, field, dp)
    return row, previous_price


def save_outcome(db: Session, outcome: SearchOutcome, saved: m.SavedSearch | None = None) -> m.SearchRun:
    run = m.SearchRun(saved_search_id=saved.id if saved else None,
                      criteria=outcome.criteria.model_dump(mode="json"), status="running",
                      synthetic=outcome.synthetic)
    db.add(run)
    db.flush()
    s = get_settings()
    for rank, a in enumerate(outcome.analyses, 1):
        row, previous = save_analysis(db, a, run.id, rank)
        if saved is not None:
            _alerts(db, saved, row, a, previous, s.alert_min_score, s.alert_min_price_drop_pct)
    run.status = "completed"
    run.finished_at = _now()
    run.n_results = len(outcome.analyses)
    run.excluded_counts = outcome.excluded_counts
    run.provider_errors = outcome.provider_errors
    if saved is not None:
        saved.last_run_at = run.finished_at
    db.commit()
    log.info("search_run_saved", run_id=run.id, results=run.n_results)
    return run


def _alerts(db: Session, saved: m.SavedSearch, row: m.Analysis, a: PropertyAnalysis, previous_price: int | None,
            default_min_score: float, default_drop_pct: float) -> None:
    min_score = saved.alert_min_score if saved.alert_min_score is not None else default_min_score
    min_drop = saved.alert_min_price_drop_pct if saved.alert_min_price_drop_pct is not None else default_drop_pct
    payload: dict[str, Any] = {"summary": row.summary}
    if previous_price and row.asking_price < previous_price:
        drop = (previous_price - row.asking_price) / previous_price * 100
        if drop >= min_drop:
            db.add(m.Alert(saved_search_id=saved.id, listing_id=row.listing_id, analysis_id=row.id,
                           alert_type=AlertType.PRICE_REDUCTION.value,
                           message=f"{a.listing.address}: price reduced {drop:.1f}% "
                                   f"(£{previous_price:,} -> £{row.asking_price:,})",
                           payload={**payload, "previous_price": previous_price, "drop_pct": round(drop, 2)}))
    if row.investment_score >= min_score:
        exists = db.scalar(select(m.Alert.id).where(m.Alert.saved_search_id == saved.id,
                                                    m.Alert.listing_id == row.listing_id,
                                                    m.Alert.alert_type == AlertType.NEW_OPPORTUNITY.value))
        if not exists:
            db.add(m.Alert(saved_search_id=saved.id, listing_id=row.listing_id, analysis_id=row.id,
                           alert_type=AlertType.NEW_OPPORTUNITY.value,
                           message=f"{a.listing.address}: scores {row.investment_score:.0f}/100 "
                                   f"(confidence {row.confidence_score:.0f}/100)"
                                   + (" [SYNTHETIC]" if row.is_synthetic else ""),
                           payload=payload))
