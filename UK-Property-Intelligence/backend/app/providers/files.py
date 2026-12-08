"""File-based providers for data the user is licensed to use (functional).

These let you plug in exports from a licensed listings feed or rental dataset without
scraping. Each row must carry the name of its original source for attribution.

Listings CSV columns (header required):
  source_name, listing_id, url, address, postcode, nation, lat, lon, property_type, bedrooms,
  bathrooms, floor_area_sqm, tenure, lease_years_remaining, asking_price, previous_asking_price,
  sale_method, auction_date, service_charge_annual, ground_rent_annual, ground_rent_review,
  epc_rating, description, first_seen_at
  (empty cells = missing; never fill them with guesses)

Rents CSV columns:
  source_name, monthly_rent, bedrooms, property_type, postcode, lat, lon, observed_on, kind
"""

from __future__ import annotations

import csv
from datetime import UTC, date, datetime
from pathlib import Path

from app.core.config import get_settings
from app.core.errors import ProviderNotConfigured
from app.domain.enums import DataStatus, Nation, PropertyType, SaleMethod, Tenure
from app.domain.geo import haversine_miles
from app.domain.models import GeoPoint, Listing, PriceEvent, RentalEvidence, SearchCriteria
from app.domain.provenance import DataPoint
from app.providers.base import Capability, IntegrationStatus, ListingProvider, ProviderInfo, RentProvider


def _num(v: str | None, cast=float):
    if v is None or str(v).strip() == "":
        return None
    return cast(float(v)) if cast is int else cast(v)


def _rep(v, source: str, conf: float = 0.6) -> DataPoint | None:
    if v is None:
        return None
    return DataPoint(value=v, status=DataStatus.REPORTED, source=source, confidence=conf,
                     note="As stated in listing data; not independently verified")


class CsvListingProvider(ListingProvider):
    info = ProviderInfo(
        key="csv_listings",
        name="Listings CSV import (licensed feed export)",
        capabilities=(Capability.LISTINGS,),
        status=IntegrationStatus.FUNCTIONAL,
        coverage=tuple(Nation),
        licence="Whatever licence governs the supplied file; the user is responsible for rights to use it",
    )

    def __init__(self, path: Path | None = None) -> None:
        p = path or get_settings().listings_csv_path
        if not p:
            raise ProviderNotConfigured("Set UKPI_LISTINGS_CSV_PATH to use the CSV listings provider")
        self.path = Path(p)

    def search(self, criteria: SearchCriteria, centre: GeoPoint | None) -> list[Listing]:
        out: list[Listing] = []
        retrieved = datetime.fromtimestamp(self.path.stat().st_mtime, UTC)
        with self.path.open(newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                src = f"csv:{row.get('source_name') or 'unknown'}"
                lat, lon = _num(row.get("lat")), _num(row.get("lon"))
                loc = GeoPoint(lat=lat, lon=lon) if lat is not None and lon is not None else None
                if centre and loc and haversine_miles(centre, loc) > criteria.radius_miles:
                    continue
                price = _num(row.get("asking_price"), int)
                if price is None:
                    continue
                history = []
                prev = _num(row.get("previous_asking_price"), int)
                seen = row.get("first_seen_at") or None
                if prev and seen:
                    history.append(PriceEvent(price=prev, observed_at=seen, source=src))
                    history.append(PriceEvent(price=price, observed_at=retrieved, source=src))
                out.append(Listing(
                    provider=self.info.key,
                    provider_listing_id=row["listing_id"],
                    url=row.get("url") or None,
                    address=row["address"],
                    postcode=row["postcode"],
                    nation=Nation(row.get("nation") or "england"),
                    location=loc,
                    property_type=PropertyType(row.get("property_type") or "other"),
                    bedrooms=_num(row.get("bedrooms"), int),
                    bathrooms=_num(row.get("bathrooms"), int),
                    floor_area_sqm=_rep(_num(row.get("floor_area_sqm")), src),
                    tenure=Tenure(row.get("tenure") or "unknown"),
                    lease_years_remaining=_rep(_num(row.get("lease_years_remaining"), int), src),
                    asking_price=DataPoint(value=price, status=DataStatus.REPORTED, source=src, confidence=0.9,
                                           retrieved_at=retrieved),
                    price_history=history,
                    sale_method=SaleMethod(row.get("sale_method") or "unknown"),
                    auction_date=row.get("auction_date") or None,
                    service_charge_annual=_rep(_num(row.get("service_charge_annual")), src),
                    ground_rent_annual=_rep(_num(row.get("ground_rent_annual")), src),
                    ground_rent_review=row.get("ground_rent_review") or None,
                    epc_rating=_rep(row.get("epc_rating") or None, src),
                    description=row.get("description") or None,
                    first_seen_at=seen,
                ))
        return out


class CsvRentProvider(RentProvider):
    info = ProviderInfo(
        key="csv_rents",
        name="Rental evidence CSV import (licensed dataset export)",
        capabilities=(Capability.RENT,),
        status=IntegrationStatus.FUNCTIONAL,
        coverage=tuple(Nation),
        licence="Whatever licence governs the supplied file",
    )

    def __init__(self, path: Path | None = None) -> None:
        p = path or get_settings().rents_csv_path
        if not p:
            raise ProviderNotConfigured("Set UKPI_RENTS_CSV_PATH to use the CSV rent provider")
        self.path = Path(p)

    def rental_evidence(self, *, postcode, location, radius_miles, bedrooms, property_type) -> list[RentalEvidence]:
        retrieved = datetime.fromtimestamp(self.path.stat().st_mtime, UTC)
        out = []
        with self.path.open(newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                lat, lon = _num(row.get("lat")), _num(row.get("lon"))
                if location and lat is not None and lon is not None:
                    if haversine_miles(location, GeoPoint(lat=lat, lon=lon)) > radius_miles:
                        continue
                beds = _num(row.get("bedrooms"), int)
                if bedrooms is not None and beds != bedrooms:
                    continue
                rent = _num(row.get("monthly_rent"), int)
                if rent is None:
                    continue
                out.append(RentalEvidence(
                    source=f"csv:{row.get('source_name') or 'unknown'}",
                    monthly_rent=rent,
                    bedrooms=beds,
                    property_type=PropertyType(row["property_type"]) if row.get("property_type") else None,
                    postcode=row.get("postcode") or None,
                    observed_on=date.fromisoformat(row["observed_on"]),
                    kind=row.get("kind") or "listing",
                    retrieved_at=retrieved,
                ))
        return out
