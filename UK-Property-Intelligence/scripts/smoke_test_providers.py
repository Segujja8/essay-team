#!/usr/bin/env python3
"""Live smoke test for the open-data adapters (needs outbound internet).

Each adapter is marked IMPLEMENTED_UNVERIFIED until this script passes against the live service.
It makes a handful of polite requests and prints PASS/FAIL per adapter. It never writes data.

Run from backend/:  python ../scripts/smoke_test_providers.py --postcode "SW1A 1AA"
"""

from __future__ import annotations

import argparse
import traceback
from datetime import date

from app.domain.models import GeoPoint
from app.providers.open_data import (
    EnvironmentAgencyFloodProvider,
    EpcOpenDataCommunitiesProvider,
    LandRegistryPpdSparqlProvider,
    PlanningDataProvider,
    PostcodesIoGeocoder,
    UkHpiProvider,
)


def check(name, fn):
    try:
        out = fn()
        print(f"PASS {name}: {out}")
        return True
    except Exception as exc:  # report and continue
        print(f"FAIL {name}: {type(exc).__name__}: {exc}")
        traceback.print_exc(limit=1)
        return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--postcode", default="SW1A 1AA")
    ap.add_argument("--hpi-region", default="city-of-westminster")
    args = ap.parse_args()
    geo = {}

    def geocode():
        g = PostcodesIoGeocoder().geocode(args.postcode)
        assert g is not None, "postcode not found"
        geo["loc"] = g.location
        return f"{g.postcode} -> {g.location.lat:.4f},{g.location.lon:.4f} {g.nation.value} region={g.region}"

    results = [check("postcodes_io", geocode)]
    loc = geo.get("loc", GeoPoint(lat=51.501, lon=-0.1416))
    results.append(check("land_registry_ppd", lambda: f"{len(LandRegistryPpdSparqlProvider(limit=20).sold_near(postcode=args.postcode, location=None, radius_miles=1, since=date(date.today().year - 2, 1, 1)))} sales"))  # noqa: E501
    results.append(check("ukhpi", lambda: UkHpiProvider().index(args.hpi_region, date(date.today().year - 1, 1, 1))))
    results.append(check("ea_flood_monitoring", lambda: EnvironmentAgencyFloodProvider().assess(loc).detail))
    results.append(check("planning_data_gov_uk", lambda: [c.name for c in PlanningDataProvider().constraints(loc)][:5]))
    epc = lambda: len(EpcOpenDataCommunitiesProvider().by_postcode(args.postcode))  # noqa: E731
    results.append(check("epc_england_wales (needs key)", epc))
    print(f"\n{sum(results)}/{len(results)} adapters passed")


if __name__ == "__main__":
    main()
