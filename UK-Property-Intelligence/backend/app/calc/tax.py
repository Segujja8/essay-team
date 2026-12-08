"""Deterministic residential transaction-tax calculators: SDLT, LBTT and LTT.

All amounts are in whole pounds. Rates come from ``config/tax_rates.yaml`` so they can be
updated without code changes. Results carry a breakdown and any warnings.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.core.config import get_settings
from app.domain.enums import Nation

Band = tuple[int, int | None, float]


@dataclass(frozen=True)
class BuyerProfile:
    additional_property: bool = True  # investors normally pay higher rates / ADS
    first_time_buyer: bool = False
    non_uk_resident: bool = False
    company: bool = False


@dataclass
class TaxResult:
    tax_name: str
    nation: Nation
    total: int
    breakdown: list[dict[str, Any]] = field(default_factory=list)
    surcharges: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    source_url: str | None = None
    rates_effective_from: date | None = None


@lru_cache
def load_tax_config(path: str | None = None) -> dict[str, Any]:
    p = Path(path) if path else get_settings().config_dir / "tax_rates.yaml"
    with p.open() as fh:
        return yaml.safe_load(fh)


def _bands(raw: list[list[Any]]) -> list[Band]:
    return [(int(lo), None if hi is None else int(hi), float(rate)) for lo, hi, rate in raw]


def banded_tax(price: int, bands: list[Band], add_pct: float = 0.0) -> tuple[float, list[dict[str, Any]]]:
    total = 0.0
    rows: list[dict[str, Any]] = []
    for lo, hi, rate in bands:
        if price <= lo:
            break
        upper = price if hi is None else min(price, hi)
        taxable = upper - lo
        eff = rate + add_pct
        amount = taxable * eff / 100
        total += amount
        rows.append({"from": lo, "to": upper, "rate_pct": eff, "taxable": taxable, "tax": round(amount, 2)})
    return total, rows


def _review_warnings(section: dict[str, Any], cfg: dict[str, Any], on: date) -> list[str]:
    warnings = []
    eff = section["effective_from"]
    if on < eff:
        warnings.append(
            f"Completion date {on} precedes configured rates effective {eff}; historic rates are not modelled."
        )
    reviewed = section.get("last_reviewed")
    if reviewed and (on - reviewed).days > cfg.get("review_warning_days", 180):
        warnings.append(f"Tax rates last reviewed {reviewed}; check for changes before relying on this.")
    return warnings


def calculate_sdlt(price: int, buyer: BuyerProfile, on: date | None = None, cfg: dict | None = None) -> TaxResult:
    cfg = cfg or load_tax_config()
    s = cfg["sdlt"]
    on = on or date.today()
    warnings = _review_warnings(s, cfg, on)
    surcharges: dict[str, int] = {}

    higher = (buyer.additional_property or buyer.company) and price >= s["higher_rates_min_price"]
    ftb = (
        buyer.first_time_buyer
        and not buyer.additional_property
        and not buyer.company
        and price <= s["first_time_buyer"]["max_price"]
    )
    if buyer.first_time_buyer and not ftb:
        warnings.append("First-time buyer relief not applied (price too high or additional property).")

    bands = _bands(s["first_time_buyer"]["bands"]) if ftb else _bands(s["standard_bands"])
    base, rows = banded_tax(price, bands)
    total = base
    if higher:
        extra = price * s["higher_rates_surcharge_pct"] / 100
        surcharges["higher_rates"] = math.floor(extra)
        total += extra
    if buyer.non_uk_resident:
        extra = price * s["non_resident_surcharge_pct"] / 100
        surcharges["non_resident"] = math.floor(extra)
        total += extra
    if buyer.company and price > 500_000:
        warnings.append("Company purchase above £500,000: 17% flat rate may apply; not modelled.")
    return TaxResult(
        tax_name="SDLT",
        nation=Nation.ENGLAND,
        total=math.floor(total),
        breakdown=rows,
        surcharges=surcharges,
        warnings=warnings,
        source_url=s["source_url"],
        rates_effective_from=s["effective_from"],
    )


def calculate_lbtt(price: int, buyer: BuyerProfile, on: date | None = None, cfg: dict | None = None) -> TaxResult:
    cfg = cfg or load_tax_config()
    s = cfg["lbtt"]
    on = on or date.today()
    warnings = _review_warnings(s, cfg, on)
    bands = _bands(s["standard_bands"])
    if buyer.first_time_buyer and not buyer.additional_property:
        nil_upper = s["first_time_buyer"]["nil_band_upper"]
        bands = [(0, nil_upper, 0.0)] + [
            (max(lo, nil_upper), hi, r) for lo, hi, r in bands if hi is None or hi > nil_upper
        ]
        bands = [b for b in bands if b[1] is None or b[0] < b[1]]
    total, rows = banded_tax(price, bands)
    surcharges: dict[str, int] = {}
    if (buyer.additional_property or buyer.company) and price >= s["ads_min_price"]:
        ads = price * s["ads_pct_of_total_price"] / 100
        surcharges["additional_dwelling_supplement"] = math.floor(ads)
        total += ads
    if buyer.non_uk_resident:
        warnings.append("Scotland has no non-resident surcharge; none applied.")
    return TaxResult(
        tax_name="LBTT",
        nation=Nation.SCOTLAND,
        total=math.floor(total),
        breakdown=rows,
        surcharges=surcharges,
        warnings=warnings,
        source_url=s["source_url"],
        rates_effective_from=s["effective_from"],
    )


def calculate_ltt(price: int, buyer: BuyerProfile, on: date | None = None, cfg: dict | None = None) -> TaxResult:
    cfg = cfg or load_tax_config()
    s = cfg["ltt"]
    on = on or date.today()
    warnings = _review_warnings(s, cfg, on)
    higher = (buyer.additional_property or buyer.company) and price >= s["higher_rates_min_price"]
    bands = _bands(s["higher_bands"] if higher else s["main_bands"])
    total, rows = banded_tax(price, bands)
    if buyer.first_time_buyer:
        warnings.append("Wales has no first-time buyer relief.")
    return TaxResult(
        tax_name="LTT",
        nation=Nation.WALES,
        total=math.floor(total),
        breakdown=rows,
        surcharges={"higher_rates_applied": 1} if higher else {},
        warnings=warnings,
        source_url=s["source_url"],
        rates_effective_from=s["effective_from"],
    )


def calculate_transaction_tax(
    price: int, nation: Nation, buyer: BuyerProfile, on: date | None = None
) -> TaxResult:
    if price < 0:
        raise ValueError("price must be non-negative")
    if nation in (Nation.ENGLAND, Nation.NORTHERN_IRELAND):
        res = calculate_sdlt(price, buyer, on)
        res.nation = nation
        return res
    if nation == Nation.SCOTLAND:
        return calculate_lbtt(price, buyer, on)
    if nation == Nation.WALES:
        return calculate_ltt(price, buyer, on)
    raise ValueError(f"Unsupported nation {nation}")
