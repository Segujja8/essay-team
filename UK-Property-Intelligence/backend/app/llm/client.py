"""LLM layer (Claude) for unstructured text: legal packs, listing descriptions, explanations.

Rules
-----
* LLMs never produce numbers used in valuation, finance or scoring maths. They extract facts
  from documents (flagged ESTIMATED, to be verified by a solicitor/surveyor) and write prose.
* Everything works without an API key: deterministic keyword fallbacks are used and outputs
  are labelled with ``method="keyword_fallback"``.
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)


class LegalPackFindings(BaseModel):
    """Facts extracted from an auction legal pack or lease. All must be verified by a solicitor."""

    tenure: str | None = Field(None, description="freehold / leasehold / share of freehold / unknown")
    lease_years_remaining: int | None = None
    ground_rent_annual: float | None = None
    ground_rent_review_terms: str | None = None
    service_charge_annual: float | None = None
    buyer_pays_seller_costs: float | None = Field(None, description="Additional costs payable by buyer, GBP")
    arrears_payable_by_buyer: float | None = None
    completion_days: int | None = None
    vacant_possession: bool | None = None
    existing_tenancy: str | None = None
    restrictive_covenants: list[str] = Field(default_factory=list)
    building_safety_notes: list[str] = Field(default_factory=list)
    title_issues: list[str] = Field(default_factory=list)
    other_red_flags: list[str] = Field(default_factory=list)
    quotes: list[str] = Field(default_factory=list, description="Short verbatim quotes supporting findings")


class ExtractionResult(BaseModel):
    method: str  # "llm:<model>" or "keyword_fallback"
    findings: LegalPackFindings
    warnings: list[str] = Field(default_factory=list)


_SYSTEM = (
    "You extract facts from UK property legal documents (auction legal packs, leases, special conditions "
    "of sale, management packs). Report only what the text states. If a fact is absent, leave it null or "
    "empty; never infer or estimate numbers. Include short verbatim quotes for every non-null finding."
)


class LLMClient:
    def __init__(self) -> None:
        s = get_settings()
        self.model = s.llm_model
        self.enabled = bool(s.llm_enabled and s.anthropic_api_key)
        self._client = None
        if self.enabled:
            import anthropic

            self._client = anthropic.Anthropic(api_key=s.anthropic_api_key)

    # ------------------------------------------------------------------ extraction
    def extract_legal_pack(self, text: str) -> ExtractionResult:
        if not text.strip():
            return ExtractionResult(method="none", findings=LegalPackFindings(), warnings=["Empty document"])
        if self.enabled:
            try:
                return self._llm_extract(text)
            except Exception as exc:  # degrade, never fail the pipeline
                log.warning("llm_extract_failed", error=str(exc))
                res = keyword_extract(text)
                res.warnings.append(f"LLM extraction failed ({type(exc).__name__}); used keyword fallback.")
                return res
        return keyword_extract(text)

    def _llm_extract(self, text: str) -> ExtractionResult:
        import anthropic

        assert self._client is not None
        try:
            resp = self._client.messages.parse(
                model=self.model,
                max_tokens=16000,
                system=_SYSTEM,
                output_config={"effort": "medium"},
                messages=[{"role": "user", "content": f"<document>\n{text}\n</document>"}],
                output_format=LegalPackFindings,
            )
        except anthropic.RateLimitError:
            raise
        except anthropic.APIStatusError:
            raise
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            raise RuntimeError(f"No structured output (stop_reason={resp.stop_reason})")
        findings = resp.parsed_output
        warnings = _verify_quotes(findings, text)
        return ExtractionResult(method=f"llm:{self.model}", findings=findings, warnings=warnings)

    # ------------------------------------------------------------------ explanation
    def explain(self, summary: dict[str, Any]) -> tuple[str, str]:
        """Return (method, narrative). The narrative only restates numbers given in ``summary``."""
        if self.enabled:
            try:
                assert self._client is not None
                resp = self._client.messages.create(
                    model=self.model,
                    max_tokens=4000,
                    output_config={"effort": "low"},
                    system=(
                        "You write short, plain-English explanations of a property investment analysis for "
                        "UK investors. Use ONLY the figures in the JSON; do not introduce new numbers, facts "
                        "or advice. Clearly mention missing data and synthetic data. 150-250 words."
                    ),
                    messages=[{"role": "user", "content": json.dumps(summary, default=str)}],
                )
                if resp.stop_reason != "refusal":
                    text = "".join(b.text for b in resp.content if b.type == "text").strip()
                    if text:
                        return f"llm:{self.model}", text
            except Exception as exc:
                log.warning("llm_explain_failed", error=str(exc))
        return "template", template_explanation(summary)


def _verify_quotes(f: LegalPackFindings, text: str) -> list[str]:
    norm = re.sub(r"\s+", " ", text).lower()
    missing = [q for q in f.quotes if re.sub(r"\s+", " ", q).lower() not in norm]
    return [f"{len(missing)} quoted passage(s) not found verbatim in the document; treat findings with care."] if missing else []


# ---------------------------------------------------------------------- deterministic fallbacks
_MONEY = r"£\s?([0-9][0-9,]*(?:\.[0-9]{2})?)"


def _money(m: re.Match[str] | None) -> float | None:
    return float(m.group(1).replace(",", "")) if m else None


def keyword_extract(text: str) -> ExtractionResult:
    t = re.sub(r"\s+", " ", text)
    low = t.lower()
    f = LegalPackFindings()
    if "share of freehold" in low:
        f.tenure = "share of freehold"
    elif "leasehold" in low:
        f.tenure = "leasehold"
    elif "freehold" in low:
        f.tenure = "freehold"
    m = re.search(r"(\d{1,3})\s+years?\s+(?:remaining|unexpired|left)", low)
    if m:
        f.lease_years_remaining = int(m.group(1))
    f.ground_rent_annual = _money(re.search(r"ground rent[^.£]{0,40}" + _MONEY, t, re.I))
    f.service_charge_annual = _money(re.search(r"service charge[^.£]{0,40}" + _MONEY, t, re.I))
    if re.search(r"doubl\w+ every \d+ years", low) or "rpi" in low:
        f.ground_rent_review_terms = re.search(r"[^.]*(doubl\w+ every \d+ years|rpi)[^.]*", low).group(0).strip()
    f.buyer_pays_seller_costs = _money(re.search(r"(?:buyer|purchaser)[^.]{0,80}(?:pay|contribut)[^.£]{0,60}" + _MONEY,
                                                 t, re.I))
    f.arrears_payable_by_buyer = _money(re.search(r"arrears[^.£]{0,60}" + _MONEY, t, re.I))
    m = re.search(r"complet\w+[^.]{0,40}?(\d{1,3})\s+(?:working\s+)?days", low)
    if m:
        f.completion_days = int(m.group(1))
    if "vacant possession" in low:
        f.vacant_possession = "not with vacant possession" not in low and "without vacant possession" not in low
    if "assured shorthold" in low or "subject to a tenancy" in low or "tenanted" in low:
        f.existing_tenancy = "Tenancy mentioned"
    for kw, bucket in [("cladding", f.building_safety_notes), ("ews1", f.building_safety_notes),
                       ("remediation", f.building_safety_notes), ("restrictive covenant", f.restrictive_covenants),
                       ("possessory title", f.title_issues), ("indemnity", f.title_issues),
                       ("japanese knotweed", f.other_red_flags), ("subsidence", f.other_red_flags),
                       ("section 20", f.other_red_flags), ("major works", f.other_red_flags)]:
        if kw in low:
            m2 = re.search(r"[^.]*" + re.escape(kw) + r"[^.]*\.?", low)
            bucket.append(m2.group(0).strip() if m2 else kw)
    return ExtractionResult(method="keyword_fallback", findings=f,
                            warnings=["Keyword extraction is approximate; read the full document."])


def template_explanation(s: dict[str, Any]) -> str:
    def money(v: Any) -> str:
        return f"£{v:,.0f}" if isinstance(v, int | float) else "unknown"

    parts = [f"{s.get('address', 'This property')} is listed at {money(s.get('asking_price'))}."]
    if s.get("fair_value") is not None:
        parts.append(
            f"Comparable sales suggest a value of about {money(s['fair_value'])} "
            f"(range {money(s.get('value_low'))} to {money(s.get('value_high'))}), "
            f"so the asking price is {abs(s.get('discount_pct') or 0):.1f}% "
            f"{'below' if (s.get('discount_pct') or 0) >= 0 else 'above'} that estimate."
        )
    else:
        parts.append("There were not enough comparable sales to estimate its value.")
    if s.get("gross_yield_pct") is not None:
        parts.append(f"Estimated gross yield is {s['gross_yield_pct']:.1f}% and realistic monthly cash flow is "
                     f"{money(s.get('monthly_cash_flow'))}.")
    else:
        parts.append("Rental income could not be estimated, so yield and cash flow are unknown.")
    parts.append(f"It scores {s.get('score', 0):.0f}/100 with data confidence {s.get('confidence', 0):.0f}/100.")
    if s.get("top_risks"):
        parts.append("Main risks: " + "; ".join(s["top_risks"]) + ".")
    if s.get("missing"):
        parts.append("Missing information: " + ", ".join(s["missing"]) + ".")
    if s.get("synthetic"):
        parts.append("NOTE: this analysis uses synthetic mock data and does not describe a real property.")
    return " ".join(parts)
