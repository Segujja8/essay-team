"""Base model and shared field types for all contracts."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0.0"


def _require_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(timezone.utc)


UtcDatetime = Annotated[datetime, AfterValidator(_require_utc)]
Probability = Annotated[float, Field(ge=0.0, le=1.0)]
PositiveMoney = Annotated[Decimal, Field(gt=0, max_digits=20, decimal_places=8)]
NonNegMoney = Annotated[Decimal, Field(ge=0, max_digits=20, decimal_places=8)]
Money = Annotated[Decimal, Field(max_digits=20, decimal_places=8)]
AgentId = Annotated[str, Field(pattern=r"^A(0[1-9]|1[0-9]|2[0-5])$")]
Symbol = Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9._/:\-=^]+$")]
Sha256Hex = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Contract(BaseModel):
    """Strict base: unknown fields are rejected, instances are immutable."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
        ser_json_inf_nan="strings",
    )
