"""Mock provider backed by SYNTHETIC JSON files in data/mock (see scripts/generate_mock_data.py).

Every object it returns is flagged ``is_synthetic=True`` and every DataPoint has
status ``SYNTHETIC`` so mock values can never be mistaken for real market data.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from functools import cached_property
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.domain.enums import DataStatus, Nation, PropertyType, SaleMethod, Tenure
from app.domain.geo import haversine_miles, normalise_postcode, postcode_outward
from app.domain.models import (
    EpcRecord,
    FloodAssessment,
    GeoPoint,
    Listing,
    PlanningConstraint,
    PriceEvent,
    RentalEvidence,
    SearchCriteria,
    SoldTransaction,
)
from app.domain.provenance import DataPoint
from app.providers.base import (
    Capability,
    EpcProvider,
    FloodProvider,
    GeocodeResult,
    Geocoder,
    HpiProvider,
    IntegrationStatus,
    ListingProvider,
    PlanningProvider,
    ProviderInfo,
    RentProvider,
    SoldPriceProvider,
)

SRC = "mock"


def _dp(value: Any, confidence: float = 0.5) -> DataPoint | None:
    if value is None:
        return None
    return DataPoint(value=value, status=DataStatus.SYNTHETIC, source=SRC, confidence=confidence,
                     note="Synthetic development data")


class MockProvider(
    ListingProvider, SoldPriceProvider, RentProvider, EpcProvider, FloodProvider, PlanningProvider, Geocoder,
    HpiProvider,
):
    info = ProviderInfo(
        key="mock",
        name="Synthetic mock data",
        capabilities=tuple(Capability),
        status=IntegrationStatus.FUNCTIONAL,
        coverage=tuple(Nation),
        licence="Synthetic; no real-world data",
        synthetic=True,
        notes="Deterministic fictional data (postcode area ZZ) for local development and tests.",
    )

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = data_dir or get_settings().mock_data_dir
        self.retrieved_at = datetime.now(UTC)

    def _load(self, name: str) -> list[dict[str, Any]]:
        with (self.data_dir / f"{name}.json").open() as fh:
            return json.load(fh)["items"]

    @cached_property
    def _listings(self) -> list[dict[str, Any]]:
        return self._load("listings")

    @cached_property
    def _sold(self) -> list[dict[str, Any]]:
        return self._load("sold")

    @cached_property
    def _rents(self) -> list[dict[str, Any]]:
        return self._load("rents")

    @cached_property
    def _epc(self) -> list[dict[str, Any]]:
        return self._load("epc")

    @cached_property
    def _hpi(self) -> dict[tuple[str, str], float]:
        return {(r["region"], r["month"]): r["index"] for r in self._load("hpi")}

    @cached_property
    def _geo(self) -> dict[str, dict[str, Any]]:
        return {g["prefix"]: g for g in self._load("geography")}

    # ---- geocoding
    def geocode(self, postcode: str) -> GeocodeResult | None:
        pc = normalise_postcode(postcode)
        g = self._geo.get(postcode_outward(pc)[:3])
        if not g:
            return None
        # Use a listing/sold record with this exact postcode if present, else the town centre.
        for rec in self._listings + self._sold:
            if rec["postcode"] == pc:
                loc = GeoPoint(lat=rec["lat"], lon=rec["lon"])
                break
        else:
            loc = GeoPoint(lat=g["lat"], lon=g["lon"])
        return GeocodeResult(postcode=pc, location=loc, nation=Nation(g["nation"]),
                             admin_district=g["admin_district"], region=g["region"], source=SRC)

    # ---- listings
    def search(self, criteria: SearchCriteria, centre: GeoPoint | None) -> list[Listing]:
        out = []
        for r in self._listings:
            loc = GeoPoint(lat=r["lat"], lon=r["lon"])
            if centre and haversine_miles(centre, loc) > criteria.radius_miles:
                continue
            out.append(self._to_listing(r))
        return out

    def _to_listing(self, r: dict[str, Any]) -> Listing:
        return Listing(
            provider=r["provider"],
            provider_listing_id=r["provider_listing_id"],
            url=r.get("url"),
            address=r["address"],
            postcode=r["postcode"],
            nation=Nation(r["nation"]),
            location=GeoPoint(lat=r["lat"], lon=r["lon"]),
            property_type=PropertyType(r["property_type"]),
            bedrooms=r.get("bedrooms"),
            bathrooms=r.get("bathrooms"),
            floor_area_sqm=_dp(r.get("floor_area_sqm"), 0.6),
            tenure=Tenure(r["tenure"]),
            lease_years_remaining=_dp(r.get("lease_years_remaining"), 0.5),
            asking_price=_dp(r["asking_price"], 0.9),
            price_history=[PriceEvent(**p) for p in r.get("price_history", [])],
            sale_method=SaleMethod(r.get("sale_method", "unknown")),
            auction_date=r.get("auction_date"),
            service_charge_annual=_dp(r.get("service_charge_annual"), 0.5),
            ground_rent_annual=_dp(r.get("ground_rent_annual"), 0.5),
            ground_rent_review=r.get("ground_rent_review"),
            description=r.get("description"),
            needs_refurbishment=r.get("needs_refurbishment"),
            first_seen_at=r.get("first_seen_at"),
            is_synthetic=True,
        )

    # ---- sold
    def sold_near(self, *, postcode, location, radius_miles, since, property_types=None) -> list[SoldTransaction]:
        out = []
        for r in self._sold:
            d = date.fromisoformat(r["date"])
            if d < since:
                continue
            loc = GeoPoint(lat=r["lat"], lon=r["lon"])
            if location and haversine_miles(location, loc) > radius_miles:
                continue
            if not location and postcode_outward(r["postcode"]) != postcode_outward(postcode):
                continue
            if property_types and PropertyType(r["property_type"]) not in property_types:
                continue
            out.append(SoldTransaction(
                source=SRC, transaction_id=r["transaction_id"], price=r["price"], date=d, postcode=r["postcode"],
                address=r["address"], property_type=PropertyType(r["property_type"]), tenure=Tenure(r["tenure"]),
                new_build=r["new_build"], location=loc, bedrooms=r.get("bedrooms"),
                floor_area_sqm=r.get("floor_area_sqm"), floor_area_source=r.get("floor_area_source"),
                retrieved_at=self.retrieved_at, is_synthetic=True,
            ))
        return out

    # ---- rents
    def rental_evidence(self, *, postcode, location, radius_miles, bedrooms, property_type) -> list[RentalEvidence]:
        out = []
        for r in self._rents:
            if location and haversine_miles(location, GeoPoint(lat=r["lat"], lon=r["lon"])) > radius_miles:
                continue
            if bedrooms is not None and r["bedrooms"] != bedrooms:
                continue
            out.append(RentalEvidence(
                source=SRC, monthly_rent=r["monthly_rent"], bedrooms=r["bedrooms"],
                property_type=PropertyType(r["property_type"]), postcode=r["postcode"],
                observed_on=date.fromisoformat(r["observed_on"]), kind=r["kind"],
                retrieved_at=self.retrieved_at, is_synthetic=True,
            ))
        return out

    # ---- EPC
    def by_postcode(self, postcode: str) -> list[EpcRecord]:
        pc = normalise_postcode(postcode)
        return [
            EpcRecord(source=SRC, lmk_key=r["lmk_key"], address=r["address"], postcode=r["postcode"],
                      current_rating=r["current_rating"], potential_rating=r.get("potential_rating"),
                      total_floor_area_sqm=r.get("total_floor_area_sqm"),
                      inspection_date=date.fromisoformat(r["inspection_date"]) if r.get("inspection_date") else None,
                      retrieved_at=self.retrieved_at, is_synthetic=True)
            for r in self._epc if r["postcode"] == pc
        ]

    # ---- flood
    def assess(self, location: GeoPoint) -> FloodAssessment:
        for z in self._load("flood"):
            if haversine_miles(location, GeoPoint(lat=z["lat"], lon=z["lon"])) * 1609.34 <= z["radius_m"]:
                return FloodAssessment(source=SRC, in_warning_area=z["in_warning_area"],
                                       long_term_risk=z["long_term_risk"], detail=z["detail"],
                                       retrieved_at=self.retrieved_at, is_synthetic=True)
        return FloodAssessment(source=SRC, in_warning_area=False, long_term_risk="very low",
                               detail="Outside synthetic flood zones", retrieved_at=self.retrieved_at,
                               is_synthetic=True)

    # ---- planning
    def constraints(self, location: GeoPoint) -> list[PlanningConstraint]:
        out = []
        for z in self._load("planning"):
            if haversine_miles(location, GeoPoint(lat=z["lat"], lon=z["lon"])) * 1609.34 <= z["radius_m"]:
                out.append(PlanningConstraint(source=SRC, kind=z["kind"], name=z["name"], reference=z["reference"],
                                              detail=z.get("detail"), retrieved_at=self.retrieved_at,
                                              is_synthetic=True))
        return out

    # ---- HPI
    def index(self, region: str, month: date) -> float | None:
        return self._hpi.get((region, month.replace(day=1).isoformat()))
