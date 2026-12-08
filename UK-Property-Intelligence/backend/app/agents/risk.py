"""Agent 4 - Property Risk Analyst.

Runs a fixed set of checks. Every check ALWAYS produces a :class:`RiskItem`, including when the
data is missing, so coverage is measurable. Missing data is reported with severity UNKNOWN and
is penalised in the risk score: missing information is never treated as low risk.

Not legal or survey advice: the output lists what to verify with a solicitor/surveyor.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from app.core.errors import AppError
from app.core.logging import get_logger
from app.domain.enums import DataStatus, Nation, PropertyType, RiskSeverity, SaleMethod, Strategy, Tenure
from app.domain.geo import normalise_address
from app.domain.models import EpcRecord, Listing
from app.llm.client import ExtractionResult
from app.providers.base import GeocodeResult
from app.providers.registry import ProviderSet

log = get_logger(__name__)

SEVERITY_PENALTY = {
    RiskSeverity.LOW: 3,
    RiskSeverity.MEDIUM: 10,
    RiskSeverity.HIGH: 22,
    RiskSeverity.CRITICAL: 40,
    RiskSeverity.UNKNOWN: 7,  # missing data is penalised, never rewarded
}


@dataclass
class RiskItem:
    check: str
    title: str
    severity: RiskSeverity | None  # None = checked, no issue found
    status: DataStatus
    detail: str
    source: str
    action: str | None = None


@dataclass
class RiskAssessment:
    items: list[RiskItem]
    risk_score: float  # 0 (very risky) - 100 (no identified risk, full data)
    coverage: float  # share of applicable checks with known data
    epc: dict[str, Any] | None = None
    legal_pack: dict[str, Any] | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "risk_score": round(self.risk_score, 1),
            "coverage": round(self.coverage, 3),
            "items": [asdict(i) for i in self.items],
            "epc": self.epc,
            "legal_pack": self.legal_pack,
            "notes": self.notes,
        }

    @property
    def top_risks(self) -> list[str]:
        order = [RiskSeverity.CRITICAL, RiskSeverity.HIGH, RiskSeverity.MEDIUM]
        ranked = sorted((i for i in self.items if i.severity in order), key=lambda i: order.index(i.severity))
        return [i.title for i in ranked[:4]]


STRUCTURAL_PATTERNS = {
    r"subsidence|underpinn": ("Subsidence / underpinning mentioned", RiskSeverity.HIGH),
    r"structural (issue|problem|movement|defect)": ("Structural defects mentioned", RiskSeverity.HIGH),
    r"non[- ]standard construction|concrete construction|pre[- ]?fab|steel[- ]frame|timber[- ]frame": (
        "Possible non-standard construction (mortgageability)", RiskSeverity.MEDIUM),
    r"japanese knotweed": ("Japanese knotweed mentioned", RiskSeverity.HIGH),
    r"fire damage": ("Fire damage", RiskSeverity.HIGH),
    r"cash buyers? only|unmortgageable|not suitable for mortgage": (
        "Marketed to cash buyers only (likely unmortgageable as is)", RiskSeverity.MEDIUM),
    r"damp|dry rot|wet rot": ("Damp/rot mentioned", RiskSeverity.MEDIUM),
    r"requires? (full )?(modernisation|refurbishment|renovation)|in need of": (
        "Refurbishment required (cost uncertainty)", RiskSeverity.MEDIUM),
}


class PropertyRiskAnalyst:
    name = "property_risk_analyst"

    def __init__(self, providers: ProviderSet) -> None:
        self.providers = providers

    def assess(
        self,
        listing: Listing,
        strategy: Strategy,
        geo: GeocodeResult | None,
        monthly_rent: float | None,
        rent_evidence_count: int | None,
        fair_value: float | None,
        legal_pack: ExtractionResult | None = None,
    ) -> RiskAssessment:
        items: list[RiskItem] = []
        notes: list[str] = []
        synthetic = listing.is_synthetic
        S = DataStatus.SYNTHETIC if synthetic else None

        def st(default: DataStatus) -> DataStatus:
            return S or default

        lp = legal_pack.findings if legal_pack else None
        is_leasehold = listing.tenure in (Tenure.LEASEHOLD, Tenure.SHARE_OF_FREEHOLD) or (
            lp is not None and lp.tenure in ("leasehold", "share of freehold"))
        is_flat = listing.property_type in (PropertyType.FLAT, PropertyType.MAISONETTE)

        # ---- tenure known?
        if listing.tenure == Tenure.UNKNOWN and not (lp and lp.tenure):
            items.append(RiskItem("tenure", "Tenure unknown", RiskSeverity.UNKNOWN, DataStatus.MISSING,
                                  "Freehold/leasehold status not provided.", "listing",
                                  "Confirm tenure from the title register."))

        # ---- leasehold checks
        if is_leasehold:
            lease = listing.lease_years_remaining.value if listing.lease_years_remaining and \
                listing.lease_years_remaining.known else (lp.lease_years_remaining if lp else None)
            lease_src = "listing" if listing.lease_years_remaining and listing.lease_years_remaining.known else (
                legal_pack.method if lp and lp.lease_years_remaining else "none")
            if lease is None:
                items.append(RiskItem("lease_length", "Lease length unknown", RiskSeverity.UNKNOWN, DataStatus.MISSING,
                                      "Remaining lease term not provided.", lease_src,
                                      "Obtain the lease and official copy of the register."))
            else:
                sev = (RiskSeverity.CRITICAL if lease < 70 else RiskSeverity.HIGH if lease < 80 else
                       RiskSeverity.MEDIUM if lease < 90 else RiskSeverity.LOW if lease < 100 else None)
                detail = f"{lease} years remaining."
                if lease < 80:
                    detail += (" Below 80 years, extension premiums rise sharply (marriage value under current "
                               "law; reforms in the Leasehold and Freehold Reform Act 2024 depend on commencement). "
                               "Many lenders restrict lending on short leases.")
                items.append(RiskItem("lease_length", f"Lease: {lease} years", sev, st(DataStatus.REPORTED), detail,
                                      lease_src, "Get a lease extension valuation." if sev else None))

            gr = listing.ground_rent_annual.value if listing.ground_rent_annual and listing.ground_rent_annual.known \
                else (lp.ground_rent_annual if lp else None)
            review = listing.ground_rent_review or (lp.ground_rent_review_terms if lp else None)
            if gr is None:
                items.append(RiskItem("ground_rent", "Ground rent unknown", RiskSeverity.UNKNOWN, DataStatus.MISSING,
                                      "Ground rent not provided.", "none", "Check the lease."))
            else:
                sev, why = None, [f"£{gr:,.0f} per year."]
                if review and re.search(r"doubl|rpi|escalat", review, re.I):
                    sev = RiskSeverity.HIGH
                    why.append(f"Escalation clause: '{review}'.")
                if gr > 250:
                    sev = max(sev or RiskSeverity.MEDIUM, RiskSeverity.MEDIUM, key=list(SEVERITY_PENALTY).index)
                    why.append("Over £250 (£1,000 in London) a tenancy may fall outside assured tenancy rules; "
                               "some lenders decline.")
                if fair_value and gr > fair_value * 0.001:
                    sev = RiskSeverity.HIGH
                    why.append("Ground rent exceeds 0.1% of value, a common lender red line.")
                items.append(RiskItem("ground_rent", "Ground rent terms", sev, st(DataStatus.REPORTED), " ".join(why),
                                      "listing", "Solicitor to review ground rent clauses." if sev else None))

            sc = listing.service_charge_annual.value if listing.service_charge_annual and \
                listing.service_charge_annual.known else (lp.service_charge_annual if lp else None)
            if sc is None:
                items.append(RiskItem("service_charge", "Service charge unknown", RiskSeverity.UNKNOWN,
                                      DataStatus.MISSING, "Service charge not provided; cash flow excludes it.",
                                      "none", "Request service charge accounts and budget (and any Section 20 notices)."))
            else:
                sev, detail = None, f"£{sc:,.0f} per year."
                if monthly_rent:
                    share = sc / (monthly_rent * 12)
                    detail += f" {share:.0%} of estimated gross rent."
                    sev = RiskSeverity.HIGH if share > 0.2 else RiskSeverity.MEDIUM if share > 0.12 else None
                elif sc > 3000:
                    sev = RiskSeverity.MEDIUM
                items.append(RiskItem("service_charge", "Service charge level", sev, st(DataStatus.REPORTED), detail,
                                      "listing", "Check for planned major works." if sev else None))

        # ---- building safety (flats)
        if is_flat:
            text = " ".join(filter(None, [listing.description] + (lp.building_safety_notes if lp else [])))
            if re.search(r"cladding|ews1|remediation|waking watch|building safety", text, re.I):
                items.append(RiskItem("building_safety", "Cladding / building safety issue mentioned",
                                      RiskSeverity.HIGH, st(DataStatus.REPORTED),
                                      "Documents mention cladding or remediation. Leaseholder protections under the "
                                      "Building Safety Act 2022 may apply but depend on facts.", "listing",
                                      "Obtain EWS1 / FRAEW, remediation status and leaseholder deed of certificate."))
            else:
                items.append(RiskItem("building_safety", "Building safety status unknown", RiskSeverity.UNKNOWN,
                                      DataStatus.MISSING, "No information on external wall system or fire safety.",
                                      "none", "Ask for block height, EWS1/FRAEW and fire risk assessment."))

        # ---- EPC
        epc = self._epc(listing)
        if epc is None:
            items.append(RiskItem("epc", "EPC rating unknown", RiskSeverity.UNKNOWN, DataStatus.MISSING,
                                  "No EPC found for this address.", "none", "Check the EPC register."))
        else:
            rating = epc["current_rating"]
            sev = None
            letting = strategy in (Strategy.BUY_TO_LET, Strategy.HMO, Strategy.BRR)
            if listing.nation in (Nation.ENGLAND, Nation.WALES) and letting:
                sev = (RiskSeverity.CRITICAL if rating in "FG" else RiskSeverity.MEDIUM if rating == "E" else
                       RiskSeverity.LOW if rating == "D" else None)
                detail = (f"EPC {rating}. Lettings in England & Wales need at least E unless exempt; the "
                          "government has proposed raising the minimum to C by 2030 - check current rules.")
            else:
                sev = RiskSeverity.MEDIUM if rating in "FG" else None
                detail = f"EPC {rating}. Minimum standards differ in {listing.nation.value.replace('_', ' ')}."
            items.append(RiskItem("epc", f"EPC rating {rating}", sev,
                                  DataStatus.SYNTHETIC if epc.get("is_synthetic") else DataStatus.VERIFIED,
                                  detail, epc["source"], "Budget for energy improvements." if sev else None))

        # ---- flood
        items.append(self._flood(listing))

        # ---- planning constraints
        items.extend(self._planning(listing, strategy))

        # ---- rental demand (proxy)
        n = rent_evidence_count
        if strategy not in (Strategy.BUY_TO_LET, Strategy.HMO, Strategy.BRR):
            pass
        elif n is None:
            items.append(RiskItem("rental_demand", "Rental demand unknown", RiskSeverity.UNKNOWN, DataStatus.MISSING,
                                  "No rental data source covers this area, so local letting demand was not checked.",
                                  "none", "Speak to local letting agents or add a rental data source."))
        else:
            sev = RiskSeverity.HIGH if n < 5 else RiskSeverity.MEDIUM if n < 12 else None
            items.append(RiskItem("rental_demand", f"Rental evidence: {n} comparable lets nearby", sev,
                                  st(DataStatus.ESTIMATED),
                                  "Proxy only: count of rental listings within the search radius. It does not "
                                  "measure time-to-let or tenant demand directly.", "rent_estimator",
                                  "Speak to local letting agents." if sev else None))

        # ---- HMO licensing
        if strategy == Strategy.HMO:
            rule = {
                Nation.ENGLAND: "Mandatory licence for 5+ occupants forming 2+ households; councils may run "
                                "additional licensing for smaller HMOs.",
                Nation.WALES: "Mandatory licensing for larger HMOs; many Welsh councils run additional licensing.",
                Nation.SCOTLAND: "HMO licence required for 3+ unrelated occupants.",
                Nation.NORTHERN_IRELAND: "HMO licence required for 3+ occupants from 2+ households.",
            }[listing.nation]
            items.append(RiskItem("hmo_licensing", "HMO licence required", RiskSeverity.MEDIUM,
                                  DataStatus.ESTIMATED, rule + " Local additional-licensing data not integrated.",
                                  "rules:hmo_licensing", "Confirm with the local authority's private housing team."))

        # ---- auction legal pack
        if listing.sale_method in (SaleMethod.AUCTION, SaleMethod.MODERN_AUCTION):
            if legal_pack is None:
                items.append(RiskItem("auction_legal_pack", "Auction legal pack not reviewed", RiskSeverity.UNKNOWN,
                                      DataStatus.MISSING, "Special conditions, buyer's costs and completion terms "
                                      "are unknown.", "none",
                                      "Upload the legal pack for extraction and have a solicitor review it."))
            else:
                flags = []
                if lp.buyer_pays_seller_costs:
                    flags.append(f"buyer pays additional costs of £{lp.buyer_pays_seller_costs:,.0f}")
                if lp.arrears_payable_by_buyer:
                    flags.append(f"arrears of £{lp.arrears_payable_by_buyer:,.0f} payable")
                if lp.completion_days and lp.completion_days < 28:
                    flags.append(f"completion in {lp.completion_days} days")
                flags += lp.title_issues + lp.other_red_flags
                sev = RiskSeverity.HIGH if len(flags) >= 2 else RiskSeverity.MEDIUM if flags else RiskSeverity.LOW
                items.append(RiskItem("auction_legal_pack", "Auction legal pack findings", sev, DataStatus.ESTIMATED,
                                      ("; ".join(flags) or "No red flags found by extraction.") +
                                      f" (method: {legal_pack.method})", legal_pack.method,
                                      "Solicitor must review the full pack before bidding."))

        # ---- structural / refurbishment (from text)
        text = (listing.description or "").lower()
        found_struct = False
        for pat, (title, sev) in STRUCTURAL_PATTERNS.items():
            if re.search(pat, text):
                found_struct = True
                items.append(RiskItem("structural", title, sev, st(DataStatus.REPORTED),
                                      "Mentioned in the listing description.", "listing",
                                      "Commission a building survey and builder quotes."))
        if not found_struct:
            items.append(RiskItem("structural", "Condition not verified", RiskSeverity.UNKNOWN, DataStatus.MISSING,
                                  "Nothing in the description, but condition is unverified without a survey.",
                                  "none", "Commission a survey."))

        if listing.nation == Nation.SCOTLAND:
            notes.append("Scottish purchases use missives and a Home Report; check the Home Report valuation.")

        applicable = len(items)
        known = sum(1 for i in items if i.status != DataStatus.MISSING)
        coverage = known / applicable if applicable else 0.0
        penalty = sum(SEVERITY_PENALTY[i.severity] for i in items if i.severity is not None)
        return RiskAssessment(items=items, risk_score=max(0.0, 100.0 - penalty), coverage=coverage, epc=epc,
                              legal_pack=legal_pack.model_dump() if legal_pack else None, notes=notes)

    # ------------------------------------------------------------------ helpers
    def _epc(self, listing: Listing) -> dict[str, Any] | None:
        if listing.epc_rating and listing.epc_rating.known:
            return {"current_rating": str(listing.epc_rating.value).upper(), "source": listing.epc_rating.source,
                    "is_synthetic": listing.is_synthetic}
        records: list[EpcRecord] = []
        for p in self.providers.for_nation(self.providers.epc, listing.nation):
            try:
                records += p.by_postcode(listing.postcode)
            except AppError as exc:
                log.warning("epc_lookup_failed", provider=p.info.key, error=exc.message)
        target = normalise_address(listing.address)
        num = re.match(r"^(\d+[A-Z]?)", target)
        match = next((r for r in records if normalise_address(r.address) == target), None)
        if not match and num:
            match = next((r for r in records if normalise_address(r.address).startswith(num.group(1) + " ")), None)
        if not match:
            return None
        rec = match.model_dump(mode="json")
        return rec

    def _flood(self, listing: Listing) -> RiskItem:
        provs = self.providers.for_nation(self.providers.flood, listing.nation)
        if not provs or listing.location is None:
            why = "no location" if listing.location is None else f"no flood source for {listing.nation.value}"
            return RiskItem("flood", "Flood risk unknown", RiskSeverity.UNKNOWN, DataStatus.MISSING,
                            f"Flood risk not assessed ({why}).", "none", "Check the official flood map.")
        for p in provs:
            try:
                fa = p.assess(listing.location)
            except AppError as exc:
                log.warning("flood_lookup_failed", provider=p.info.key, error=exc.message)
                continue
            status = DataStatus.SYNTHETIC if fa.is_synthetic else DataStatus.VERIFIED
            if fa.in_warning_area or (fa.long_term_risk or "").lower() == "high":
                return RiskItem("flood", "Flood risk: elevated", RiskSeverity.HIGH, status, fa.detail or "", fa.source,
                                "Check insurance availability (Flood Re eligibility) and flood history.")
            if (fa.long_term_risk or "").lower() == "medium":
                return RiskItem("flood", "Flood risk: medium", RiskSeverity.MEDIUM, status, fa.detail or "", fa.source,
                                "Check insurance quotes.")
            if fa.long_term_risk is None:
                return RiskItem("flood", "Not in a flood warning area (long-term risk unknown)", RiskSeverity.UNKNOWN,
                                status, (fa.detail or "") + " Long-term flood risk rating not available.", fa.source,
                                "Check the long-term flood risk service.")
            return RiskItem("flood", f"Flood risk: {fa.long_term_risk}", None, status, fa.detail or "", fa.source)
        return RiskItem("flood", "Flood risk unknown", RiskSeverity.UNKNOWN, DataStatus.MISSING,
                        "All flood providers failed.", "none", "Check the official flood map.")

    def _planning(self, listing: Listing, strategy: Strategy) -> list[RiskItem]:
        provs = self.providers.for_nation(self.providers.planning, listing.nation)
        if not provs or listing.location is None:
            return [RiskItem("planning", "Planning constraints unknown", RiskSeverity.UNKNOWN, DataStatus.MISSING,
                             "No planning data source for this location.", "none",
                             "Check the local planning authority for Article 4 directions and designations.")]
        out: list[RiskItem] = []
        complete = True
        for p in provs:
            complete &= getattr(p, "complete_coverage", True)
            try:
                cons = p.constraints(listing.location)
            except AppError as exc:
                log.warning("planning_lookup_failed", provider=p.info.key, error=exc.message)
                complete = False
                continue
            for c in cons:
                status = DataStatus.SYNTHETIC if c.is_synthetic else DataStatus.VERIFIED
                if c.kind == "article_4_direction":
                    sev = RiskSeverity.HIGH if strategy == Strategy.HMO else RiskSeverity.LOW
                    out.append(RiskItem("planning", f"Article 4 direction: {c.name}", sev, status,
                                        (c.detail or "") + (" HMO conversion needs planning permission."
                                                            if strategy == Strategy.HMO else ""), c.source,
                                        "Check the direction's scope with the council."))
                elif c.kind == "conservation_area":
                    out.append(RiskItem("planning", f"Conservation area: {c.name}", RiskSeverity.LOW, status,
                                        "External alterations restricted.", c.source))
                elif c.kind == "listed_building":
                    sev = RiskSeverity.HIGH if strategy in (Strategy.FLIP, Strategy.BRR, Strategy.HMO) else \
                        RiskSeverity.MEDIUM
                    out.append(RiskItem("planning", f"Listed building: {c.name}", sev, status,
                                        "Listed building consent needed for most works.", c.source))
                elif c.kind == "selective_licensing":
                    out.append(RiskItem("licensing", f"Licensing scheme: {c.name}", RiskSeverity.MEDIUM, status,
                                        "Selective/additional licensing area; licence fees and conditions apply.",
                                        c.source))
                elif c.kind == "flood_risk_zone":
                    out.append(RiskItem("planning", f"Planning flood risk zone: {c.name}", RiskSeverity.MEDIUM,
                                        status, c.detail or "", c.source))
                else:
                    out.append(RiskItem("planning", f"{c.kind.replace('_', ' ').title()}: {c.name}",
                                        RiskSeverity.LOW, status, c.detail or "", c.source))
        if not out:
            if complete:
                out.append(RiskItem("planning", "No planning constraints found", None,
                                    DataStatus.SYNTHETIC if listing.is_synthetic else DataStatus.VERIFIED,
                                    "No designations found in configured datasets.", provs[0].info.key))
            else:
                out.append(RiskItem("planning", "No constraints found (incomplete dataset)", RiskSeverity.UNKNOWN,
                                    DataStatus.MISSING, "The planning dataset does not cover every authority; "
                                    "absence of a record is not evidence of no constraint.", provs[0].info.key,
                                    "Confirm with the local planning authority."))
        return out
