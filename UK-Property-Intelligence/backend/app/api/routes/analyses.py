from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agents.reporting import markdown_report
from app.api.deps import get_db
from app.api.schemas import AlertOut, AnalysisRow
from app.core.errors import NotFoundError
from app.db import models as m

router = APIRouter(tags=["analyses"])

SORTS = {
    "score": m.Analysis.investment_score,
    "confidence": m.Analysis.confidence_score,
    "discount": m.Analysis.discount_pct,
    "yield": m.Analysis.gross_yield_pct,
    "cash_flow": m.Analysis.monthly_cash_flow,
    "price": m.Analysis.asking_price,
}


@router.get("/analyses", response_model=list[AnalysisRow], summary="Ranked dashboard rows")
def list_analyses(
    run_id: str | None = None,
    strategy: str | None = None,
    min_score: float | None = None,
    min_confidence: float | None = None,
    sort: Literal["score", "confidence", "discount", "yield", "cash_flow", "price"] = "score",
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db),
):
    if run_id is None:
        run_id = db.scalar(select(m.SearchRun.id).where(m.SearchRun.status == "completed")
                           .order_by(desc(m.SearchRun.started_at)).limit(1))
        if run_id is None:
            return []
    q = select(m.Analysis).where(m.Analysis.run_id == run_id)
    if strategy:
        q = q.where(m.Analysis.strategy == strategy)
    if min_score is not None:
        q = q.where(m.Analysis.investment_score >= min_score)
    if min_confidence is not None:
        q = q.where(m.Analysis.confidence_score >= min_confidence)
    col = SORTS[sort]
    q = q.order_by(col.desc().nulls_last() if sort != "price" else col.asc()).limit(limit)
    return db.scalars(q).all()


def _analysis(db: Session, aid: str) -> m.Analysis:
    row = db.get(m.Analysis, aid)
    if not row:
        raise NotFoundError("Analysis not found")
    return row


@router.get("/analyses/{aid}", summary="Full property investment report (JSON)")
def get_analysis(aid: str, db: Session = Depends(get_db)):
    a = _analysis(db, aid)
    return {"id": a.id, "run_id": a.run_id, "property_id": a.property_id, "listing_id": a.listing_id,
            "rank": a.rank, "created_at": a.created_at, "report": a.report}


@router.get("/analyses/{aid}/report.md", response_class=Response, summary="Property report (Markdown)")
def get_analysis_markdown(aid: str, db: Session = Depends(get_db)):
    return Response(markdown_report(_analysis(db, aid).report), media_type="text/markdown")


@router.get("/properties/{pid}/history", summary="Price and score history for a property")
def property_history(pid: str, db: Session = Depends(get_db)):
    prop = db.get(m.Property, pid)
    if not prop:
        raise NotFoundError("Property not found")
    listings = db.scalars(select(m.Listing).where(m.Listing.property_id == pid)).all()
    analyses = db.scalars(select(m.Analysis).where(m.Analysis.property_id == pid).order_by(m.Analysis.created_at)).all()
    points = db.scalars(select(m.DataPointRecord).where(m.DataPointRecord.property_id == pid)
                        .order_by(m.DataPointRecord.retrieved_at)).all()
    return {
        "property": {"id": prop.id, "address": prop.address, "postcode": prop.postcode, "nation": prop.nation,
                     "is_synthetic": prop.is_synthetic},
        "listings": [{"id": lst.id, "provider": lst.provider, "provider_listing_id": lst.provider_listing_id,
                      "status": lst.status, "first_seen_at": lst.first_seen_at, "last_seen_at": lst.last_seen_at,
                      "prices": [{"price": p.price, "observed_at": p.observed_at, "source": p.source}
                                 for p in lst.prices]} for lst in listings],
        "analyses": [{"id": a.id, "created_at": a.created_at, "strategy": a.strategy, "score": a.investment_score,
                      "confidence": a.confidence_score, "asking_price": a.asking_price, "fair_value": a.fair_value,
                      "discount_pct": a.discount_pct} for a in analyses],
        "data_points": [{"field": p.field, "value": p.value_num if p.value_num is not None else p.value_text,
                         "status": p.status, "source": p.source, "retrieved_at": p.retrieved_at,
                         "confidence": p.confidence, "note": p.note} for p in points],
    }


@router.get("/alerts", response_model=list[AlertOut], tags=["alerts"])
def list_alerts(unread_only: bool = False, saved_search_id: str | None = None, limit: int = Query(100, le=1000),
                db: Session = Depends(get_db)):
    q = select(m.Alert).order_by(desc(m.Alert.created_at)).limit(limit)
    if unread_only:
        q = q.where(m.Alert.read_at.is_(None))
    if saved_search_id:
        q = q.where(m.Alert.saved_search_id == saved_search_id)
    return db.scalars(q).all()


@router.post("/alerts/{alert_id}/read", response_model=AlertOut, tags=["alerts"])
def mark_alert_read(alert_id: str, db: Session = Depends(get_db)):
    a = db.get(m.Alert, alert_id)
    if not a:
        raise NotFoundError("Alert not found")
    a.read_at = datetime.now(UTC)
    db.commit()
    return a
