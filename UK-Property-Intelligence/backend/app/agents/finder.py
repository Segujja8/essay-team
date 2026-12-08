"""Agent 1 - Property Finder.

Queries every configured listing provider, geocodes the search centre, applies the user's
hard filters, de-duplicates cross-listed properties and flags price reductions, auctions and
refurbishment opportunities. Yield/discount filters are applied after analysis (they need the
Comparable Sales and Financial agents) by the pipeline.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.core.errors import AppError
from app.core.logging import get_logger
from app.domain.enums import SaleMethod
from app.domain.geo import haversine_miles, normalise_address, normalise_postcode
from app.domain.models import GeoPoint, Listing, SearchCriteria
from app.providers.registry import ProviderSet

log = get_logger(__name__)

REFURB_PATTERNS = [
    r"in need of (full )?(modernisation|refurbishment|renovation)",
    r"requires? (full )?(modernisation|refurbishment|renovation|updating)",
    r"cash buyers? only",
    r"fire damaged",
    r"project",
    r"renovation opportunity",
    r"sold as seen",
]


@dataclass
class FoundListing:
    listing: Listing
    duplicates: list[dict[str, Any]] = field(default_factory=list)
    price_reduction_pct: float | None = None
    price_reduction_amount: int | None = None
    flags: list[str] = field(default_factory=list)


@dataclass
class FinderResult:
    found: list[FoundListing]
    centre: GeoPoint | None
    excluded_counts: dict[str, int]
    provider_errors: list[dict[str, str]]
    synthetic: bool


def price_reduction(listing: Listing) -> tuple[int | None, float | None]:
    hist = sorted(listing.price_history, key=lambda p: p.observed_at)
    if len(hist) < 2:
        return None, None
    peak = max(p.price for p in hist)
    current = listing.asking_price.value if listing.asking_price.known else hist[-1].price
    if current < peak:
        return peak - current, round((peak - current) / peak * 100, 2)
    return None, None


def looks_like_refurb(listing: Listing) -> bool:
    if listing.needs_refurbishment:
        return True
    text = (listing.description or "").lower()
    return any(re.search(p, text) for p in REFURB_PATTERNS)


def _house_number(addr: str) -> str | None:
    m = re.match(r"^\s*(flat\s+\w+[, ]+)?(\d+[a-z]?)", addr.lower())
    return m.group(0).replace(" ", "") if m else None


def is_duplicate(a: Listing, b: Listing) -> bool:
    if a.provider == b.provider and a.provider_listing_id == b.provider_listing_id:
        return True
    same_pc = normalise_postcode(a.postcode) == normalise_postcode(b.postcode)
    same_shape = a.property_type == b.property_type and a.bedrooms == b.bedrooms
    if same_pc and normalise_address(a.address) == normalise_address(b.address):
        return True
    if same_pc and same_shape and _house_number(a.address) and _house_number(a.address) == _house_number(b.address):
        return True
    if a.location and b.location and same_shape:
        pa, pb = a.asking_price.value, b.asking_price.value
        close = haversine_miles(a.location, b.location) < 0.012  # ~20 m
        if close and pa and pb and abs(pa - pb) / max(pa, pb) < 0.05 and same_pc:
            return True
    return False


class PropertyFinder:
    name = "property_finder"

    def __init__(self, providers: ProviderSet) -> None:
        self.providers = providers

    def resolve_centre(self, criteria: SearchCriteria) -> GeoPoint | None:
        if criteria.postcode and self.providers.geocoder:
            g = self.providers.geocoder.geocode(criteria.postcode)
            if g:
                return g.location
        return None

    def find(self, criteria: SearchCriteria) -> FinderResult:
        centre = self.resolve_centre(criteria)
        raw: list[Listing] = []
        errors: list[dict[str, str]] = []
        for p in self.providers.listings:
            try:
                raw += p.search(criteria, centre)
            except AppError as exc:
                log.warning("listing_provider_failed", provider=p.info.key, error=exc.message)
                errors.append({"provider": p.info.key, "error": exc.message})

        excluded: dict[str, int] = {}

        def drop(reason: str) -> None:
            excluded[reason] = excluded.get(reason, 0) + 1

        kept: list[Listing] = []
        for lst in raw:
            price = lst.asking_price.value if lst.asking_price.known else None
            if criteria.postcode and centre is None and not normalise_postcode(lst.postcode).startswith(
                    normalise_postcode(criteria.postcode).split(" ")[0]):
                drop("outside_postcode_district")
                continue
            if criteria.location_text and criteria.location_text.lower() not in lst.address.lower():
                drop("location_text")
                continue
            if price is None:
                drop("no_asking_price")
                continue
            if criteria.min_price is not None and price < criteria.min_price:
                drop("below_min_price")
                continue
            if criteria.max_price is not None and price > criteria.max_price:
                drop("above_max_price")
                continue
            if criteria.property_types and lst.property_type not in criteria.property_types:
                drop("property_type")
                continue
            if criteria.min_bedrooms is not None and (lst.bedrooms is None or lst.bedrooms < criteria.min_bedrooms):
                drop("bedrooms_below_min_or_unknown")
                continue
            if criteria.max_bedrooms is not None and lst.bedrooms is not None and lst.bedrooms > criteria.max_bedrooms:
                drop("bedrooms_above_max")
                continue
            if criteria.tenures and lst.tenure not in criteria.tenures:
                drop("tenure")
                continue
            if criteria.nations and lst.nation not in criteria.nations:
                drop("nation")
                continue
            is_auction = lst.sale_method in (SaleMethod.AUCTION, SaleMethod.MODERN_AUCTION)
            if not criteria.include_auctions and is_auction:
                drop("auction_excluded")
                continue
            if criteria.auctions_only and not is_auction:
                drop("not_auction")
                continue
            if criteria.refurbishment_only and not looks_like_refurb(lst):
                drop("not_refurbishment")
                continue
            kept.append(lst)

        found: list[FoundListing] = []
        for lst in kept:
            match = next((f for f in found if is_duplicate(f.listing, lst)), None)
            if match:
                match.duplicates.append({"provider": lst.provider, "provider_listing_id": lst.provider_listing_id,
                                         "address": lst.address, "asking_price": lst.asking_price.value})
                if lst.asking_price.value < match.listing.asking_price.value:
                    match.flags.append(f"Listed elsewhere for less (£{lst.asking_price.value:,}).")
                drop("duplicate")
                continue
            amount, pct = price_reduction(lst)
            f = FoundListing(lst, price_reduction_amount=amount, price_reduction_pct=pct)
            if pct:
                f.flags.append(f"Price reduced {pct:.1f}% (£{amount:,}).")
            if lst.sale_method in (SaleMethod.AUCTION, SaleMethod.MODERN_AUCTION):
                f.flags.append("Auction listing.")
            if looks_like_refurb(lst):
                f.flags.append("Refurbishment opportunity.")
            found.append(f)
        for f in found:
            if f.duplicates:
                f.flags.append(f"Cross-listed {len(f.duplicates)} more time(s).")
        log.info("finder_complete", raw=len(raw), kept=len(found), excluded=excluded)
        return FinderResult(found, centre, excluded, errors, self.providers.synthetic)
