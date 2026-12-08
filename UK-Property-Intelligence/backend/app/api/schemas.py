"""Request/response schemas for the REST API."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.domain.enums import Nation, PropertyType, SaleMethod, Strategy, Tenure
from app.domain.models import SearchCriteria


class BuyerIn(BaseModel):
    additional_property: bool = True
    first_time_buyer: bool = False
    non_uk_resident: bool = False
    company: bool = False


class AnalysisOptionsIn(BaseModel):
    buyer: BuyerIn = Field(default_factory=BuyerIn)
    cost_overrides: dict[str, Any] = Field(default_factory=dict,
                                           description="Same structure as config/cost_assumptions.yaml")
    weight_override: dict[str, float] | None = Field(None, description="Scoring weights by component")
    user_inputs: dict[str, dict[str, float]] = Field(
        default_factory=dict,
        description="Per provider_listing_id: monthly_rent, refurb_cost, post_refurb_value, service_charge_annual, "
                    "ground_rent_annual, lease_extension_cost",
    )
    legal_packs: dict[str, str] = Field(default_factory=dict, description="provider_listing_id -> document text")
    explain: bool = True


class ManualPropertyIn(BaseModel):
    """A property you found yourself. Leave anything you don't know blank: it is reported as missing."""

    address: str | None = Field(None, max_length=300, examples=["23 Example Street, Leeds"])
    postcode: str = Field(min_length=5, max_length=8, examples=["LS4 2BB"])
    nation: Nation | None = Field(None, description="Inferred from the postcode if omitted")
    property_type: PropertyType
    bedrooms: int | None = Field(None, ge=0, le=30)
    bathrooms: int | None = Field(None, ge=0, le=20)
    floor_area_sqm: float | None = Field(None, gt=0, le=5000)
    tenure: Tenure | None = None
    lease_years_remaining: int | None = Field(None, ge=0, le=999)
    asking_price: int = Field(gt=0, le=100_000_000)
    sale_method: SaleMethod | None = None
    auction_date: date | None = None
    url: str | None = Field(None, max_length=500)
    epc_rating: str | None = Field(None, pattern="^[A-Ga-g]$")
    needs_refurbishment: bool | None = None
    description: str | None = Field(None, max_length=5000)
    ground_rent_review: str | None = Field(None, max_length=300)
    # Your own figures (override estimates; marked user_input)
    monthly_rent: float | None = Field(None, gt=0)
    refurb_cost: float | None = Field(None, ge=0)
    post_refurb_value: float | None = Field(None, gt=0)
    service_charge_annual: float | None = Field(None, ge=0)
    ground_rent_annual: float | None = Field(None, ge=0)
    lease_extension_cost: float | None = Field(None, ge=0)
    legal_pack_text: str | None = Field(None, max_length=500_000, description="Pasted legal pack or lease text")


class PropertyAnalysisRequest(BaseModel):
    property: ManualPropertyIn
    strategy: Strategy = Strategy.BUY_TO_LET
    options: AnalysisOptionsIn = Field(default_factory=AnalysisOptionsIn)


class SearchRequest(BaseModel):
    criteria: SearchCriteria
    options: AnalysisOptionsIn = Field(default_factory=AnalysisOptionsIn)


class RunOut(BaseModel):
    id: str
    saved_search_id: str | None
    status: str
    started_at: datetime
    finished_at: datetime | None
    n_results: int
    excluded_counts: dict[str, Any]
    provider_errors: list[Any]
    synthetic: bool
    criteria: dict[str, Any]

    model_config = {"from_attributes": True}


class AnalysisRow(BaseModel):
    id: str
    run_id: str | None
    property_id: str
    rank: int | None
    created_at: datetime
    summary: dict[str, Any]

    model_config = {"from_attributes": True}


class SearchResponse(BaseModel):
    run: RunOut
    results: list[AnalysisRow]


class SavedSearchIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    criteria: SearchCriteria
    options: AnalysisOptionsIn = Field(default_factory=AnalysisOptionsIn)
    interval_minutes: int | None = Field(None, ge=15, description="Scheduled scan interval; null = manual")
    alert_min_score: float | None = Field(None, ge=0, le=100)
    alert_min_price_drop_pct: float | None = Field(None, ge=0, le=100)
    active: bool = True


class SavedSearchPatch(BaseModel):
    name: str | None = None
    criteria: SearchCriteria | None = None
    options: AnalysisOptionsIn | None = None
    interval_minutes: int | None = None
    alert_min_score: float | None = None
    alert_min_price_drop_pct: float | None = None
    active: bool | None = None


class SavedSearchOut(BaseModel):
    id: str
    name: str
    criteria: dict[str, Any]
    options: dict[str, Any]
    interval_minutes: int | None
    alert_min_score: float | None
    alert_min_price_drop_pct: float | None
    active: bool
    last_run_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class AlertOut(BaseModel):
    id: str
    saved_search_id: str | None
    listing_id: str | None
    analysis_id: str | None
    alert_type: str
    message: str
    created_at: datetime
    read_at: datetime | None

    model_config = {"from_attributes": True}


class FinanceCalcIn(BaseModel):
    purchase_price: int = Field(gt=0)
    nation: Nation
    strategy: Strategy = Strategy.BUY_TO_LET
    tenure: Tenure = Tenure.FREEHOLD
    buyer: BuyerIn = Field(default_factory=BuyerIn)
    is_auction: bool = False
    monthly_rent: float | None = Field(None, ge=0)
    service_charge_annual: float | None = Field(None, ge=0)
    ground_rent_annual: float | None = Field(None, ge=0)
    refurb_cost: float | None = Field(None, ge=0)
    lease_extension_cost: float | None = Field(None, ge=0)
    post_refurb_value: float | None = Field(None, ge=0)
    hmo_rooms: int | None = Field(None, ge=1)
    selective_licensing: bool | None = None
    completion_date: date | None = None
    overrides: dict[str, Any] = Field(default_factory=dict)


class TaxCalcIn(BaseModel):
    price: int = Field(ge=0)
    nation: Nation
    buyer: BuyerIn = Field(default_factory=BuyerIn)
    completion_date: date | None = None


class LegalPackIn(BaseModel):
    text: str = Field(min_length=1, max_length=2_000_000)
