"""FastAPI application entry point."""

from __future__ import annotations

import time
import uuid

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.routes import analyses, searches, tools
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger

settings = get_settings()
configure_logging(settings.log_level, settings.log_json)
log = get_logger("app")

app = FastAPI(
    title="UK Property Intelligence API",
    version="0.1.0",
    description=(
        "Discover, analyse and rank UK residential property investment opportunities. "
        "Every important value carries its source, retrieval time, status and confidence. "
        "Not financial, legal or tax advice."
    ),
)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])
register_exception_handlers(app)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    structlog.contextvars.bind_contextvars(request_id=rid)
    start = time.monotonic()
    try:
        response = await call_next(request)
    finally:
        structlog.contextvars.clear_contextvars()
    response.headers["X-Request-ID"] = rid
    log.info("request", method=request.method, path=request.url.path, status=response.status_code,
             ms=int((time.monotonic() - start) * 1000), request_id=rid)
    return response


@app.get("/health", tags=["ops"])
def health():
    return {"status": "ok"}


@app.get("/ready", tags=["ops"])
def ready():
    from app.db.session import get_engine

    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ready"}


for r in (searches.router, analyses.router, tools.router):
    app.include_router(r, prefix="/api/v1")
