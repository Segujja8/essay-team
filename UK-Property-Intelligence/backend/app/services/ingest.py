"""Bulk ingestion of open datasets into PostgreSQL, plus a DB-backed sold-price provider.

HM Land Registry Price Paid Data (PPD)
    Download the monthly or yearly CSV from GOV.UK ("Price Paid Data"). The file has no header
    and 16 columns: transaction id, price, date, postcode, property type (D/S/T/F/O), old/new
    (Y/N), duration (F/L), PAON, SAON, street, locality, town, district, county, PPD category
    (A/B), record status (A/C/D). Licence: OGL v3; attribution "Contains HM Land Registry data
    © Crown copyright and database right". Ingestion is FUNCTIONAL and tested with a fixture.

Postcode centroids
    PPD has no coordinates. Load centroids from the ONS Postcode Directory (ONSPD) or any CSV
    with ``postcode, lat, lon`` columns (``pcds``/``lat``/``long`` in ONSPD).
"""

from __future__ import annotations

import csv
import math
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db import models as m
from app.domain.enums import Nation, PropertyType, Tenure
from app.domain.geo import haversine_miles, normalise_postcode, postcode_outward
from app.domain.models import GeoPoint, SoldTransaction
from app.providers.base import Capability, IntegrationStatus, ProviderInfo, SoldPriceProvider

log = get_logger(__name__)

PPD_TYPE = {"D": PropertyType.DETACHED, "S": PropertyType.SEMI_DETACHED, "T": PropertyType.TERRACED,
            "F": PropertyType.FLAT, "O": PropertyType.OTHER}
PPD_TENURE = {"F": Tenure.FREEHOLD, "L": Tenure.LEASEHOLD}


def ingest_ppd_csv(db: Session, path: Path, batch: int = 5000, include_category_b: bool = False) -> dict[str, int]:
    """Load (insert/update/delete per record status) PPD rows. Returns counts."""
    counts = {"inserted_or_updated": 0, "deleted": 0, "skipped": 0}
    now = datetime.now(UTC)
    buf: list[dict] = []
    is_pg = db.bind.dialect.name == "postgresql"

    def flush() -> None:
        if not buf:
            return
        if is_pg:
            stmt = pg_insert(m.SoldTransactionRecord).values(buf)
            stmt = stmt.on_conflict_do_update(
                constraint="uq_sold_source_tx",
                set_={k: stmt.excluded[k] for k in ("price", "date", "postcode", "address", "property_type",
                                                    "tenure", "new_build", "record_status", "retrieved_at")})
            db.execute(stmt)
        else:
            for r in buf:
                existing = db.scalar(select(m.SoldTransactionRecord).where(
                    m.SoldTransactionRecord.source == r["source"],
                    m.SoldTransactionRecord.transaction_id == r["transaction_id"]))
                if existing:
                    for k, v in r.items():
                        setattr(existing, k, v)
                else:
                    db.add(m.SoldTransactionRecord(**r))
        buf.clear()

    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.reader(fh):
            if len(row) < 16:
                counts["skipped"] += 1
                continue
            tx, price, dt, pc, ptype, new, dur, paon, saon, street, locality, town, _district, _county, cat, status = \
                row[:16]
            tx = tx.strip("{}")
            if status == "D":
                db.execute(m.SoldTransactionRecord.__table__.delete().where(
                    m.SoldTransactionRecord.source == "hmlr_ppd", m.SoldTransactionRecord.transaction_id == tx))
                counts["deleted"] += 1
                continue
            if (cat != "A" and not include_category_b) or not pc or ptype not in PPD_TYPE:
                counts["skipped"] += 1
                continue
            addr = ", ".join(x for x in [saon, paon, street, locality, town] if x)
            buf.append({
                "source": "hmlr_ppd", "transaction_id": tx, "price": int(price), "date": date.fromisoformat(dt[:10]),
                "postcode": normalise_postcode(pc), "address": addr.title(), "property_type": PPD_TYPE[ptype].value,
                "tenure": PPD_TENURE.get(dur, Tenure.UNKNOWN).value, "new_build": new == "Y",
                "record_status": status or "A", "retrieved_at": now, "is_synthetic": False,
            })
            counts["inserted_or_updated"] += 1
            if len(buf) >= batch:
                flush()
    flush()
    _attach_coordinates(db)
    db.commit()
    log.info("ppd_ingested", path=str(path), **counts)
    return counts


def ingest_postcode_centroids(db: Session, path: Path, source: str = "onspd") -> int:
    n = 0
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            pc = row.get("postcode") or row.get("pcds")
            lat = row.get("lat")
            lon = row.get("lon") or row.get("long")
            if not pc or not lat or not lon:
                continue
            la, lo = float(lat), float(lon)
            if la > 90 or la < 49:  # ONSPD uses 99.999999 for no grid reference
                continue
            db.merge(m.PostcodeLocation(postcode=normalise_postcode(pc), lat=la, lon=lo, source=source))
            n += 1
    db.flush()
    _attach_coordinates(db)
    db.commit()
    return n


def _attach_coordinates(db: Session) -> None:
    db.execute(text("""
        UPDATE sold_transactions SET
          lat = (SELECT lat FROM postcode_locations p WHERE p.postcode = sold_transactions.postcode),
          lon = (SELECT lon FROM postcode_locations p WHERE p.postcode = sold_transactions.postcode)
        WHERE lat IS NULL
          AND EXISTS (SELECT 1 FROM postcode_locations p WHERE p.postcode = sold_transactions.postcode)
    """))


class DatabaseSoldProvider(SoldPriceProvider):
    """Sold prices from the local database (populated by :func:`ingest_ppd_csv`).

    Uses PostGIS ``ST_DWithin`` on PostgreSQL and a bounding box + haversine elsewhere.
    """

    info = ProviderInfo(
        key="ppd_database",
        name="HM Land Registry PPD (local bulk copy)",
        capabilities=(Capability.SOLD,),
        status=IntegrationStatus.FUNCTIONAL,
        coverage=(Nation.ENGLAND, Nation.WALES),
        licence="OGL v3 - Contains HM Land Registry data © Crown copyright and database right",
        homepage="https://www.gov.uk/government/statistical-data-sets/price-paid-data-downloads",
        notes="Functional once PPD CSVs and postcode centroids are ingested (make ingest-ppd).",
    )

    def __init__(self, session_factory=None) -> None:
        if session_factory is None:
            from app.db.session import get_sessionmaker

            session_factory = get_sessionmaker()
        self.session_factory = session_factory

    def sold_near(self, *, postcode, location, radius_miles, since, property_types=None) -> list[SoldTransaction]:
        with self.session_factory() as db:
            q = select(m.SoldTransactionRecord).where(m.SoldTransactionRecord.date >= since,
                                                      m.SoldTransactionRecord.is_synthetic.is_(False))
            if property_types:
                q = q.where(m.SoldTransactionRecord.property_type.in_([p.value for p in property_types]))
            if location is not None:
                if db.bind.dialect.name == "postgresql":
                    q = q.where(text("ST_DWithin(geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, "
                                     ":metres)")).params(lon=location.lon, lat=location.lat,
                                                         metres=radius_miles * 1609.344)
                else:
                    dlat = radius_miles / 69.0
                    dlon = radius_miles / (69.0 * max(0.1, math.cos(math.radians(location.lat))))
                    q = q.where(m.SoldTransactionRecord.lat.between(location.lat - dlat, location.lat + dlat),
                                m.SoldTransactionRecord.lon.between(location.lon - dlon, location.lon + dlon))
            else:
                q = q.where(m.SoldTransactionRecord.postcode.like(postcode_outward(postcode) + " %"))
            rows = db.scalars(q.limit(2000)).all()
        out = []
        for r in rows:
            loc = GeoPoint(lat=r.lat, lon=r.lon) if r.lat is not None else None
            if location is not None and loc is not None and haversine_miles(location, loc) > radius_miles:
                continue
            out.append(SoldTransaction(
                source=r.source, transaction_id=r.transaction_id, price=r.price, date=r.date, postcode=r.postcode,
                address=r.address, property_type=PropertyType(r.property_type), tenure=Tenure(r.tenure),
                new_build=r.new_build, location=loc, bedrooms=r.bedrooms, floor_area_sqm=r.floor_area_sqm,
                floor_area_source=r.floor_area_source, retrieved_at=r.retrieved_at,
            ))
        return out
