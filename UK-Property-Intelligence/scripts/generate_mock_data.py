#!/usr/bin/env python3
"""Generate SYNTHETIC mock data for local development and tests.

Nothing produced here describes a real property, transaction or rent. Towns, streets and
postcodes are fictional (postcode area "ZZ" does not exist in the UK), and every record is
marked ``is_synthetic: true``. Output is deterministic for a given seed.

Usage: python scripts/generate_mock_data.py [--seed 42] [--out data/mock]
"""

from __future__ import annotations

import argparse
import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

NOTICE = "SYNTHETIC DATA FOR LOCAL DEVELOPMENT ONLY. Not real properties, prices, rents or transactions."
TODAY = date(2026, 12, 1)

TOWNS = [
    # key, name, nation, outward prefix, lat, lon, base £/sqm, base 2-bed rent
    ("synthtown", "Synthtown", "england", "ZZ1", 53.4800, -2.2400, 2600, 1050),
    ("mockford", "Mockford", "wales", "ZZ2", 51.4800, -3.1800, 2300, 950),
    ("fakeburgh", "Fakeburgh", "scotland", "ZZ3", 55.8600, -4.2500, 2100, 900),
    ("demoville", "Demoville", "northern_ireland", "ZZ4", 54.6000, -5.9300, 1700, 800),
]
STREETS = ["Example Street", "Sample Road", "Placeholder Avenue", "Fixture Lane", "Testbed Close",
           "Mock Terrace", "Stub Drive", "Dummy Crescent"]
TYPES = [("terraced", 0.35), ("semi_detached", 0.2), ("detached", 0.1), ("flat", 0.3), ("bungalow", 0.05)]
TYPE_FACTOR = {"terraced": 1.0, "semi_detached": 1.05, "detached": 1.15, "flat": 0.95, "bungalow": 1.05,
               "maisonette": 0.95}


def hpi(month: date, town_idx: int) -> float:
    """Synthetic monthly index: ~3%/yr trend plus a small seasonal wiggle."""
    months = (month.year - 2015) * 12 + month.month - 1
    growth = [0.030, 0.026, 0.024, 0.035][town_idx] / 12
    return round(100 * (1 + growth) ** months * (1 + 0.004 * math.sin(months / 2)), 3)


def pick_type(rng: random.Random) -> str:
    r, acc = rng.random(), 0.0
    for t, p in TYPES:
        acc += p
        if r <= acc:
            return t
    return "terraced"


def beds_for(t: str, rng: random.Random) -> int:
    return {"flat": rng.choice([1, 1, 2, 2, 2, 3]), "terraced": rng.choice([2, 2, 3, 3, 4]),
            "semi_detached": rng.choice([3, 3, 3, 4]), "detached": rng.choice([3, 4, 4, 5]),
            "bungalow": rng.choice([2, 2, 3])}[t]


def area_for(t: str, beds: int, rng: random.Random) -> float:
    base = {"flat": 28, "terraced": 30, "semi_detached": 32, "detached": 36, "bungalow": 32}[t]
    return round(base * beds + 18 + rng.uniform(-8, 8), 1)


def jitter(lat: float, lon: float, rng: random.Random, km: float) -> tuple[float, float]:
    d = rng.uniform(0, km) / 111.0
    a = rng.uniform(0, 2 * math.pi)
    return round(lat + d * math.cos(a), 6), round(lon + d * math.sin(a) / math.cos(math.radians(lat)), 6)


def postcode(prefix: str, rng: random.Random) -> str:
    return f"{prefix} {rng.randint(1, 9)}{rng.choice('ABDEFGHJLNPQRSTUWXY')}{rng.choice('ABDEFGHJLNPQRSTUWXY')}"


def model_value(ppsqm: float, t: str, area: float, rng: random.Random, noise: float = 0.08) -> float:
    return ppsqm * area * TYPE_FACTOR[t] * (1 + rng.uniform(-noise, noise))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "data" / "mock"))
    args = ap.parse_args()
    rng = random.Random(args.seed)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    sold, rents, listings, epcs, hpi_rows, geo = [], [], [], [], [], []
    planning = [
        {"kind": "article_4_direction", "name": "Synthtown HMO Article 4 Direction (synthetic)",
         "reference": "A4-SYN-001", "lat": 53.4830, "lon": -2.2350, "radius_m": 900,
         "detail": "Removes permitted development for C3 to C4 (small HMO) change of use."},
        {"kind": "conservation_area", "name": "Old Mockford Conservation Area (synthetic)",
         "reference": "CA-MOC-01", "lat": 51.4820, "lon": -3.1750, "radius_m": 500, "detail": None},
        {"kind": "selective_licensing", "name": "Fakeburgh Central licensing area (synthetic)",
         "reference": "SL-FAK-01", "lat": 55.8590, "lon": -4.2480, "radius_m": 700, "detail": None},
    ]
    flood = [
        {"lat": 51.4760, "lon": -3.1850, "radius_m": 600, "in_warning_area": True,
         "long_term_risk": "high", "detail": "Synthetic river flood zone"},
        {"lat": 54.6040, "lon": -5.9250, "radius_m": 400, "in_warning_area": True,
         "long_term_risk": "medium", "detail": "Synthetic coastal flood zone"},
    ]

    for ti, (key, name, nation, prefix, lat, lon, ppsqm, rent2) in enumerate(TOWNS):
        # HPI series 2015-01 .. TODAY
        m = date(2015, 1, 1)
        while m <= TODAY:
            hpi_rows.append({"region": key, "month": m.isoformat(), "index": hpi(m, ti)})
            m = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
        now_idx = hpi(TODAY.replace(day=1), ti)
        geo.append({"prefix": prefix, "nation": nation, "lat": lat, "lon": lon, "region": key,
                    "admin_district": f"{name} Council (synthetic)"})

        for i in range(140):
            t = pick_type(rng)
            b = beds_for(t, rng)
            area = area_for(t, b, rng)
            d = TODAY - timedelta(days=rng.randint(10, 365 * 3))
            idx = hpi(d.replace(day=1), ti)
            price = model_value(ppsqm, t, area, rng, 0.10) * idx / now_idx
            plat, plon = jitter(lat, lon, rng, 3.5)
            tenure = "leasehold" if t == "flat" else ("freehold" if nation != "scotland" else "ownership")
            sold.append({
                "source": "mock", "transaction_id": f"MOCK-SOLD-{key}-{i:04d}", "price": int(round(price, -2)),
                "date": d.isoformat(), "postcode": postcode(prefix, rng),
                "address": f"{rng.randint(1, 180)} {rng.choice(STREETS)}, {name}", "property_type": t,
                "tenure": tenure, "new_build": rng.random() < 0.04, "lat": plat, "lon": plon,
                "bedrooms": b if rng.random() < 0.55 else None,
                "floor_area_sqm": area if rng.random() < 0.75 else None,
                "floor_area_source": "mock_epc_join", "is_synthetic": True,
            })

        for i in range(45):
            t = pick_type(rng)
            b = beds_for(t, rng)
            r = rent2 * (0.65 + 0.2 * b) * (1 + rng.uniform(-0.1, 0.1))
            plat, plon = jitter(lat, lon, rng, 3.0)
            rents.append({
                "source": "mock", "monthly_rent": int(round(r, -1)), "bedrooms": b, "property_type": t,
                "postcode": postcode(prefix, rng), "lat": plat, "lon": plon,
                "observed_on": (TODAY - timedelta(days=rng.randint(5, 300))).isoformat(),
                "kind": "listing", "is_synthetic": True,
            })

        for i in range(15):
            t = pick_type(rng)
            if i in (0, 1, 2):
                t = "flat"
            b = beds_for(t, rng)
            area = area_for(t, b, rng)
            value = model_value(ppsqm, t, area, rng, 0.03)
            ratio = rng.choice([0.78, 0.85, 0.9, 0.95, 1.0, 1.05, 1.12])
            asking = int(round(value * ratio, -3))
            plat, plon = jitter(lat, lon, rng, 2.5)
            pc = postcode(prefix, rng)
            lid = f"MOCK-{key.upper()}-{i:03d}"
            leasehold = t == "flat" and nation != "scotland"
            tenure = "leasehold" if leasehold else ("ownership" if nation == "scotland" else "freehold")
            first_seen = TODAY - timedelta(days=rng.randint(3, 120))
            history = [{"price": asking, "observed_at": first_seen.isoformat() + "T09:00:00Z", "source": "mock"}]
            if rng.random() < 0.3:
                orig = int(round(asking * rng.uniform(1.04, 1.12), -3))
                history = [
                    {"price": orig, "observed_at": first_seen.isoformat() + "T09:00:00Z", "source": "mock"},
                    {"price": asking, "observed_at": (first_seen + timedelta(days=rng.randint(10, 40))).isoformat()
                     + "T09:00:00Z", "source": "mock"},
                ]
            auction = rng.random() < 0.15
            refurb = rng.random() < 0.2
            desc_bits = [f"A {b} bedroom {t.replace('_', ' ')} in {name} (synthetic listing)."]
            if refurb:
                desc_bits.append(rng.choice([
                    "In need of full modernisation. Cash buyers only.",
                    "Requires refurbishment throughout; ideal investment.",
                    "Fire damaged to rear; sold as seen.",
                ]))
            listing = {
                "provider": "mock", "provider_listing_id": lid, "url": None,
                "address": f"{rng.randint(1, 180)} {rng.choice(STREETS)}, {name}", "postcode": pc,
                "nation": nation, "lat": plat, "lon": plon, "property_type": t, "bedrooms": b,
                "bathrooms": 1 if b < 4 else 2, "floor_area_sqm": area if rng.random() < 0.8 else None,
                "tenure": tenure, "asking_price": asking, "price_history": history,
                "sale_method": "auction" if auction else "private_treaty",
                "auction_date": (TODAY + timedelta(days=rng.randint(10, 40))).isoformat() if auction else None,
                "needs_refurbishment": refurb, "first_seen_at": first_seen.isoformat() + "T09:00:00Z",
                "lease_years_remaining": None, "service_charge_annual": None, "ground_rent_annual": None,
                "ground_rent_review": None, "epc_rating": None, "is_synthetic": True,
            }
            if leasehold:
                listing["lease_years_remaining"] = rng.choice([68, 79, 92, 105, 125, 150, 960, None])
                listing["service_charge_annual"] = rng.choice([900, 1400, 2200, 3600, None])
                listing["ground_rent_annual"] = rng.choice([0, 150, 250, 400, None])
                if rng.random() < 0.3:
                    listing["ground_rent_review"] = "Ground rent doubles every 10 years"
                if rng.random() < 0.25:
                    listing["description_extra"] = "Purpose built block; external cladding remediation ongoing."
            desc = " ".join(desc_bits + ([listing.pop("description_extra")] if "description_extra" in listing else []))
            listing["description"] = desc
            listings.append(listing)

            rating = rng.choice(["B", "C", "C", "D", "D", "D", "E", "E", "F", "G"])
            if rng.random() < 0.85:
                epcs.append({
                    "source": "mock", "lmk_key": f"MOCK-EPC-{lid}", "address": listing["address"], "postcode": pc,
                    "current_rating": rating, "potential_rating": "C" if rating in "DEFG" else rating,
                    "total_floor_area_sqm": area,
                    "inspection_date": (TODAY - timedelta(days=rng.randint(100, 3000))).isoformat(),
                    "is_synthetic": True,
                })

    # Duplicates: the same properties listed by a second (synthetic) agent with slightly different text.
    for src in (listings[3], listings[17], listings[33]):
        dup = dict(src)
        dup["provider"] = "mock"
        dup["provider_listing_id"] = src["provider_listing_id"] + "-AGENT-B"
        dup["address"] = src["address"].replace("Street", "St").replace("Road", "Rd")
        dup["asking_price"] = src["asking_price"] + rng.choice([0, 1000, -1000])
        dup["price_history"] = [{"price": dup["asking_price"], "observed_at": src["first_seen_at"], "source": "mock"}]
        listings.append(dup)

    def dump(name: str, items: list) -> None:
        (out / f"{name}.json").write_text(json.dumps({"_notice": NOTICE, "seed": args.seed, "items": items},
                                                     indent=1) + "\n")

    dump("listings", listings)
    dump("sold", sold)
    dump("rents", rents)
    dump("epc", epcs)
    dump("hpi", hpi_rows)
    dump("geography", geo)
    dump("planning", planning)
    dump("flood", flood)
    print(f"Wrote synthetic data to {out}: {len(listings)} listings, {len(sold)} sold, {len(rents)} rents")


if __name__ == "__main__":
    main()
