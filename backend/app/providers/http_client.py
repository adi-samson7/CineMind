"""Resilient JSON client shared by every metadata provider.

Provides database-backed caching with expiry, retries with exponential backoff,
``Retry-After`` handling, client-side rate limiting, sticky failover between
equivalent hosts, a short circuit breaker and stale-cache fallback.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import time
from collections import deque
from datetime import timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.database.base import utcnow
from app.database.session import session_scope
from app.models.infra import ApiCacheEntry
from app.providers.errors import ProviderAuthError, ProviderNotFound, ProviderUnavailable

logger = logging.getLogger(__name__)
USER_AGENT = "CineMind/1.0 (local non-commercial discovery app)"
RETRY_STATUSES = {408, 425, 429, 500, 502, 503, 504}
# Even as an outage fallback, nothing older than this is served (TMDB's limit).
MAX_CACHE_AGE = timedelta(days=180)


class RateLimiter:
    """At most ``calls`` requests per ``period`` seconds."""

    def __init__(self, calls: int, period: float):
        self.calls, self.period = calls, period
        self._sent: deque[float] = deque()
        self._lock: asyncio.Lock | None = None

    async def acquire(self) -> None:
        self._lock = self._lock or asyncio.Lock()
        async with self._lock:
            while True:
                now = time.monotonic()
                while self._sent and now - self._sent[0] >= self.period:
                    self._sent.popleft()
                if len(self._sent) < self.calls:
                    self._sent.append(now)
                    return
                await asyncio.sleep(self.period - (now - self._sent[0]) + 0.01)


class ResponseCache:
    """Cache stored in the ``api_cache`` table. Failures never break a request."""

    def get(self, key: str) -> tuple[Any, bool] | None:
        try:
            with session_scope() as db:
                row = db.get(ApiCacheEntry, key)
                if row is None or utcnow() - row.fetched_at > MAX_CACHE_AGE:
                    return None
                return json.loads(row.payload), row.expires_at > utcnow()
        except (SQLAlchemyError, ValueError) as exc:
            logger.warning("Cache read failed: %s", type(exc).__name__)
            return None

    def put(self, key: str, provider: str, url: str, data: Any, ttl: timedelta) -> None:
        try:
            with session_scope() as db:
                row = db.get(ApiCacheEntry, key) or ApiCacheEntry(cache_key=key)
                row.provider, row.url = provider, url[:1000]
                row.payload = json.dumps(data, separators=(",", ":"))
                row.fetched_at = utcnow()
                row.expires_at = utcnow() + ttl
                db.add(row)
        except SQLAlchemyError as exc:
            logger.warning("Cache write failed: %s", type(exc).__name__)


class ProviderHttpClient:
    def __init__(
        self,
        provider: str,
        base_urls: list[str],
        *,
        headers: dict[str, str] | None = None,
        secret_params: dict[str, str] | None = None,
        rate_limit: tuple[int, float] = (20, 1.0),
        transport: httpx.AsyncBaseTransport | None = None,
        cache: ResponseCache | None = None,
        max_retries: int | None = None,
        timeout: float | None = None,
        backoff_base: float = 0.35,
    ):
        settings = get_settings()
        self.provider = provider
        self.base_urls = base_urls
        self.headers = {"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})}
        # Sent with requests but never stored in cache keys, URLs or logs.
        self.secret_params = secret_params or {}
        self.limiter = RateLimiter(*rate_limit)
        self.cache = cache if cache is not None else ResponseCache()
        self.max_retries = settings.http_max_retries if max_retries is None else max_retries
        self.timeout = timeout or settings.http_timeout_seconds
        self.backoff_base = backoff_base
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._preferred_host = 0
        self._open_until = 0.0
        self.last_error: str | None = None
        self.last_success_at = None
        self.served_stale = 0

    def _http(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout, connect=min(8.0, self.timeout)),
                headers=self.headers,
                transport=self._transport,
                follow_redirects=True,
                limits=httpx.Limits(max_connections=12, max_keepalive_connections=8),
            )
        return self._client

    @staticmethod
    def cache_key(provider: str, path: str, params: dict[str, Any]) -> str:
        raw = f"{provider}|{path}|{urlencode(sorted(params.items()), doseq=True)}"
        return hashlib.sha256(raw.encode()).hexdigest()

    async def get_json(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        ttl: timedelta | None = None,
        force_refresh: bool = False,
    ) -> Any:
        params = {k: v for k, v in (params or {}).items() if v is not None}
        ttl = ttl or timedelta(hours=get_settings().cache_ttl_list_hours)
        key = self.cache_key(self.provider, path, params)
        cached = self.cache.get(key)
        if cached and cached[1] and not force_refresh:
            return cached[0]
        try:
            data = await self._fetch(path, params)
        except ProviderUnavailable:
            if cached:
                self.served_stale += 1
                logger.warning("%s unavailable; serving cached %s", self.provider, path)
                return cached[0]
            raise
        url = f"{self.base_urls[self._preferred_host]}{path}"
        if params:
            url += "?" + urlencode(sorted(params.items()), doseq=True)
        self.cache.put(key, self.provider, url, data, ttl)
        return data

    async def _fetch(self, path: str, params: dict[str, Any]) -> Any:
        if time.monotonic() < self._open_until:
            raise ProviderUnavailable(f"{self.provider} is temporarily unavailable.")
        last = "unknown error"
        hosts = len(self.base_urls)
        for attempt in range(self.max_retries + 1):
            base = self.base_urls[self._preferred_host]
            await self.limiter.acquire()
            started = time.monotonic()
            delay = min(8.0, self.backoff_base * 2**attempt) * (0.7 + random.random() * 0.6)
            try:
                response = await self._http().get(
                    f"{base}{path}", params={**params, **self.secret_params}
                )
            except httpx.TransportError as exc:
                last = type(exc).__name__
                logger.info("%s %s failed (%s), attempt %d", self.provider, path, last, attempt + 1)
                if hosts > 1:
                    self._preferred_host = (self._preferred_host + 1) % hosts
                    delay = min(delay, 0.3)
            else:
                elapsed = (time.monotonic() - started) * 1000
                logger.debug(
                    "%s GET %s -> %s (%.0f ms)",
                    self.provider, path, response.status_code, elapsed,
                )
                if response.status_code == 404:
                    raise ProviderNotFound(f"{self.provider}: resource not found ({path})")
                if response.status_code in (401, 403):
                    self.last_error = (
                        "Credentials were rejected." if response.status_code == 401
                        else "The request was refused (HTTP 403)."
                    )
                    raise ProviderAuthError(f"{self.provider}: {self.last_error}")
                if response.status_code < 400:
                    try:
                        data = response.json()
                    except ValueError:
                        last = "invalid JSON"
                    else:
                        self.last_error = None
                        self.last_success_at = utcnow()
                        return data
                else:
                    last = f"HTTP {response.status_code}"
                    if response.status_code not in RETRY_STATUSES:
                        break
                    retry_after = response.headers.get("Retry-After", "")
                    if retry_after.isdigit():
                        delay = min(20.0, float(retry_after))
            if attempt < self.max_retries:
                await asyncio.sleep(delay)
        self.last_error = last
        self._open_until = time.monotonic() + 20.0
        raise ProviderUnavailable(f"{self.provider} request failed: {last}")

    def reset_circuit(self) -> None:
        self._open_until = 0.0
