import csv
import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_db, get_providers
from app.db.models import Base
from app.db.session import get_engine
from app.domain.models import SearchCriteria
from app.main import app
from app.providers.mock.provider import MockProvider
from app.providers.registry import ProviderSet


class ShiftingMock(MockProvider):
    """Mock whose first listing drops 10% in price after the first search."""

    calls = 0

    def search(self, criteria: SearchCriteria, centre):
        res = super().search(criteria, centre)
        ShiftingMock.calls += 1
        if ShiftingMock.calls > 1:
            for i, lst in enumerate(res):
                if lst.provider_listing_id == "MOCK-SYNTHTOWN-000":
                    ap = lst.asking_price.model_copy(update={"value": int(lst.asking_price.value * 0.9)})
                    res[i] = lst.model_copy(update={"asking_price": ap})
        return res


@pytest.fixture()
def client():
    engine = get_engine("sqlite://")
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    mock = ShiftingMock()
    ShiftingMock.calls = 0
    ps = ProviderSet(listings=[mock], sold=[mock], rent=[mock], epc=[mock], flood=[mock], planning=[mock],
                     geocoder=mock, hpi=mock)

    def _db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_providers] = lambda: ps
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_search_report_and_export(client):
    r = client.post("/api/v1/searches/run", json={"criteria": {"postcode": "ZZ1 1AA", "radius_miles": 10}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["run"]["synthetic"] is True
    results = body["results"]
    assert results and [x["rank"] for x in results] == list(range(1, len(results) + 1))
    scores = [x["summary"]["score"] for x in results]
    assert scores == sorted(scores, reverse=True)
    assert all(x["summary"]["nation"] == "england" for x in results)

    aid = results[0]["id"]
    rep = client.get(f"/api/v1/analyses/{aid}").json()["report"]
    assert {"valuation", "rent", "finance", "risk", "score", "explanation"} <= rep.keys()
    assert rep["valuation"]["fair_value"]["status"] == "synthetic"
    assert set(rep["finance"]["scenarios"]) == {"optimistic", "realistic", "pessimistic"}

    md = client.get(f"/api/v1/analyses/{aid}/report.md")
    assert md.status_code == 200 and "SYNTHETIC DATA" in md.text

    rows = client.get("/api/v1/analyses", params={"sort": "yield"}).json()
    ys = [x["summary"]["gross_yield_pct"] for x in rows if x["summary"]["gross_yield_pct"] is not None]
    assert ys == sorted(ys, reverse=True)

    exp = client.get(f"/api/v1/runs/{body['run']['id']}/export.csv")
    parsed = list(csv.DictReader(io.StringIO(exp.text)))
    assert len(parsed) == len(results) and parsed[0]["synthetic"] == "True"


def test_min_yield_filter_excludes_unknown(client):
    r = client.post("/api/v1/searches/run", json={"criteria": {"radius_miles": 50, "strategy": "hmo",
                                                                "min_gross_yield_pct": 1}})
    run = r.json()["run"]
    # HMO room rents are not available from mock providers, so yield is unknown and excluded (not assumed)
    assert run["n_results"] == 0 and run["excluded_counts"]["yield_unknown"] > 0


def test_saved_search_alerts_and_history(client):
    created = client.post("/api/v1/saved-searches", json={
        "name": "Synthtown BTL", "criteria": {"postcode": "ZZ1 1AA", "radius_miles": 10},
        "interval_minutes": 60, "alert_min_score": 0, "alert_min_price_drop_pct": 3})
    assert created.status_code == 201
    sid = created.json()["id"]
    first = client.post(f"/api/v1/saved-searches/{sid}/run").json()
    alerts = client.get("/api/v1/alerts").json()
    assert alerts and all(a["alert_type"] == "new_opportunity" for a in alerts)
    n_first = len(alerts)

    client.post(f"/api/v1/saved-searches/{sid}/run")
    alerts = client.get("/api/v1/alerts").json()
    drops = [a for a in alerts if a["alert_type"] == "price_reduction"]
    assert len(drops) == 1 and "10.0%" in drops[0]["message"]
    assert len([a for a in alerts if a["alert_type"] == "new_opportunity"]) == n_first  # no duplicates

    read = client.post(f"/api/v1/alerts/{drops[0]['id']}/read").json()
    assert read["read_at"] is not None
    assert len(client.get(f"/api/v1/saved-searches/{sid}/runs").json()) == 2

    pid = next(x for x in first["results"] if x["summary"]["provider_listing_id"] == "MOCK-SYNTHTOWN-000")["property_id"]
    hist = client.get(f"/api/v1/properties/{pid}/history").json()
    prices = [p["price"] for p in hist["listings"][0]["prices"]]
    assert prices[-1] < prices[-2]
    assert len(hist["analyses"]) == 2
    assert any(d["field"] == "asking_price" for d in hist["data_points"])

    upd = client.patch(f"/api/v1/saved-searches/{sid}", json={"active": False}).json()
    assert upd["active"] is False
    assert client.delete(f"/api/v1/saved-searches/{sid}").status_code == 204
    assert client.get(f"/api/v1/saved-searches/{sid}").status_code == 404


def test_calculators(client):
    t = client.post("/api/v1/calc/tax", json={"price": 300000, "nation": "england"}).json()
    assert t["total"] == 20000
    f = client.post("/api/v1/calc/finance", json={"purchase_price": 200000, "nation": "england",
                                                  "monthly_rent": 1100}).json()
    assert f["scenarios"]["realistic"]["gross_yield_pct"] == pytest.approx(6.6)
    bad = client.post("/api/v1/calc/finance", json={"purchase_price": -5, "nation": "england"})
    assert bad.status_code == 422


def test_providers_catalogue_is_honest(client):
    cat = {p["key"]: p for p in client.get("/api/v1/providers").json()["catalogue"]}
    assert cat["mock"]["synthetic"] is True
    assert cat["licensed_listing_feed"]["status"] == "not_implemented"
    assert cat["registers_of_scotland"]["status"] == "not_implemented"
    assert cat["land_registry_ppd"]["status"] == "functional"
    assert cat["epc_england_wales"]["status"] == "implemented_unverified"
    assert cat["ppd_database"]["status"] == "functional"


def test_legal_pack_extraction_fallback(client):
    text = ("The property is leasehold with 72 years remaining. Ground rent £350 per annum, doubling every 25 years. "
            "The buyer shall pay a contribution towards the seller's costs of £1,500 plus VAT. "
            "Completion will take place 20 working days after exchange.")
    r = client.post("/api/v1/documents/legal-pack/extract", json={"text": text}).json()
    f = r["findings"]
    assert r["method"] == "keyword_fallback"
    assert f["lease_years_remaining"] == 72 and f["ground_rent_annual"] == 350
    assert f["buyer_pays_seller_costs"] == 1500 and f["completion_days"] == 20


def test_not_found_error_shape(client):
    r = client.get("/api/v1/analyses/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_analyse_manual_property(client):
    body = {"property": {"address": "1 Test Street, Synthtown", "postcode": "ZZ1 1AA", "property_type": "terraced",
                         "bedrooms": 3, "tenure": "freehold", "asking_price": 150000, "monthly_rent": 900},
            "strategy": "buy_to_let"}
    r = client.post("/api/v1/properties/analyse", json=body)
    assert r.status_code == 200, r.text
    row = r.json()["results"][0]
    s = row["summary"]
    assert s["provider"] == "manual" and s["asking_price"] == 150000
    assert s["monthly_rent"] == 900 and s["rent_status"] == "user_input"
    detail = client.get(f"/api/v1/analyses/{row['id']}").json()
    assert "Entered manually" in str(detail["report"])
    # same address again -> same property, so history accumulates
    r2 = client.post("/api/v1/properties/analyse", json={**body, "property": {**body["property"], "asking_price": 140000}})
    assert r2.json()["results"][0]["property_id"] == row["property_id"]
    hist = client.get(f"/api/v1/properties/{row['property_id']}/history").json()
    assert len(hist["analyses"]) == 2


def test_analyse_manual_property_validation(client):
    r = client.post("/api/v1/properties/analyse", json={"property": {"postcode": "ZZ1 1AA", "property_type": "flat",
                                                                       "asking_price": -5}})
    assert r.status_code == 422
