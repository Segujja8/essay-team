"""SQLAlchemy ORM models.

PostGIS: ``properties`` and ``sold_transactions`` store lat/lon columns; the Alembic migration
adds a generated ``geom geography(Point,4326)`` column with a GiST index on PostgreSQL. The ORM
does not map ``geom`` so the same models also run on SQLite for fast unit tests.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSONType = JSON().with_variant(JSONB(), "postgresql")


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Property(Base):
    """A physical property, independent of how many times/places it is listed."""

    __tablename__ = "properties"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    address: Mapped[str] = mapped_column(Text)
    address_normalised: Mapped[str] = mapped_column(Text, index=True)
    postcode: Mapped[str] = mapped_column(String(10), index=True)
    nation: Mapped[str] = mapped_column(String(20))
    uprn: Mapped[str | None] = mapped_column(String(20), nullable=True, unique=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    property_type: Mapped[str] = mapped_column(String(20))
    bedrooms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tenure: Mapped[str] = mapped_column(String(20))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    listings: Mapped[list[Listing]] = relationship(back_populates="property")
    __table_args__ = (UniqueConstraint("address_normalised", "postcode", name="uq_property_address"),)


class Listing(Base):
    __tablename__ = "listings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    property_id: Mapped[str] = mapped_column(ForeignKey("properties.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(50))
    provider_listing_id: Mapped[str] = mapped_column(String(100))
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    asking_price: Mapped[int] = mapped_column(Integer)
    sale_method: Mapped[str] = mapped_column(String(20))
    auction_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    raw: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    property: Mapped[Property] = relationship(back_populates="listings")
    prices: Mapped[list[ListingPrice]] = relationship(back_populates="listing", order_by="ListingPrice.observed_at")
    __table_args__ = (UniqueConstraint("provider", "provider_listing_id", name="uq_listing_provider_id"),)


class ListingPrice(Base):
    """Price history: one row each time a different asking price is observed."""

    __tablename__ = "listing_prices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    price: Mapped[int] = mapped_column(Integer)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    source: Mapped[str] = mapped_column(String(80))
    listing: Mapped[Listing] = relationship(back_populates="prices")


class DataPointRecord(Base):
    """Provenance ledger for important values (prices, rents, charges, valuations)."""

    __tablename__ = "data_points"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    property_id: Mapped[str] = mapped_column(ForeignKey("properties.id", ondelete="CASCADE"), index=True)
    analysis_id: Mapped[str | None] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), nullable=True)
    field: Mapped[str] = mapped_column(String(60))
    value_num: Mapped[float | None] = mapped_column(Float, nullable=True)
    value_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(120))
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confidence: Mapped[float] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    __table_args__ = (Index("ix_data_points_property_field", "property_id", "field"),)


class SoldTransactionRecord(Base):
    __tablename__ = "sold_transactions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(50))
    transaction_id: Mapped[str] = mapped_column(String(80))
    price: Mapped[int] = mapped_column(Integer)
    date: Mapped[date] = mapped_column(Date, index=True)
    postcode: Mapped[str] = mapped_column(String(10), index=True)
    address: Mapped[str] = mapped_column(Text)
    property_type: Mapped[str] = mapped_column(String(20))
    tenure: Mapped[str] = mapped_column(String(20))
    new_build: Mapped[bool] = mapped_column(Boolean, default=False)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    bedrooms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    floor_area_sqm: Mapped[float | None] = mapped_column(Float, nullable=True)
    floor_area_source: Mapped[str | None] = mapped_column(String(50), nullable=True)
    record_status: Mapped[str] = mapped_column(String(1), default="A")
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (UniqueConstraint("source", "transaction_id", name="uq_sold_source_tx"),)


class PostcodeLocation(Base):
    """Postcode centroids (e.g. from the ONS Postcode Directory) for locating PPD records."""

    __tablename__ = "postcode_locations"
    postcode: Mapped[str] = mapped_column(String(10), primary_key=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(50))


class SavedSearch(Base):
    __tablename__ = "saved_searches"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200))
    criteria: Mapped[dict[str, Any]] = mapped_column(JSONType)
    options: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    interval_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None = manual only
    alert_min_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    alert_min_price_drop_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SearchRun(Base):
    __tablename__ = "search_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    saved_search_id: Mapped[str | None] = mapped_column(ForeignKey("saved_searches.id", ondelete="SET NULL"),
                                                        nullable=True, index=True)
    criteria: Mapped[dict[str, Any]] = mapped_column(JSONType)
    status: Mapped[str] = mapped_column(String(20), default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    n_results: Mapped[int] = mapped_column(Integer, default=0)
    excluded_counts: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    provider_errors: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class Analysis(Base):
    __tablename__ = "analyses"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("search_runs.id", ondelete="CASCADE"), nullable=True,
                                               index=True)
    property_id: Mapped[str] = mapped_column(ForeignKey("properties.id", ondelete="CASCADE"), index=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    strategy: Mapped[str] = mapped_column(String(20))
    investment_score: Mapped[float] = mapped_column(Float, index=True)
    confidence_score: Mapped[float] = mapped_column(Float)
    asking_price: Mapped[int] = mapped_column(Integer)
    fair_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    discount_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    gross_yield_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    monthly_cash_flow: Mapped[float | None] = mapped_column(Float, nullable=True)
    summary: Mapped[dict[str, Any]] = mapped_column(JSONType)
    report: Mapped[dict[str, Any]] = mapped_column(JSONType)
    engine_version: Mapped[str] = mapped_column(String(20))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    saved_search_id: Mapped[str | None] = mapped_column(ForeignKey("saved_searches.id", ondelete="CASCADE"),
                                                        nullable=True, index=True)
    listing_id: Mapped[str | None] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), nullable=True)
    analysis_id: Mapped[str | None] = mapped_column(ForeignKey("analyses.id", ondelete="SET NULL"), nullable=True)
    alert_type: Mapped[str] = mapped_column(String(30))
    message: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (Index("ix_alerts_dedupe", "saved_search_id", "listing_id", "alert_type"),)
