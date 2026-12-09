"""Enumerations shared by every contract. Values are stable wire strings."""

from enum import Enum


class Market(str, Enum):
    EQUITY = "EQUITY"
    ETF = "ETF"
    INDEX = "INDEX"
    FOREX = "FOREX"
    CRYPTO = "CRYPTO"
    COMMODITY = "COMMODITY"


class Direction(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"


class FinalDecision(str, Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    WATCH = "WATCH"
    HOLD = "HOLD"
    EXIT = "EXIT"
    REDUCE = "REDUCE"
    HALT = "HALT"


class Regime(str, Enum):
    BULL = "BULL"
    BEAR = "BEAR"
    SIDEWAYS = "SIDEWAYS"
    UNKNOWN = "UNKNOWN"


class VolatilityRegime(str, Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    UNKNOWN = "UNKNOWN"


class Stage(str, Enum):
    PREFLIGHT = "PREFLIGHT"
    DISCOVERY = "DISCOVERY"
    REGIME = "REGIME"
    ANALYSIS = "ANALYSIS"
    QUANT_MODELLING = "QUANT_MODELLING"
    BLIND_VERIFICATION = "BLIND_VERIFICATION"
    ADVERSARIAL = "ADVERSARIAL"
    STATISTICAL_VALIDATION = "STATISTICAL_VALIDATION"
    RISK_ASSESSMENT = "RISK_ASSESSMENT"
    FINAL_DECISION = "FINAL_DECISION"
    EXECUTION = "EXECUTION"
    MONITORING = "MONITORING"
    POST_TRADE_REVIEW = "POST_TRADE_REVIEW"


class VerificationOutcome(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    INCONCLUSIVE = "INCONCLUSIVE"  # treated as FAIL for new entries (fail closed)


class RiskVerdict(str, Enum):
    APPROVED = "APPROVED"
    VETOED = "VETOED"


class Department(str, Enum):
    MARKET_INTELLIGENCE = "MARKET_INTELLIGENCE"
    QUANT_RESEARCH = "QUANT_RESEARCH"
    INDEPENDENT_VERIFICATION = "INDEPENDENT_VERIFICATION"
    RISK_MANAGEMENT = "RISK_MANAGEMENT"
    MANAGEMENT_EXECUTION = "MANAGEMENT_EXECUTION"


class StrategyStatus(str, Enum):
    RESEARCH = "RESEARCH"
    VALIDATED = "VALIDATED"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    RETIRED = "RETIRED"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"
    STOP_LIMIT = "STOP_LIMIT"


class OrderStatus(str, Enum):
    PENDING = "PENDING"
    SUBMITTED = "SUBMITTED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    UNKNOWN = "UNKNOWN"  # reconciliation required; blocks new entries


class TradingMode(str, Enum):
    BACKTEST = "BACKTEST"
    PAPER = "PAPER"
    LIVE = "LIVE"
