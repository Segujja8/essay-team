"""Agent 2 - Comparable Sales Analyst (deterministic).

Finds comparable sold properties, time-adjusts them with a house price index, weights them by
similarity, and estimates fair market value with a range and a confidence score. Also estimates
market rent from rental evidence (used by the Financial Analyst).

Method summary
--------------
1. Pull sales within an expanding radius (0.5 -> 1 -> 2 -> 3 miles) and look-back window
   (18 -> 36 months) until enough candidates exist.
2. Keep sales in the same property-type group (flat/maisonette vs house) and drop new builds
   unless the subject is new.
3. Time-adjust each price with the HPI for the subject's region (if available).
4. Weight each comparable by distance, recency, bedroom match, floor-area similarity, exact type
   and tenure match.
5. Remove outliers with a median-absolute-deviation filter on adjusted £/sqm (or price).
6. Value = weighted median £/sqm x subject floor area when areas are known; otherwise weighted
   median adjusted price of comparables with similar bedrooms. Range = weighted P25-P75.
7. Confidence combines sample size, dispersion, distance, recency, method and HPI availability.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from app.domain.enums import DataStatus, PropertyType, Tenure
from app.domain.geo import haversine_miles
from app.domain.models import GeoPoint, Listing, RentalEvidence, SoldTransaction
from app.domain.provenance import DataPoint
from app.providers.base import HpiProvider, RentProvider, SoldPriceProvider

FLAT_TYPES = {PropertyType.FLAT, PropertyType.MAISONETTE}
MIN_COMPS = 3
TARGET_COMPS = 8


@dataclass
class Comparable:
    transaction: SoldTransaction
    distance_miles: float | None
    months_ago: float
    adjusted_price: float
    hpi_adjusted: bool
    price_per_sqm: float | None
    weight: float
    excluded: bool = False
    exclusion_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        t = self.transaction
        return {
            "transaction_id": t.transaction_id,
            "source": t.source,
            "address": t.address,
            "postcode": t.postcode,
            "price": t.price,
            "date": t.date.isoformat(),
            "property_type": t.property_type,
            "tenure": t.tenure,
            "bedrooms": t.bedrooms,
            "floor_area_sqm": t.floor_area_sqm,
            "distance_miles": round(self.distance_miles, 2) if self.distance_miles is not None else None,
            "months_ago": round(self.months_ago, 1),
            "adjusted_price": round(self.adjusted_price),
            "hpi_adjusted": self.hpi_adjusted,
            "price_per_sqm": round(self.price_per_sqm) if self.price_per_sqm else None,
            "weight": round(self.weight, 3),
            "excluded": self.excluded,
            "exclusion_reason": self.exclusion_reason,
            "is_synthetic": t.is_synthetic,
        }


@dataclass
class ValuationResult:
    fair_value: DataPoint[float]
    low: float | None
    high: float | None
    price_per_sqm: float | None
    method: str
    confidence: float
    discount_pct: float | None  # (fair value - asking) / fair value * 100; positive = below market
    comparables: list[Comparable]
    search_radius_miles: float
    lookback_months: int
    flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "fair_value": self.fair_value.model_dump(mode="json"),
            "low": self.low,
            "high": self.high,
            "price_per_sqm": self.price_per_sqm,
            "method": self.method,
            "confidence": round(self.confidence, 3),
            "discount_pct": self.discount_pct,
            "search_radius_miles": self.search_radius_miles,
            "lookback_months": self.lookback_months,
            "n_used": sum(1 for c in self.comparables if not c.excluded),
            "flags": self.flags,
            "comparables": [c.to_dict() for c in self.comparables],
        }


@dataclass
class RentEstimate:
    monthly_rent: DataPoint[float]
    low: float | None
    high: float | None
    n_evidence: int
    flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "monthly_rent": self.monthly_rent.model_dump(mode="json"),
            "low": self.low,
            "high": self.high,
            "n_evidence": self.n_evidence,
            "flags": self.flags,
        }


def weighted_quantile(values: list[float], weights: list[float], q: float) -> float:
    pairs = sorted(zip(values, weights, strict=True))
    total = sum(w for _, w in pairs)
    if total <= 0:
        return statistics.median(values)
    cum = 0.0
    for v, w in pairs:
        cum += w
        if cum / total >= q:
            return v
    return pairs[-1][0]


def _months_between(a: date, b: date) -> float:
    return (b - a).days / 30.4375


def _type_group(t: PropertyType) -> str:
    return "flat" if t in FLAT_TYPES else "house"


class ComparableSalesAnalyst:
    name = "comparable_sales_analyst"

    def __init__(self, sold: list[SoldPriceProvider], hpi: HpiProvider | None, today: date | None = None) -> None:
        self.sold = sold
        self.hpi = hpi
        self.today = today or date.today()

    # ------------------------------------------------------------------ candidates
    def _fetch(self, listing: Listing, radius: float, months: int) -> list[SoldTransaction]:
        since = self.today - timedelta(days=int(months * 30.4375))
        out: list[SoldTransaction] = []
        for p in self.sold:
            if listing.nation not in p.info.coverage:
                continue
            out.extend(p.sold_near(postcode=listing.postcode, location=listing.location, radius_miles=radius,
                                   since=since))
        seen, unique = set(), []
        for t in out:
            if t.transaction_id not in seen:
                seen.add(t.transaction_id)
                unique.append(t)
        return unique

    def _filter(self, listing: Listing, txs: list[SoldTransaction]) -> list[SoldTransaction]:
        group = _type_group(listing.property_type)
        return [t for t in txs if _type_group(t.property_type) == group and not t.new_build]

    def value(self, listing: Listing, region: str | None) -> ValuationResult:
        flags: list[str] = []
        radius, months, cands = 0.5, 18, []
        for radius, months in [(0.5, 18), (1.0, 18), (1.0, 36), (2.0, 36), (3.0, 36)]:
            cands = self._filter(listing, self._fetch(listing, radius, months))
            if len(cands) >= TARGET_COMPS:
                break
        if listing.location is None:
            flags.append("Subject has no coordinates; comparables limited to postcode district.")
        if not any(listing.nation in p.info.coverage for p in self.sold):
            flags.append(f"No configured sold-price source covers {listing.nation.value}.")

        subject_area = listing.floor_area_sqm.value if listing.floor_area_sqm and listing.floor_area_sqm.known else None
        comps = [self._score(listing, t, region, subject_area) for t in cands]
        comps.sort(key=lambda c: c.weight, reverse=True)
        comps = comps[:25]
        self._remove_outliers(comps)
        used = [c for c in comps if not c.excluded]
        asking = float(listing.asking_price.value) if listing.asking_price.known else None

        if len(used) < MIN_COMPS:
            flags.append(f"Insufficient comparables ({len(used)} < {MIN_COMPS}); no valuation produced.")
            return ValuationResult(
                fair_value=DataPoint.missing(self.name, "insufficient comparable sales"),
                low=None, high=None, price_per_sqm=None, method="none", confidence=0.0, discount_pct=None,
                comparables=comps, search_radius_miles=radius, lookback_months=months, flags=flags,
            )

        with_area = [c for c in used if c.price_per_sqm is not None]
        if subject_area and len(with_area) >= MIN_COMPS:
            method = "price_per_sqm"
            vals = [c.price_per_sqm for c in with_area]
            ws = [c.weight for c in with_area]
            ppsqm = weighted_quantile(vals, ws, 0.5)
            value = ppsqm * subject_area
            low = weighted_quantile(vals, ws, 0.25) * subject_area
            high = weighted_quantile(vals, ws, 0.75) * subject_area
            sample = with_area
        else:
            method = "adjusted_price"
            if not subject_area:
                flags.append("Subject floor area unknown; valued on adjusted prices (less precise).")
            sample = used
            if listing.bedrooms is not None:
                same = [c for c in used if c.transaction.bedrooms is not None
                        and abs(c.transaction.bedrooms - listing.bedrooms) <= 0]
                if len(same) >= MIN_COMPS:
                    sample = same
                else:
                    flags.append("Few comparables with matching bedroom count; bedroom mix not controlled.")
            vals = [c.adjusted_price for c in sample]
            ws = [c.weight for c in sample]
            value = weighted_quantile(vals, ws, 0.5)
            low = weighted_quantile(vals, ws, 0.25)
            high = weighted_quantile(vals, ws, 0.75)
            ppsqm = None

        confidence = self._confidence(sample, value, low, high, method)
        if not any(c.hpi_adjusted for c in sample):
            flags.append("No house price index available; comparable prices not time-adjusted.")
        if any(c.transaction.is_synthetic for c in sample):
            flags.append("Valuation uses SYNTHETIC comparables (mock data).")
        spread = (high - low) / value if value else 1
        if spread > 0.3:
            flags.append(f"Wide valuation range ({spread:.0%} of value); comparables are inconsistent.")
        if listing.sale_method.value == "auction":
            flags.append("Auction guide prices are often set below expected sale price; discount may be overstated.")

        status = DataStatus.SYNTHETIC if any(c.transaction.is_synthetic for c in sample) else DataStatus.ESTIMATED
        fv = DataPoint(value=round(value, -2), status=status, source=f"{self.name}:{method}", confidence=confidence,
                       note=f"{len(sample)} comparables within {radius} miles / {months} months")
        discount = (value - asking) / value * 100 if asking and value else None
        return ValuationResult(
            fair_value=fv, low=round(low, -2), high=round(high, -2), price_per_sqm=round(ppsqm) if ppsqm else None,
            method=method, confidence=confidence, discount_pct=round(discount, 2) if discount is not None else None,
            comparables=comps, search_radius_miles=radius, lookback_months=months, flags=flags,
        )

    def _score(self, listing: Listing, t: SoldTransaction, region: str | None, subject_area: float | None) -> Comparable:
        dist = haversine_miles(listing.location, t.location) if listing.location and t.location else None
        months_ago = _months_between(t.date, self.today)
        adjusted, hpi_ok = float(t.price), False
        if self.hpi and region:
            adj = self.hpi.adjust(t.price, region, t.date, self.today)
            if adj is not None:
                adjusted, hpi_ok = adj, True
        ppsqm = adjusted / t.floor_area_sqm if t.floor_area_sqm else None

        w = 1.0
        w *= 1 / (1 + (dist if dist is not None else 1.5) / 0.5)  # halves at 0.5 miles
        w *= 1 / (1 + months_ago / 12)
        if listing.bedrooms is not None and t.bedrooms is not None:
            w *= 1 / (1 + abs(listing.bedrooms - t.bedrooms))
        elif t.bedrooms is None:
            w *= 0.8
        if subject_area and t.floor_area_sqm:
            w *= 1 / (1 + abs(subject_area - t.floor_area_sqm) / subject_area * 3)
        if t.property_type != listing.property_type:
            w *= 0.7
        if listing.tenure != Tenure.UNKNOWN and t.tenure != listing.tenure:
            w *= 0.7
        return Comparable(t, dist, months_ago, adjusted, hpi_ok, ppsqm, w)

    @staticmethod
    def _remove_outliers(comps: list[Comparable]) -> None:
        key = (lambda c: c.price_per_sqm) if sum(c.price_per_sqm is not None for c in comps) >= 5 else (
            lambda c: c.adjusted_price)
        vals = [key(c) for c in comps if key(c) is not None]
        if len(vals) < 5:
            return
        med = statistics.median(vals)
        mad = statistics.median(abs(v - med) for v in vals) or 1e-9
        for c in comps:
            v = key(c)
            if v is not None and abs(v - med) / (1.4826 * mad) > 3.0:
                c.excluded, c.exclusion_reason = True, "outlier (>3 robust SD from median)"

    def _confidence(self, sample: list[Comparable], value: float, low: float, high: float, method: str) -> float:
        n_score = min(1.0, len(sample) / TARGET_COMPS)
        spread = (high - low) / value if value else 1.0
        dispersion_score = max(0.0, 1 - spread / 0.4)
        dists = [c.distance_miles for c in sample if c.distance_miles is not None]
        dist_score = max(0.0, 1 - statistics.mean(dists) / 3) if dists else 0.3
        recency_score = max(0.0, 1 - statistics.mean(c.months_ago for c in sample) / 36)
        method_score = 1.0 if method == "price_per_sqm" else 0.6
        hpi_score = 1.0 if all(c.hpi_adjusted for c in sample) else 0.6
        score = (0.25 * n_score + 0.25 * dispersion_score + 0.15 * dist_score + 0.15 * recency_score
                 + 0.1 * method_score + 0.1 * hpi_score)
        return round(max(0.0, min(1.0, score)), 3)

    # ------------------------------------------------------------------ rent
    def estimate_rent(self, listing: Listing, rent_providers: list[RentProvider]) -> RentEstimate:
        flags: list[str] = []
        evidence: list[RentalEvidence] = []
        for radius in (0.5, 1.0, 2.0, 3.0):
            evidence = []
            for p in rent_providers:
                if listing.nation not in p.info.coverage:
                    continue
                evidence += p.rental_evidence(postcode=listing.postcode, location=listing.location,
                                              radius_miles=radius, bedrooms=listing.bedrooms,
                                              property_type=listing.property_type)
            if len(evidence) >= 5:
                break
        group = _type_group(listing.property_type)
        same_group = [e for e in evidence if e.property_type is None or _type_group(e.property_type) == group]
        if len(same_group) >= 3:
            evidence = same_group
        if listing.bedrooms is None:
            flags.append("Bedroom count unknown; rent evidence not matched on size.")
        if len(evidence) < 3:
            flags.append(f"Insufficient rental evidence ({len(evidence)}); no rent estimate produced.")
            return RentEstimate(DataPoint.missing("rent_estimator", "insufficient rental evidence"), None, None,
                                len(evidence), flags)
        rents = sorted(e.monthly_rent for e in evidence)
        med = statistics.median(rents)
        q = statistics.quantiles(rents, n=4) if len(rents) >= 4 else [rents[0], med, rents[-1]]
        spread = (q[2] - q[0]) / med if med else 1
        conf = round(min(1.0, len(rents) / 10) * 0.5 + max(0.0, 1 - spread / 0.5) * 0.3
                     + (0.2 if all(e.kind == "achieved" for e in evidence) else 0.1), 3)
        if all(e.kind == "listing" for e in evidence):
            flags.append("Based on advertised (not achieved) rents.")
        synthetic = any(e.is_synthetic for e in evidence)
        if synthetic:
            flags.append("Rent estimate uses SYNTHETIC evidence (mock data).")
        status = DataStatus.SYNTHETIC if synthetic else DataStatus.ESTIMATED
        sources = sorted({e.source for e in evidence})
        dp = DataPoint(value=float(round(med, -1)), status=status, source="rent_estimator:" + "+".join(sources),
                       confidence=conf, note=f"median of {len(rents)} rental observations")
        return RentEstimate(dp, float(q[0]), float(q[2]), len(rents), flags)
