"""Orchestrator: runs Agents 1-5 for a search and returns ranked, explainable analyses.

Agent 6 (reporting/monitoring) consumes the output; persistence is handled by the service layer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.agents.comparables import ComparableSalesAnalyst, RentEstimate, ValuationResult
from app.agents.financial import FinancialAnalyst, FinancialResult
from app.agents.finder import FinderResult, FoundListing, PropertyFinder
from app.agents.risk import PropertyRiskAnalyst, RiskAssessment
from app.agents.scoring import InvestmentScoringAgent, ScoreResult, ScoringInputs
from app.calc.tax import BuyerProfile
from app.core.errors import AppError
from app.core.logging import get_logger
from app.domain.enums import Scenario, Strategy
from app.domain.models import Listing, SearchCriteria
from app.llm.client import ExtractionResult, LLMClient
from app.providers.base import GeocodeResult
from app.providers.registry import ProviderSet

log = get_logger(__name__)

ENGINE_VERSION = "0.1.0"


@dataclass
class AnalysisOptions:
    buyer: BuyerProfile = field(default_factory=BuyerProfile)
    cost_overrides: dict[str, Any] = field(default_factory=dict)
    weight_override: dict[str, float] | None = None
    user_inputs: dict[str, dict[str, float]] = field(default_factory=dict)  # keyed by provider_listing_id
    legal_packs: dict[str, str] = field(default_factory=dict)  # provider_listing_id -> document text
    explain: bool = True


@dataclass
class PropertyAnalysis:
    listing: Listing
    finder_flags: list[str]
    duplicates: list[dict[str, Any]]
    price_reduction_pct: float | None
    geo: GeocodeResult | None
    valuation: ValuationResult
    rent: RentEstimate
    finance: FinancialResult
    risk: RiskAssessment
    score: ScoreResult
    hpi_cagr_pct: float | None
    explanation_method: str = "none"
    explanation: str = ""
    errors: list[str] = field(default_factory=list)

    @property
    def synthetic(self) -> bool:
        return self.listing.is_synthetic

    def summary(self) -> dict[str, Any]:
        r = self.finance.realistic
        p = self.finance.analysis.scenarios[Scenario.PESSIMISTIC]
        v = self.valuation
        return {
            "provider": self.listing.provider,
            "provider_listing_id": self.listing.provider_listing_id,
            "address": self.listing.address,
            "postcode": self.listing.postcode,
            "nation": self.listing.nation.value,
            "lat": self.listing.location.lat if self.listing.location else None,
            "lon": self.listing.location.lon if self.listing.location else None,
            "property_type": self.listing.property_type.value,
            "bedrooms": self.listing.bedrooms,
            "tenure": self.listing.tenure.value,
            "sale_method": self.listing.sale_method.value,
            "asking_price": self.listing.asking_price.value,
            "fair_value": v.fair_value.value,
            "value_low": v.low,
            "value_high": v.high,
            "valuation_confidence": v.confidence,
            "discount_pct": v.discount_pct,
            "monthly_rent": r.monthly_rent,  # rent used in the model (user figure if supplied)
            "rent_status": self.finance.rent.status.value if self.finance.rent else "missing",
            "gross_yield_pct": _r(r.gross_yield_pct),
            "net_yield_pct": _r(r.net_yield_pct),
            "monthly_cash_flow": _r(r.monthly_cash_flow),
            "pessimistic_monthly_cash_flow": _r(p.monthly_cash_flow),
            "cash_on_cash_pct": _r(r.cash_on_cash_pct),
            "total_cash_required": r.total_cash_required,
            "flip_profit": _r(r.flip_profit),
            "risk_score": round(self.risk.risk_score, 1),
            "score": round(self.score.investment_score, 1),
            "confidence": round(self.score.confidence_score, 1),
            "strategy": self.score.strategy.value,
            "price_reduction_pct": self.price_reduction_pct,
            "flags": self.finder_flags + v.flags[:2],
            "top_risks": self.risk.top_risks,
            "missing": self.finance.analysis.missing_inputs
            + [i.check for i in self.risk.items if i.status.value == "missing"],
            "synthetic": self.synthetic,
        }


def _r(v: float | None, nd: int = 2) -> float | None:
    return round(v, nd) if v is not None else None


@dataclass
class SearchOutcome:
    criteria: SearchCriteria
    analyses: list[PropertyAnalysis]
    excluded_counts: dict[str, int]
    provider_errors: list[dict[str, str]]
    synthetic: bool


class Orchestrator:
    def __init__(self, providers: ProviderSet, today: date | None = None, llm: LLMClient | None = None) -> None:
        self.providers = providers
        self.today = today or date.today()
        self.llm = llm or LLMClient()
        self.finder = PropertyFinder(providers)
        self.comps = ComparableSalesAnalyst(providers.sold, providers.hpi, today=self.today)
        self.risk = PropertyRiskAnalyst(providers)

    def run_search(self, criteria: SearchCriteria, options: AnalysisOptions | None = None) -> SearchOutcome:
        options = options or AnalysisOptions()
        fr: FinderResult = self.finder.find(criteria)
        excluded = dict(fr.excluded_counts)
        analyses: list[PropertyAnalysis] = []
        for f in fr.found:
            try:
                pa = self.analyse(f, criteria.strategy, options)
            except AppError as exc:
                log.warning("analysis_failed", listing=f.listing.provider_listing_id, error=exc.message)
                excluded["analysis_failed"] = excluded.get("analysis_failed", 0) + 1
                continue
            reason = self._post_filter(pa, criteria)
            if reason:
                excluded[reason] = excluded.get(reason, 0) + 1
                continue
            analyses.append(pa)
        analyses.sort(key=lambda a: (a.score.investment_score, a.score.confidence_score), reverse=True)
        if options.explain:
            for a in analyses:
                a.explanation_method, a.explanation = self.llm.explain(a.summary())
        return SearchOutcome(criteria, analyses, excluded, fr.provider_errors, fr.synthetic)

    @staticmethod
    def _post_filter(pa: PropertyAnalysis, c: SearchCriteria) -> str | None:
        if c.min_gross_yield_pct is not None:
            y = pa.finance.realistic.gross_yield_pct
            if y is None:
                return "yield_unknown"
            if y < c.min_gross_yield_pct:
                return "below_min_yield"
        if c.min_discount_pct is not None:
            d = pa.valuation.discount_pct
            if d is None:
                return "discount_unknown"
            if d < c.min_discount_pct:
                return "below_min_discount"
        return None

    def analyse(self, f: FoundListing, strategy: Strategy, options: AnalysisOptions) -> PropertyAnalysis:
        lst = f.listing
        errors: list[str] = []
        geo = None
        if self.providers.geocoder:
            try:
                geo = self.providers.geocoder.geocode(lst.postcode)
            except AppError as exc:
                errors.append(f"geocode: {exc.message}")
        if lst.location is None and geo is not None:
            lst = lst.model_copy(update={"location": geo.location})
        region = geo.region if geo else None

        valuation = self.comps.value(lst, region)
        rent = self.comps.estimate_rent(lst, self.providers.rent)

        user = options.user_inputs.get(lst.provider_listing_id, {})
        fin = FinancialAnalyst(options.buyer, options.cost_overrides).analyse(
            lst, strategy, valuation, rent, user_inputs=user)

        legal: ExtractionResult | None = None
        if lst.provider_listing_id in options.legal_packs:
            legal = self.llm.extract_legal_pack(options.legal_packs[lst.provider_listing_id])

        # None (not 0) when no rental source covers this nation: absence of a source is not low demand.
        has_rent_source = any(lst.nation in p.info.coverage for p in self.providers.rent)
        rent_count = rent.n_evidence if has_rent_source else None
        risk = self.risk.assess(
            lst, strategy, geo, fin.realistic.monthly_rent, rent_count,
            float(valuation.fair_value.value) if valuation.fair_value.known else None, legal)

        cagr = None
        if self.providers.hpi and region:
            try:
                cagr = self.providers.hpi.annual_growth_pct(region, self.today)
            except AppError as exc:
                errors.append(f"hpi: {exc.message}")
        sales_12m = sum(1 for c in valuation.comparables if not c.excluded and c.months_ago <= 12) \
            if valuation.comparables else None

        r = fin.realistic
        p = fin.analysis.scenarios[Scenario.PESSIMISTIC]
        score = InvestmentScoringAgent(weight_override=options.weight_override).score(ScoringInputs(
            strategy=strategy,
            discount_pct=valuation.discount_pct,
            valuation_confidence=valuation.confidence,
            gross_yield_pct=r.gross_yield_pct,
            monthly_cash_flow=r.monthly_cash_flow,
            pessimistic_monthly_cash_flow=p.monthly_cash_flow,
            flip_roi_pct=r.flip_roi_pct,
            finance_confidence=fin.confidence,
            rental_evidence_count=rent_count,
            rent_confidence=fin.rent.confidence if fin.rent else 0.0,
            risk_score=risk.risk_score,
            risk_coverage=risk.coverage,
            hpi_cagr_pct=cagr,
            sales_last_12m=sales_12m,
            synthetic=lst.is_synthetic,
        ))
        return PropertyAnalysis(
            listing=lst, finder_flags=f.flags, duplicates=f.duplicates, price_reduction_pct=f.price_reduction_pct,
            geo=geo, valuation=valuation, rent=rent, finance=fin, risk=risk, score=score, hpi_cagr_pct=cagr,
            errors=errors,
        )
