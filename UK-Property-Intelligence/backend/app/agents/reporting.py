"""Agent 6 - Reporting: full JSON report, Markdown report, CSV export."""

from __future__ import annotations

import csv
import io
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from pydantic_core import to_jsonable_python

from app.agents.pipeline import ENGINE_VERSION, PropertyAnalysis
from app.domain.enums import Scenario

DISCLAIMER = (
    "This report is generated automatically for research purposes. It is not financial, legal, tax or "
    "survey advice. Verify every figure, obtain a survey and legal advice, and check current tax rules "
    "before making an offer."
)


def full_report(a: PropertyAnalysis) -> dict[str, Any]:
    """JSON-serialisable report (dates/enums/models converted)."""
    return to_jsonable_python({
        "generated_at": datetime.now(UTC).isoformat(),
        "engine_version": ENGINE_VERSION,
        "disclaimer": DISCLAIMER,
        "synthetic": a.synthetic,
        "summary": a.summary(),
        "listing": a.listing.model_dump(mode="json"),
        "finder": {"flags": a.finder_flags, "duplicates": a.duplicates, "price_reduction_pct": a.price_reduction_pct},
        "geography": asdict(a.geo) if a.geo else None,
        "valuation": a.valuation.to_dict(),
        "rent": a.rent.to_dict(),
        "finance": a.finance.to_dict(),
        "risk": a.risk.to_dict(),
        "score": a.score.to_dict(),
        "capital_growth": {"hpi_5y_cagr_pct": a.hpi_cagr_pct, "note": "Historical index growth, not a forecast."},
        "explanation": {"method": a.explanation_method, "text": a.explanation},
        "errors": a.errors,
    })


def _m(v: Any) -> str:
    if v is None:
        return "unknown"
    return f"-£{abs(v):,.0f}" if v < 0 else f"£{v:,.0f}"


def _p(v: Any) -> str:
    return "unknown" if v is None else f"{v:.2f}%"


def markdown_report(rep: dict[str, Any]) -> str:
    s = rep["summary"]
    lines = [f"# {s['address']} ({s['postcode']})", ""]
    if rep["synthetic"]:
        lines += ["> **SYNTHETIC DATA** - this is mock development data, not a real property.", ""]
    lines += [
        f"**Investment score:** {s['score']}/100 &nbsp; **Data confidence:** {s['confidence']}/100 "
        f"&nbsp; **Strategy:** {s['strategy']}",
        "",
        f"Asking price {_m(s['asking_price'])} | {s['bedrooms'] or '?'} bed {s['property_type']} | {s['tenure']} | "
        f"{s['sale_method']}",
        "",
        "## Summary",
        rep["explanation"]["text"] or "",
        "",
        "## Valuation (comparable sales)",
    ]
    v = rep["valuation"]
    lines += [
        f"- Fair value: {_m(v['fair_value']['value'])} (range {_m(v['low'])} - {_m(v['high'])}), "
        f"method `{v['method']}`, confidence {v['confidence']:.2f}",
        f"- Discount to fair value: {_p(v['discount_pct'])}",
        f"- Comparables used: {v['n_used']} within {v['search_radius_miles']} miles / {v['lookback_months']} months",
    ]
    lines += [f"- ⚠ {f}" for f in v["flags"]]
    lines += ["", "| Address | Date | Price | Adj. price | £/sqm | Dist (mi) | Weight |", "|---|---|---|---|---|---|---|"]
    for c in [c for c in v["comparables"] if not c["excluded"]][:10]:
        lines.append(f"| {c['address']} | {c['date']} | {_m(c['price'])} | {_m(c['adjusted_price'])} | "
                     f"{c['price_per_sqm'] or '-'} | {c['distance_miles'] if c['distance_miles'] is not None else '-'} |"
                     f" {c['weight']} |")
    r = rep["rent"]
    lines += ["", "## Rent", f"- Estimated rent: {_m(r['monthly_rent']['value'])}/month "
              f"(range {_m(r['low'])} - {_m(r['high'])}, {r['n_evidence']} observations, "
              f"confidence {r['monthly_rent']['confidence']:.2f})"]
    lines += [f"- ⚠ {f}" for f in r["flags"]]

    f = rep["finance"]
    lines += ["", "## Financials", f"Transaction tax: {f['tax_breakdown']['name']} {_m(f['tax_breakdown']['total'])}",
              "", "| Metric | Optimistic | Realistic | Pessimistic |", "|---|---|---|---|"]
    sc = f["scenarios"]
    rows = [
        ("Total cash required", "total_cash_required", _m),
        ("Monthly mortgage", "monthly_mortgage_payment", _m),
        ("Monthly rent", "monthly_rent", _m),
        ("Monthly cash flow", "monthly_cash_flow", _m),
        ("Gross yield", "gross_yield_pct", _p),
        ("Net yield", "net_yield_pct", _p),
        ("Cash-on-cash", "cash_on_cash_pct", _p),
        ("Break-even rent", "break_even_monthly_rent", _m),
        ("Break-even rate", "break_even_interest_rate_pct", _p),
        ("Flip profit", "flip_profit", _m),
        ("BRR cash left in", "brr_cash_left_in_deal", _m),
    ]
    for label, key, fmt in rows:
        vals = [sc[s_.value][key] for s_ in Scenario]
        if all(x is None for x in vals):
            continue
        lines.append(f"| {label} | " + " | ".join(fmt(x) for x in vals) + " |")
    if f["missing_inputs"]:
        lines += ["", "**Missing inputs:** " + ", ".join(f["missing_inputs"])]
    for w in sorted({w for s_ in sc.values() for w in s_["warnings"]}):
        lines.append(f"- ⚠ {w}")

    lines += ["", "## Risks", "| Check | Finding | Severity | Data status | Action |", "|---|---|---|---|---|"]
    for i in rep["risk"]["items"]:
        lines.append(f"| {i['check']} | {i['title']} | {i['severity'] or 'none found'} | {i['status']} | "
                     f"{i['action'] or ''} |")
    lines += ["", "## Score breakdown", "| Component | Weight | Score | Points | Confidence | Input |",
              "|---|---|---|---|---|---|"]
    for c in rep["score"]["components"]:
        lines.append(f"| {c['component']} | {c['weight']} | {c['score'] if c['score'] is not None else 'missing'} | "
                     f"{c['points']} | {c['confidence']} | {c['metric']}={c['metric_value']} |")
    lines += [f"- {c}" for c in rep["score"]["caps_applied"]]
    lines += ["", "---", f"_{rep['disclaimer']}_", f"_Generated {rep['generated_at']} (engine {rep['engine_version']})_"]
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "rank", "score", "confidence", "strategy", "address", "postcode", "nation", "property_type", "bedrooms",
    "tenure", "sale_method", "asking_price", "fair_value", "value_low", "value_high", "discount_pct",
    "monthly_rent", "gross_yield_pct", "net_yield_pct", "monthly_cash_flow", "pessimistic_monthly_cash_flow",
    "cash_on_cash_pct", "total_cash_required", "risk_score", "price_reduction_pct", "top_risks", "missing",
    "synthetic", "provider", "provider_listing_id",
]


def csv_export(rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_FIELDS, extrasaction="ignore")
    w.writeheader()
    for i, r in enumerate(rows, 1):
        row = {**r, "rank": r.get("rank", i)}
        for k in ("top_risks", "missing"):
            if isinstance(row.get(k), list):
                row[k] = "; ".join(row[k])
        w.writerow(row)
    return buf.getvalue()
