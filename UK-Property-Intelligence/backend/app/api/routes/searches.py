from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agents.reporting import csv_export
from app.api.deps import get_db, get_providers
from app.api.schemas import (
    AnalysisRow,
    PropertyAnalysisRequest,
    RunOut,
    SavedSearchIn,
    SavedSearchOut,
    SavedSearchPatch,
    SearchRequest,
    SearchResponse,
)
from app.core.errors import NotFoundError
from app.db import models as m
from app.domain.models import SearchCriteria
from app.providers.registry import ProviderSet
from app.services.search import analyse_property_and_save, run_and_save

router = APIRouter(tags=["searches"])


def _results(db: Session, run_id: str) -> list[m.Analysis]:
    return list(db.scalars(select(m.Analysis).where(m.Analysis.run_id == run_id).order_by(m.Analysis.rank)))


@router.post("/searches/run", response_model=SearchResponse, summary="Run an ad-hoc search and analysis")
def run_search(req: SearchRequest, db: Session = Depends(get_db), providers: ProviderSet = Depends(get_providers)):
    run, _ = run_and_save(db, req.criteria, req.options.model_dump(), providers=providers)
    return SearchResponse(run=RunOut.model_validate(run), results=[AnalysisRow.model_validate(a) for a in _results(db, run.id)])


@router.post("/properties/analyse", response_model=SearchResponse,
             summary="Analyse one property you found yourself (live data, no listing feed needed)")
def analyse_property(req: PropertyAnalysisRequest, db: Session = Depends(get_db),
                     providers: ProviderSet = Depends(get_providers)):
    run, _ = analyse_property_and_save(db, req.property.model_dump(), req.strategy, req.options.model_dump(),
                                       providers=providers)
    return SearchResponse(run=RunOut.model_validate(run), results=[AnalysisRow.model_validate(a) for a in _results(db, run.id)])


@router.get("/runs", response_model=list[RunOut])
def list_runs(limit: int = Query(20, le=200), db: Session = Depends(get_db)):
    return db.scalars(select(m.SearchRun).order_by(desc(m.SearchRun.started_at)).limit(limit)).all()


@router.get("/runs/{run_id}", response_model=SearchResponse)
def get_run(run_id: str, db: Session = Depends(get_db)):
    run = db.get(m.SearchRun, run_id)
    if not run:
        raise NotFoundError("Run not found")
    return SearchResponse(run=RunOut.model_validate(run), results=[AnalysisRow.model_validate(a) for a in _results(db, run_id)])


@router.get("/runs/{run_id}/export.csv", response_class=Response, summary="CSV export of a run's ranked results")
def export_run(run_id: str, db: Session = Depends(get_db)):
    if not db.get(m.SearchRun, run_id):
        raise NotFoundError("Run not found")
    rows = [{**a.summary, "rank": a.rank} for a in _results(db, run_id)]
    return Response(csv_export(rows), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="run-{run_id}.csv"'})


# ---------------------------------------------------------------- saved searches
@router.post("/saved-searches", response_model=SavedSearchOut, status_code=status.HTTP_201_CREATED)
def create_saved_search(body: SavedSearchIn, db: Session = Depends(get_db)):
    row = m.SavedSearch(name=body.name, criteria=body.criteria.model_dump(mode="json"),
                        options=body.options.model_dump(mode="json"), interval_minutes=body.interval_minutes,
                        alert_min_score=body.alert_min_score, alert_min_price_drop_pct=body.alert_min_price_drop_pct,
                        active=body.active)
    db.add(row)
    db.commit()
    return row


@router.get("/saved-searches", response_model=list[SavedSearchOut])
def list_saved_searches(db: Session = Depends(get_db)):
    return db.scalars(select(m.SavedSearch).order_by(m.SavedSearch.created_at)).all()


def _saved(db: Session, sid: str) -> m.SavedSearch:
    row = db.get(m.SavedSearch, sid)
    if not row:
        raise NotFoundError("Saved search not found")
    return row


@router.get("/saved-searches/{sid}", response_model=SavedSearchOut)
def get_saved_search(sid: str, db: Session = Depends(get_db)):
    return _saved(db, sid)


@router.patch("/saved-searches/{sid}", response_model=SavedSearchOut)
def update_saved_search(sid: str, body: SavedSearchPatch, db: Session = Depends(get_db)):
    row = _saved(db, sid)
    data = body.model_dump(exclude_unset=True, mode="json")
    for k, v in data.items():
        setattr(row, k, v)
    db.commit()
    return row


@router.delete("/saved-searches/{sid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_saved_search(sid: str, db: Session = Depends(get_db)):
    db.delete(_saved(db, sid))
    db.commit()


@router.post("/saved-searches/{sid}/run", summary="Run a saved search now (sync) or enqueue it (background=true)")
def run_saved_search(sid: str, background: bool = False, db: Session = Depends(get_db),
                     providers: ProviderSet = Depends(get_providers)):
    row = _saved(db, sid)
    if background:
        from app.tasks.scans import run_saved_search_task

        task = run_saved_search_task.delay(sid)
        return Response(status_code=202, content=f'{{"task_id": "{task.id}"}}', media_type="application/json")
    run, _ = run_and_save(db, SearchCriteria.model_validate(row.criteria), row.options, saved=row, providers=providers)
    return SearchResponse(run=RunOut.model_validate(run), results=[AnalysisRow.model_validate(a) for a in _results(db, run.id)])


@router.get("/saved-searches/{sid}/runs", response_model=list[RunOut])
def saved_search_runs(sid: str, db: Session = Depends(get_db)):
    _saved(db, sid)
    return db.scalars(select(m.SearchRun).where(m.SearchRun.saved_search_id == sid)
                      .order_by(desc(m.SearchRun.started_at))).all()
