"""Search service: builds providers, runs the agent pipeline and persists results."""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from typing import Any

from sqlalchemy.orm import Session

from app.agents.pipeline import AnalysisOptions, Orchestrator, SearchOutcome
from app.calc.tax import BuyerProfile
from app.db import models as m
from app.domain.models import SearchCriteria
from app.providers.registry import ProviderSet, build_providers


@lru_cache
def default_providers() -> ProviderSet:
    return build_providers()


def options_from_dict(d: dict[str, Any] | None) -> AnalysisOptions:
    d = d or {}
    buyer = BuyerProfile(**d.get("buyer", {}))
    return AnalysisOptions(
        buyer=buyer,
        cost_overrides=d.get("cost_overrides", {}),
        weight_override=d.get("weight_override"),
        user_inputs=d.get("user_inputs", {}),
        legal_packs=d.get("legal_packs", {}),
        explain=d.get("explain", True),
    )


def run_and_save(
    db: Session,
    criteria: SearchCriteria,
    options: dict[str, Any] | None = None,
    saved: m.SavedSearch | None = None,
    providers: ProviderSet | None = None,
    today: date | None = None,
) -> tuple[m.SearchRun, SearchOutcome]:
    from app.services.persistence import save_outcome

    orch = Orchestrator(providers or default_providers(), today=today)
    outcome = orch.run_search(criteria, options_from_dict(options))
    run = save_outcome(db, outcome, saved)
    return run, outcome
