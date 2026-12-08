"""Celery application: background analysis and scheduled saved-search scans."""

from __future__ import annotations

from celery import Celery

from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()
configure_logging(settings.log_level, settings.log_json)

celery_app = Celery("ukpi", broker=settings.redis_url, backend=settings.redis_url, include=["app.tasks.scans"])
celery_app.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=60 * 30,
    timezone="Europe/London",
    beat_schedule={
        "scan-due-saved-searches": {"task": "app.tasks.scans.scan_due_saved_searches", "schedule": 300.0},
    },
)
