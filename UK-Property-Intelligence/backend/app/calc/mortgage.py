"""Mortgage arithmetic."""

from __future__ import annotations


def monthly_payment(principal: float, annual_rate_pct: float, term_years: int, interest_only: bool) -> float:
    if principal <= 0:
        return 0.0
    r = annual_rate_pct / 100 / 12
    if interest_only:
        return principal * r
    n = term_years * 12
    if n <= 0:
        raise ValueError("term_years must be positive for a repayment mortgage")
    if r == 0:
        return principal / n
    return principal * r / (1 - (1 + r) ** -n)


def interest_coverage_ratio(monthly_rent: float, loan: float, stress_rate_pct: float) -> float | None:
    """Rent / stressed interest-only payment, as a percentage (lender ICR test)."""
    stressed = loan * stress_rate_pct / 100 / 12
    if stressed <= 0:
        return None
    return monthly_rent / stressed * 100


def max_loan_by_icr(monthly_rent: float, stress_rate_pct: float, icr_required_pct: float) -> float:
    if stress_rate_pct <= 0 or icr_required_pct <= 0:
        return 0.0
    return monthly_rent / (icr_required_pct / 100) / (stress_rate_pct / 100 / 12)
