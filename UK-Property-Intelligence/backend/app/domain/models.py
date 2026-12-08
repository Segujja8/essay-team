"""Domain objects exchanged between providers and agents (not ORM models)."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field

from app.domain.enums import (
    Nation,
    PropertyType,
    SaleMethod,
    Strategy,
    Tenure,
)
from app.domain.provenance import DataPoint


class GeoPoint(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class PriceEvent(BaseModel):
    price: int
    observed_at: datetime
    source: str


class Listing(BaseModel):
    """A property currently offered for sale, as received from a listing provider."""

    provider: str
    provider_listing_id: str
    url: str | None = None
    address: str
    postcode: str
    nation: Nation
    location: GeoPoint | None = None
    property_type: PropertyType
    bedrooms: int | None = None
    bathrooms: int | None = None
    floor_area_sqm: DataPoint[float] | None = None
    tenure: Tenure = Tenure.UNKNOWN
    lease_years_remaining: DataPoint[int] | None = None
    asking_price: DataPoint[int]
    price_history: list[PriceEvent] = Field(default_factory=list)
    sale_method: SaleMethod = SaleMethod.UNKNOWN
    auction_date: date | None = None
    service_charge_annual: DataPoint[float] | None = None
    ground_rent_annual: DataPoint[float] | None = None
    ground_rent_review: str | None = None  # free text, e.g. "doubles every 25 years"
    description: str | None = None
    needs_refurbishment: bool | None = None
    epc_rating: DataPoint[str] | None = None
    first_seen_at: datetime | None = None
    is_synthetic: bool = False


class SoldTransaction(BaseModel):
    """A completed sale from a registry (HMLR PPD, RoS, etc.)."""

    source: str
    transaction_id: str
    price: int
    date: date
    postcode: str
    address: str
    property_type: PropertyType
    tenure: Tenure
    new_build: bool = False
    location: GeoPoint | None = None
    bedrooms: int | None = None  # not in HMLR PPD; may come from EPC join or licensed data
    floor_area_sqm: float | None = None  # typically joined from EPC register
    floor_area_source: str | None = None
    retrieved_at: datetime
    is_synthetic: bool = False


class RentalEvidence(BaseModel):
    source: str
    monthly_rent: int
    bedrooms: int | None
    property_type: PropertyType | None
    postcode: str | None
    observed_on: date
    kind: str = Field(description="'listing', 'achieved' or 'area_statistic'")
    retrieved_at: datetime
    is_synthetic: bool = False


class EpcRecord(BaseModel):
    source: str
    lmk_key: str | None = None
    address: str
    postcode: str
    current_rating: str
    potential_rating: str | None = None
    total_floor_area_sqm: float | None = None
    inspection_date: date | None = None
    retrieved_at: datetime
    is_synthetic: bool = False


class FloodAssessment(BaseModel):
    source: str
    in_warning_area: bool | None = None
    long_term_risk: str | None = None  # e.g. "very low" .. "high" from a long-term risk service
    detail: str | None = None
    retrieved_at: datetime
    is_synthetic: bool = False


class PlanningConstraint(BaseModel):
    source: str
    kind: str  # article_4_direction | conservation_area | listed_building | hmo_licensing ...
    name: str
    reference: str | None = None
    detail: str | None = None
    retrieved_at: datetime
    is_synthetic: bool = False


class SearchCriteria(BaseModel):
    min_price: int | None = Field(default=None, ge=0)
    max_price: int | None = Field(default=None, ge=0)
    postcode: str | None = None
    location_text: str | None = None
    radius_miles: float = Field(default=3.0, gt=0, le=50)
    property_types: list[PropertyType] = Field(default_factory=list)
    min_bedrooms: int | None = Field(default=None, ge=0)
    max_bedrooms: int | None = Field(default=None, ge=0)
    tenures: list[Tenure] = Field(default_factory=list)
    min_gross_yield_pct: float | None = Field(default=None, ge=0)
    min_discount_pct: float | None = Field(default=None)
    strategy: Strategy = Strategy.BUY_TO_LET
    include_auctions: bool = True
    auctions_only: bool = False
    refurbishment_only: bool = False
    nations: list[Nation] = Field(default_factory=list)
