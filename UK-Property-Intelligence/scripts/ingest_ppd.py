#!/usr/bin/env python3
"""Load HM Land Registry Price Paid Data and postcode centroids into the database.

Download (OGL v3):
  * PPD: https://www.gov.uk/government/statistical-data-sets/price-paid-data-downloads
  * Postcode centroids: ONS Postcode Directory (ONSPD) CSV from the ONS Open Geography Portal

Run from backend/:
  python ../scripts/ingest_ppd.py --postcodes ONSPD.csv --ppd pp-2025.csv pp-monthly-update.csv
Then set UKPI_SOLD_PROVIDERS=ppd_database.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from app.db.session import get_sessionmaker
from app.services.ingest import ingest_postcode_centroids, ingest_ppd_csv


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--postcodes", type=Path, help="CSV with postcode/pcds, lat, lon/long columns")
    ap.add_argument("--ppd", type=Path, nargs="*", default=[], help="PPD CSV files (no header)")
    ap.add_argument("--include-category-b", action="store_true")
    args = ap.parse_args()
    with get_sessionmaker()() as db:
        if args.postcodes:
            print(f"postcode centroids loaded: {ingest_postcode_centroids(db, args.postcodes)}")
        for f in args.ppd:
            print(f, ingest_ppd_csv(db, f, include_category_b=args.include_category_b))


if __name__ == "__main__":
    main()
