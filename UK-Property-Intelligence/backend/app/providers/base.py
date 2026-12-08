"""Provider interfaces and metadata.

Each external data source is wrapped in an adapter implementing one or more of the
capability interfaces below. Adapters declare an honest :class:`IntegrationStatus`
so the API/UI never presents an unfinished integration as working.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum

from app.domain.enums import Nation, PropertyType
from app.domain.models import (
    EpcRecord,
    FloodAssessment,
    GeoPoint,
    Listing,
    PlanningConstraint,
    RentalEvidence,
    SearchCriteria,
    SoldTransaction,
)


class IntegrationStatus(StrEnum):
    FUNCTIONAL = "functional"  # works end-to-end and is covered by tests
    IMPLEMENTED_UNVERIFIED = "implemented_unverified"  # coded to published API docs, tested against
    # recorded/fixture responses only, not yet verified against the live service
    NOT_IMPLEMENTED = "not_implemented"  # interface placeholder; raises ProviderNotImplemented


class Capability(StrEnum):
    LISTINGS = "listings"
    SOLD = "sold"
    RENT = "rent"
    EPC = "epc"
    FLOOD = "flood"
    PLANNING = "planning"
    GEOCODE = "geocode"
    HPI = "hpi"


@dataclass(frozen=True)
class ProviderInfo:
    key: str
    name: str
    capabilities: tuple[Capability, ...]
    status: IntegrationStatus
    coverage: tuple[Nation, ...]
    licence: str
    homepage: str | None = None
    requires_credentials: bool = False
    synthetic: bool = False
    notes: str = ""


@dataclass
class GeocodeResult:
    postcode: str
    location: GeoPoint
    nation: Nation
    admin_district: str | None = None
    region: str | None = None
    source: str = ""
    extra: dict = field(default_factory=dict)


class Provider(ABC):
    info: ProviderInfo


class ListingProvider(Provider):
    @abstractmethod
    def search(self, criteria: SearchCriteria, centre: GeoPoint | None) -> list[Listing]: ...


class SoldPriceProvider(Provider):
    @abstractmethod
    def sold_near(
        self,
        *,
        postcode: str,
        location: GeoPoint | None,
        radius_miles: float,
        since: date,
        property_types: list[PropertyType] | None = None,
    ) -> list[SoldTransaction]: ...


class RentProvider(Provider):
    @abstractmethod
    def rental_evidence(
        self,
        *,
        postcode: str,
        location: GeoPoint | None,
        radius_miles: float,
        bedrooms: int | None,
        property_type: PropertyType | None,
    ) -> list[RentalEvidence]: ...


class EpcProvider(Provider):
    @abstractmethod
    def by_postcode(self, postcode: str) -> list[EpcRecord]: ...


class FloodProvider(Provider):
    @abstractmethod
    def assess(self, location: GeoPoint) -> FloodAssessment: ...


class PlanningProvider(Provider):
    @abstractmethod
    def constraints(self, location: GeoPoint) -> list[PlanningConstraint]: ...


class Geocoder(Provider):
    @abstractmethod
    def geocode(self, postcode: str) -> GeocodeResult | None: ...


class HpiProvider(Provider):
    @abstractmethod
    def index(self, region: str, month: date) -> float | None:
        """House price index value for a region/LA and month (first day of month)."""

    #: The UK HPI is published roughly two months after the month it covers, so the latest
    #: months are often missing. Look back this many months for the nearest published value.
    max_lookback_months = 6

    def index_at_or_before(self, region: str, month: date) -> tuple[date, float] | None:
        m = month.replace(day=1)
        for _ in range(self.max_lookback_months + 1):
            v = self.index(region, m)
            if v is not None:
                return m, v
            m = (m.replace(day=1) - timedelta(days=1)).replace(day=1)
        return None

    def adjust(self, price: float, region: str, from_date: date, to_date: date) -> float | None:
        a = self.index_at_or_before(region, from_date)
        b = self.index_at_or_before(region, to_date)
        if a is None or b is None or a[1] <= 0:
            return None
        return price * b[1] / a[1]

    def annual_growth_pct(self, region: str, to_date: date, years: int = 5) -> float | None:
        b = self.index_at_or_before(region, to_date)
        if b is None:
            return None
        end = b[0]
        a = self.index(region, end.replace(year=end.year - years))
        if a is None or a <= 0:
            return None
        b_val = b[1]
        return ((b_val / a) ** (1 / years) - 1) * 100
