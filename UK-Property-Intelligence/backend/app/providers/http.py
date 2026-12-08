"""Polite HTTP client for public data APIs: rate limiting, retries, timeouts, audit logging."""

from __future__ import annotations

import threading
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.config import get_settings
from app.core.errors import ProviderError
from app.core.logging import get_logger

log = get_logger(__name__)

_RETRY_STATUSES = {429, 500, 502, 503, 504}


class _HostRateLimiter:
    """Minimum interval between requests to the same host (process-local)."""

    def __init__(self, per_second: float) -> None:
        self.min_interval = 1.0 / per_second if per_second > 0 else 0.0
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, host: str) -> None:
        if not self.min_interval:
            return
        with self._lock:
            now = time.monotonic()
            next_ok = self._last.get(host, 0.0) + self.min_interval
            delay = max(0.0, next_ok - now)
            self._last[host] = now + delay
        if delay:
            time.sleep(delay)


class PoliteClient:
    def __init__(
        self,
        provider_key: str,
        *,
        auth: httpx.Auth | tuple[str, str] | None = None,
        headers: dict[str, str] | None = None,
        max_retries: int = 3,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        s = get_settings()
        self.provider_key = provider_key
        self.max_retries = max_retries
        self.limiter = _HostRateLimiter(s.http_max_requests_per_second)
        self.client = httpx.Client(
            timeout=s.http_timeout_seconds,
            headers={"User-Agent": s.http_user_agent, **(headers or {})},
            auth=auth,
            transport=transport,
            follow_redirects=True,
        )

    def get_json(self, url: str, params: dict[str, Any] | None = None, **kw: Any) -> Any:
        return self.request("GET", url, params=params, **kw).json()

    def request(self, method: str, url: str, **kw: Any) -> httpx.Response:
        host = urlparse(url).netloc
        attempt = 0
        while True:
            self.limiter.wait(host)
            started = time.monotonic()
            try:
                resp = self.client.request(method, url, **kw)
            except httpx.HTTPError as exc:
                if attempt >= self.max_retries:
                    log.error("provider_http_error", provider=self.provider_key, url=url, error=str(exc))
                    raise ProviderError(f"{self.provider_key}: request failed", detail={"url": url}) from exc
                attempt += 1
                time.sleep(min(2**attempt * 0.5, 8))
                continue
            elapsed_ms = int((time.monotonic() - started) * 1000)
            log.info("provider_call", provider=self.provider_key, url=url, status=resp.status_code, ms=elapsed_ms)
            if resp.status_code in _RETRY_STATUSES and attempt < self.max_retries:
                attempt += 1
                retry_after = resp.headers.get("Retry-After")
                delay = float(retry_after) if retry_after and retry_after.isdigit() else min(2**attempt, 30)
                time.sleep(delay)
                continue
            if resp.status_code >= 400:
                raise ProviderError(
                    f"{self.provider_key}: HTTP {resp.status_code}",
                    detail={"url": url, "status": resp.status_code},
                )
            return resp
