"""Illustrative statutory lease-extension premium (England & Wales flats).

This follows the traditional valuation structure under the Leasehold Reform, Housing and Urban
Development Act 1993 (term + reversion + 50% marriage value below 80 years). The Leasehold and
Freehold Reform Act 2024 changes the valuation basis once the relevant provisions commence;
check the current position. Relativity and rates are configurable ASSUMPTIONS, so the result is
a low-confidence planning figure, not a valuation. Always obtain a specialist valuation.
"""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_RELATIVITY = {99: 0.99, 90: 0.96, 85: 0.94, 80: 0.92, 75: 0.89, 70: 0.86, 65: 0.83, 60: 0.80,
                      50: 0.73, 40: 0.64, 30: 0.54}


@dataclass
class LeaseExtensionEstimate:
    premium: float
    fees: float
    total: float
    term_value: float
    reversion_value: float
    marriage_value_share: float
    confidence: float = 0.25
    note: str = "Illustrative 1993 Act-style estimate using assumed relativity; get a specialist valuation."


def relativity(years: float, table: dict[int, float] = DEFAULT_RELATIVITY) -> float:
    pts = sorted(table.items())
    if years <= pts[0][0]:
        return pts[0][1]
    if years >= pts[-1][0]:
        return pts[-1][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:], strict=False):
        if x0 <= years <= x1:
            return y0 + (y1 - y0) * (years - x0) / (x1 - x0)
    return pts[-1][1]


def estimate_lease_extension(
    long_lease_value: float,
    years_remaining: float,
    ground_rent: float = 0.0,
    capitalisation_rate: float = 0.06,
    deferment_rate: float = 0.05,
    fees: float = 3000.0,
    marriage_value_threshold: float = 80.0,
) -> LeaseExtensionEstimate:
    n = years_remaining
    fhvp = long_lease_value / 0.99  # freehold vacant possession ~1% above a very long lease
    term = ground_rent * (1 - (1 + capitalisation_rate) ** -n) / capitalisation_rate if ground_rent else 0.0
    reversion = fhvp * (1 + deferment_rate) ** -n - fhvp * (1 + deferment_rate) ** -(n + 90)
    marriage = 0.0
    if n < marriage_value_threshold:
        existing = fhvp * relativity(n)
        freeholder_before = term + fhvp * (1 + deferment_rate) ** -n
        freeholder_after = fhvp * (1 + deferment_rate) ** -(n + 90)
        mv = (long_lease_value + freeholder_after) - (existing + freeholder_before)
        marriage = max(0.0, mv) * 0.5
    premium = term + reversion + marriage
    return LeaseExtensionEstimate(round(premium, -2), fees, round(premium + fees, -2), round(term), round(reversion),
                                  round(marriage))
