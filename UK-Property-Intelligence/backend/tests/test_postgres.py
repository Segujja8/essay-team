"""Integration tests against real PostgreSQL + PostGIS (run in CI; skipped without a database).

Set UKPI_TEST_DATABASE_URL, e.g. postgresql+psycopg://ukpi:ukpi@localhost:5432/ukpi_test
"""

import os
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

URL = os.environ.get("UKPI_TEST_DATABASE_URL")
pytestmark = [pytest.mark.postgres, pytest.mark.skipif(not URL, reason="UKPI_TEST_DATABASE_URL not set")]
FX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def engine():
    from alembic.config import Config

    from alembic import command

    eng = create_engine(URL)
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).parents[1] / "alembic"))
    cfg.set_main_option("sqlalchemy.url", URL)
    command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


def test_postgis_radius_query(engine):
    from app.domain.models import GeoPoint
    from app.services.ingest import DatabaseSoldProvider, ingest_postcode_centroids, ingest_ppd_csv

    S = sessionmaker(bind=engine)
    with S() as db:
        ingest_ppd_csv(db, FX / "ppd_sample.csv")
        ingest_postcode_centroids(db, FX / "postcodes.csv")
        n = db.execute(text("SELECT count(*) FROM sold_transactions WHERE geom IS NOT NULL")).scalar()
        assert n == 3
    p = DatabaseSoldProvider(S)
    near = p.sold_near(postcode="M1 1AA", location=GeoPoint(lat=53.481, lon=-2.237), radius_miles=0.1,
                       since=date(2024, 1, 1))
    assert {t.postcode for t in near} == {"M1 1AA", "M1 1AB"}  # M2 2BB is ~0.3 miles away


def test_search_persists_on_postgres(engine, providers):
    from app.domain.models import SearchCriteria
    from app.services.search import run_and_save

    S = sessionmaker(bind=engine, expire_on_commit=False)
    with S() as db:
        run, outcome = run_and_save(db, SearchCriteria(postcode="ZZ2 1AA", radius_miles=10),
                                    {"explain": False}, providers=providers)
        assert run.n_results == len(outcome.analyses) > 0
        cnt = db.execute(text("SELECT count(*) FROM analyses WHERE report->'valuation' IS NOT NULL")).scalar()
        assert cnt == run.n_results
        geo = db.execute(text("SELECT count(*) FROM properties WHERE geom IS NOT NULL")).scalar()
        assert geo == run.n_results
