"""Scheduled property scans.

``scan_due_saved_searches`` runs every 5 minutes (Celery beat) and enqueues each active saved
search whose ``interval_minutes`` has elapsed since ``last_run_at``. Each run re-analyses the
search, records price history, and creates price-reduction / opportunity alerts.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.logging import get_logger
from app.db import models as m
from app.db.session import get_sessionmaker
from app.domain.models import SearchCriteria
from app.services.search import run_and_save
from app.tasks.celery_app import celery_app

log = get_logger(__name__)


def due_saved_searches(db, now: datetime | None = None) -> list[m.SavedSearch]:
    now = now or datetime.now(UTC)
    rows = db.scalars(select(m.SavedSearch).where(m.SavedSearch.active.is_(True),
                                                  m.SavedSearch.interval_minutes.is_not(None))).all()
    due = []
    for r in rows:
        last = r.last_run_at
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=UTC)
        if last is None or now - last >= timedelta(minutes=r.interval_minutes):
            due.append(r)
    return due


def run_saved_search(saved_search_id: str) -> str | None:
    with get_sessionmaker()() as db:
        row = db.get(m.SavedSearch, saved_search_id)
        if row is None or not row.active:
            return None
        try:
            run, _ = run_and_save(db, SearchCriteria.model_validate(row.criteria), row.options, saved=row)
            return run.id
        except Exception as exc:
            db.rollback()
            db.add(m.SearchRun(saved_search_id=row.id, criteria=row.criteria, status="failed", error=str(exc),
                               finished_at=datetime.now(UTC)))
            row.last_run_at = datetime.now(UTC)  # avoid hot-looping on a persistent failure
            db.commit()
            log.exception("saved_search_failed", saved_search_id=saved_search_id)
            raise


@celery_app.task(name="app.tasks.scans.run_saved_search", bind=True, max_retries=2, default_retry_delay=120)
def run_saved_search_task(self, saved_search_id: str) -> str | None:
    try:
        return run_saved_search(saved_search_id)
    except Exception as exc:  # retry transient provider failures
        raise self.retry(exc=exc) from exc


@celery_app.task(name="app.tasks.scans.scan_due_saved_searches")
def scan_due_saved_searches() -> int:
    with get_sessionmaker()() as db:
        due = due_saved_searches(db)
        for r in due:
            run_saved_search_task.delay(r.id)
    log.info("scheduled_scans_enqueued", count=len(due))
    return len(due)
