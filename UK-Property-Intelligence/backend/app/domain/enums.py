"""Shared enumerations used across agents, API and persistence."""

from __future__ import annotations

from enum import StrEnum


class Nation(StrEnum):
    ENGLAND = "england"
    WALES = "wales"
    SCOTLAND = "scotland"
    NORTHERN_IRELAND = "northern_ireland"


class PropertyType(StrEnum):
    DETACHED = "detached"
    SEMI_DETACHED = "semi_detached"
    TERRACED = "terraced"
    FLAT = "flat"
    BUNGALOW = "bungalow"
    MAISONETTE = "maisonette"
    OTHER = "other"


class Tenure(StrEnum):
    FREEHOLD = "freehold"
    LEASEHOLD = "leasehold"
    SHARE_OF_FREEHOLD = "share_of_freehold"
    COMMONHOLD = "commonhold"
    FEUDAL_OWNERSHIP = "ownership"  # Scotland: outright ownership (no leasehold equivalent for homes)
    UNKNOWN = "unknown"


class Strategy(StrEnum):
    BUY_TO_LET = "buy_to_let"
    FLIP = "flip"
    BRR = "brr"  # buy, refurbish, refinance (and rent)
    HMO = "hmo"
    RESIDENTIAL = "residential"


class SaleMethod(StrEnum):
    PRIVATE_TREATY = "private_treaty"
    AUCTION = "auction"
    MODERN_AUCTION = "modern_auction"
    UNKNOWN = "unknown"


class DataStatus(StrEnum):
    """How much a value can be trusted.

    VERIFIED   - taken directly from an authoritative/licensed source.
    REPORTED   - stated by a listing agent/vendor, not independently verified.
    ESTIMATED  - derived by this system (model, assumption, interpolation).
    USER_INPUT - supplied by the user.
    MISSING    - not available; must never be treated as favourable.
    SYNTHETIC  - mock data for local development only. Never real.
    """

    VERIFIED = "verified"
    REPORTED = "reported"
    ESTIMATED = "estimated"
    USER_INPUT = "user_input"
    MISSING = "missing"
    SYNTHETIC = "synthetic"


class Scenario(StrEnum):
    OPTIMISTIC = "optimistic"
    REALISTIC = "realistic"
    PESSIMISTIC = "pessimistic"


class RiskSeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"
    UNKNOWN = "unknown"


class AlertType(StrEnum):
    PRICE_REDUCTION = "price_reduction"
    NEW_OPPORTUNITY = "new_opportunity"
    SCORE_CHANGE = "score_change"
