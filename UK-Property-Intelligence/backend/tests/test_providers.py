import json
from datetime import date
from pathlib import Path

import httpx
import pytest
from sqlalchemy.orm import sessionmaker

from app.core.errors import ProviderError, ProviderNotImplemented
from app.db.models import Base, SoldTransactionRecord
from app.db.session import get_engine
from app.domain.enums import DataStatus, Nation, PropertyType, Tenure
from app.domain.models import GeoPoint, SearchCriteria
from app.providers.files import CsvListingProvider
from app.providers.open_data import (
    EnvironmentAgencyFloodProvider,
    LandRegistryPpdSparqlProvider,
    PlanningDataProvider,
    PostcodesIoGeocoder,
    UkHpiProvider,
)
from app.providers.stubs import LicensedListingFeedProvider, RegistersOfScotlandProvider
from app.services.ingest import DatabaseSoldProvider, ingest_postcode_centroids, ingest_ppd_csv

FX = Path(__file__).parent / "fixtures"


def transport(handler):
    return httpx.MockTransport(handler)


def test_postcodes_io_parses_and_handles_404():
    def handler(req: httpx.Request):
        if req.url.path.endswith("/postcodes/M11AA"):
            return httpx.Response(200, json={"status": 200, "result": {
                "postcode": "M1 1AA", "latitude": 53.48, "longitude": -2.237, "country": "England",
                "admin_district": "Manchester", "region": "North West", "lsoa": "Manchester 054C", "codes": {}}})
        return httpx.Response(404, json={"status": 404, "error": "Postcode not found"})

    g = PostcodesIoGeocoder(transport=transport(handler))
    r = g.geocode("m11aa")
    assert r.nation == Nation.ENGLAND and r.region == "manchester" and r.location.lat == 53.48
    assert g.geocode("ZZ9 9ZZ") is None


def test_land_registry_sparql_parsing():
    seen = {"queries": []}

    def handler(req: httpx.Request):
        if req.url.host == "api.postcodes.io":
            seen["radius"] = req.url.params["radius"]
            return httpx.Response(200, json={"status": 200, "result": [
                {"postcode": "M1 1AA", "latitude": 53.48, "longitude": -2.237},
                {"postcode": "M1 1AB", "latitude": 53.481, "longitude": -2.238},
                {"postcode": 'M1" } DROP', "latitude": 53.4, "longitude": -2.2},  # malformed: never queried
            ]})
        seen["queries"].append(req.url.params["query"])
        tx = {"tx": {"value": "http://landregistry.data.gov.uk/data/ppi/transaction/ABC-123/current"},
              "amount": {"value": "250000"}, "date": {"value": "2025-06-13"}, "postcode": {"value": "M1 1AB"},
              "paon": {"value": "12"}, "street": {"value": "EXAMPLE STREET"}, "town": {"value": "MANCHESTER"},
              "ptype": {"value": "terraced"}, "estate": {"value": "freehold"}, "newbuild": {"value": "false"}}
        return httpx.Response(200, json={"results": {"bindings": [tx, tx]}})

    p = LandRegistryPpdSparqlProvider(transport=transport(handler))
    loc = GeoPoint(lat=53.48, lon=-2.237)
    txs = p.sold_near(postcode="M1 1AA", location=loc, radius_miles=5, since=date(2024, 1, 1))
    q = seen["queries"][0]
    assert '"M1 1AA" "M1 1AB"' in q and "DROP" not in q and "2024-01-01" in q
    assert seen["radius"] == "2000"  # capped at the postcodes.io maximum
    assert len(txs) == 1  # duplicate bindings collapsed
    t = txs[0]
    assert t.transaction_id == "ABC-123" and t.price == 250000 and t.property_type == PropertyType.TERRACED
    assert t.tenure == Tenure.FREEHOLD and t.floor_area_sqm is None and t.location.lat == 53.481
    # second call with the same radius reuses the cached postcode list
    p.sold_near(postcode="M1 1AA", location=loc, radius_miles=5, since=date(2024, 1, 1))
    assert len(seen["queries"]) == 2
    # malformed subject postcode yields no query
    assert p.sold_near(postcode='M1" } DROP', location=None, radius_miles=1, since=date(2024, 1, 1)) == []


def test_ukhpi_adjust():
    idx = {"2024-01": 100.0, "2026-01": 110.0}

    def handler(req: httpx.Request):
        month = req.url.path.split("/month/")[1].removesuffix(".json")
        if month in idx:
            return httpx.Response(200, json={"result": {"primaryTopic": {"housePriceIndex": idx[month]}}})
        return httpx.Response(200, json={"result": {"primaryTopic": "elda:missingEndpoint"}})

    p = UkHpiProvider(transport=transport(handler))
    assert p.adjust(200_000, "manchester", date(2024, 1, 15), date(2026, 1, 3)) == pytest.approx(220_000)
    assert p.index("manchester", date(2020, 1, 1)) is None
    # latest months are not yet published: fall back to the most recent published month
    assert p.adjust(200_000, "manchester", date(2024, 1, 15), date(2026, 3, 8)) == pytest.approx(220_000)
    # nothing published within the look-back window -> no adjustment
    idx.pop("2026-01")
    p._cache.clear()
    assert p.adjust(200_000, "manchester", date(2024, 1, 15), date(2026, 3, 8)) is None


def test_ea_flood_separates_warning_from_alert_areas():
    items = {"items": [{"notation": "123WAF961", "label": "River Example catchment"}]}

    def handler(req):
        return httpx.Response(200, json=items)

    p = EnvironmentAgencyFloodProvider(transport=transport(handler))
    fa = p.assess(GeoPoint(lat=53.4, lon=-2.2))
    assert fa.in_warning_area is False and fa.long_term_risk is None  # catchment-wide alert area only
    assert "ALERT" in fa.detail
    items["items"].append({"notation": "123FWF737", "label": "River Example at Testville"})
    fa = p.assess(GeoPoint(lat=53.4, lon=-2.2))
    assert fa.in_warning_area is True and "Testville" in fa.detail


def test_planning_data_parsing_and_incomplete_coverage():
    def handler(req):
        assert "article-4-direction-area" in req.url.params.get_list("dataset")
        return httpx.Response(200, json={"entities": [{"dataset": "article-4-direction-area",
                                                        "name": "HMO Article 4", "reference": "A4-1"}]})

    p = PlanningDataProvider(transport=transport(handler))
    cons = p.constraints(GeoPoint(lat=53.4, lon=-2.2))
    assert cons[0].kind == "article_4_direction" and p.complete_coverage is False


def test_http_errors_become_provider_errors(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(503)

    with pytest.raises(ProviderError):
        EnvironmentAgencyFloodProvider(transport=transport(handler)).assess(GeoPoint(lat=53.4, lon=-2.2))
    assert calls["n"] == 4  # 1 + 3 retries


def test_stubs_raise_not_implemented():
    with pytest.raises(ProviderNotImplemented):
        LicensedListingFeedProvider().search(SearchCriteria(), None)
    with pytest.raises(ProviderNotImplemented):
        RegistersOfScotlandProvider().sold_near(postcode="EH1 1AA", location=None, radius_miles=1,
                                                since=date(2024, 1, 1))


def test_csv_listing_provider():
    res = CsvListingProvider(FX / "listings.csv").search(SearchCriteria(radius_miles=5), None)
    assert len(res) == 1  # row without asking price is skipped, not guessed
    lst = res[0]
    assert lst.asking_price.status == DataStatus.REPORTED and lst.asking_price.source == "csv:ExampleFeed"
    assert lst.ground_rent_annual is None and lst.service_charge_annual.value == 1200
    assert [p.price for p in lst.price_history] == [185000, 175000]


def test_ppd_ingest_and_db_provider():
    engine = get_engine("sqlite://")
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    S = sessionmaker(bind=engine)
    with S() as db:
        counts = ingest_ppd_csv(db, FX / "ppd_sample.csv")
        assert counts == {"inserted_or_updated": 3, "deleted": 0, "skipped": 1}  # category B skipped
        assert ingest_postcode_centroids(db, FX / "postcodes.csv") == 3
        counts = ingest_ppd_csv(db, FX / "ppd_update.csv")
        assert counts["deleted"] == 1
        rows = {r.transaction_id: r for r in db.query(SoldTransactionRecord)}
        assert set(rows) == {"A1B2C3D4-0001-0000-0000-000000000001", "A1B2C3D4-0001-0000-0000-000000000002"}
        assert rows["A1B2C3D4-0001-0000-0000-000000000001"].price == 255000  # change record applied
        assert rows["A1B2C3D4-0001-0000-0000-000000000002"].lat == pytest.approx(53.4815)

    p = DatabaseSoldProvider(S)
    near = p.sold_near(postcode="M1 1AA", location=GeoPoint(lat=53.481, lon=-2.237), radius_miles=0.5,
                       since=date(2024, 1, 1))
    assert {t.postcode for t in near} == {"M1 1AA", "M1 1AB"}
    flats = p.sold_near(postcode="M1 1AA", location=None, radius_miles=1, since=date(2024, 1, 1),
                        property_types=[PropertyType.FLAT])
    assert len(flats) == 1 and flats[0].tenure == Tenure.LEASEHOLD
    _ = json
