#!/usr/bin/env python3
"""Seed the database with demo runs on SYNTHETIC mock data (one per strategy) and a saved search.

Run from backend/:  python ../scripts/seed_demo.py
"""

from __future__ import annotations

from app.db import models as m
from app.db.session import get_sessionmaker
from app.domain.enums import Strategy
from app.domain.models import SearchCriteria
from app.providers.mock.provider import MockProvider
from app.providers.registry import ProviderSet
from app.services.search import run_and_save


def main() -> None:
    mock = MockProvider()
    ps = ProviderSet(listings=[mock], sold=[mock], rent=[mock], epc=[mock], flood=[mock], planning=[mock],
                     geocoder=mock, hpi=mock)
    with get_sessionmaker()() as db:
        saved = m.SavedSearch(name="Synthtown buy-to-let (demo)",
                              criteria=SearchCriteria(postcode="ZZ1 1AA", radius_miles=10).model_dump(mode="json"),
                              options={}, interval_minutes=1440, alert_min_score=60)
        db.add(saved)
        db.commit()
        run_and_save(db, SearchCriteria.model_validate(saved.criteria), {}, saved=saved, providers=ps)
        for strategy in [Strategy.FLIP, Strategy.BRR, Strategy.HMO, Strategy.RESIDENTIAL, Strategy.BUY_TO_LET]:
            run, _ = run_and_save(db, SearchCriteria(radius_miles=50, strategy=strategy), {}, providers=ps)
            print(f"{strategy.value:12s} run {run.id}: {run.n_results} properties")
    print("Seeded synthetic demo data. Open http://localhost:3000")


if __name__ == "__main__":
    main()
