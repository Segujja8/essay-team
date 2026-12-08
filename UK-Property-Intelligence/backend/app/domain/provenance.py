"""Provenance-tracked values.

Every important number in the system (prices, rents, service charges, valuations)
is wrapped in a :class:`DataPoint` so that its source, retrieval time, confidence and
verification status travel with it from provider -> agent -> API -> report.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field, model_validator

from app.domain.enums import DataStatus

T = TypeVar("T")


def utcnow() -> datetime:
    return datetime.now(UTC)


class DataPoint(BaseModel, Generic[T]):
    value: T | None = None
    status: DataStatus
    source: str = Field(description="Provider or derivation name, e.g. 'hm_land_registry_ppd'")
    source_url: str | None = None
    retrieved_at: datetime = Field(default_factory=utcnow)
    confidence: float = Field(ge=0.0, le=1.0, description="0 = no confidence, 1 = authoritative")
    note: str | None = None

    @model_validator(mode="after")
    def _consistency(self) -> DataPoint[T]:
        if self.status == DataStatus.MISSING:
            if self.value is not None:
                raise ValueError("A MISSING data point must not carry a value")
            self.confidence = 0.0
        elif self.value is None:
            raise ValueError(f"A {self.status} data point must carry a value")
        return self

    @property
    def known(self) -> bool:
        return self.status != DataStatus.MISSING and self.value is not None

    @classmethod
    def missing(cls, source: str, note: str | None = None) -> DataPoint[Any]:
        return cls(value=None, status=DataStatus.MISSING, source=source, confidence=0.0, note=note)

    @classmethod
    def estimated(
        cls, value: T, source: str, confidence: float, note: str | None = None
    ) -> DataPoint[T]:
        return cls(value=value, status=DataStatus.ESTIMATED, source=source, confidence=confidence, note=note)


def value_or(dp: DataPoint[Any] | None, default: Any) -> Any:
    return dp.value if dp is not None and dp.known else default
