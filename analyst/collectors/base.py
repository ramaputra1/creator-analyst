"""Shared parts of every collector (BLUEPRINT section 6.1): result type, HTTP with retries,
and Meta metric probing."""

from __future__ import annotations

import datetime as dt
import logging
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from analyst import settings

log = logging.getLogger(__name__)

TIMEOUT = 30
RETRIES = 3
SLEEP = time.sleep  # tests replace this so retries do not wait


@dataclass
class CollectResult:
    platform: str
    posts: int = 0
    snapshots: int = 0
    notes: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        text = f"{self.posts} posts, {self.snapshots} snapshots"
        return text + (f" ({'; '.join(self.notes)})" if self.notes else "")


class Collector(Protocol):
    platform: str

    def is_configured(self) -> bool: ...
    def test_connection(self) -> str: ...  # account name; raises on failure
    def collect(self, conn: sqlite3.Connection, today: dt.date) -> CollectResult: ...


class AuthError(RuntimeError):
    """The platform rejected the token: Rama must connect again (accounts.status = needs_login)."""


class APIError(RuntimeError):
    def __init__(self, message: str, status: int = 0, code: object = None, body: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.body = status, code, body or {}


class HTTP:
    """JSON over HTTPS with a 30-second timeout and 3 retries with backoff for 429 and 5xx."""

    def __init__(self, base: str, transport: httpx.BaseTransport | None = None, headers: dict | None = None):
        self.base = base.rstrip("/")
        self._transport, self._headers = transport, headers or {}
        self._client: httpx.Client | None = None

    @property
    def client(self) -> httpx.Client:
        # Made on first use: building a collector (to ask is_configured) must never fail, so that one
        # platform's network or TLS problem is caught and recorded inside its own collect().
        if self._client is None:
            self._client = httpx.Client(timeout=TIMEOUT, transport=self._transport, headers=self._headers)
        return self._client

    def request(self, method: str, path: str, **kwargs) -> dict:
        url = path if path.startswith("https://") else f"{self.base}/{path.lstrip('/')}"
        for attempt in range(RETRIES + 1):
            try:
                r = self.client.request(method, url, **kwargs)
            except httpx.TransportError as e:
                if attempt == RETRIES:
                    raise APIError(f"Network error: {e.__class__.__name__}") from None
                SLEEP(2 ** attempt)
                continue
            if (r.status_code == 429 or r.status_code >= 500) and attempt < RETRIES:
                SLEEP(2 ** attempt)
                continue
            try:
                body = r.json()
            except ValueError:
                body = {}
            if r.is_error or (isinstance(body, dict) and body.get("error") and not _ok_error(body["error"])):
                raise self.error(r.status_code, body if isinstance(body, dict) else {})
            return body if isinstance(body, dict) else {"data": body}
        raise AssertionError("unreachable")

    def get(self, path: str, **params) -> dict:
        return self.request("GET", path, params=params)

    def error(self, status: int, body: dict) -> Exception:
        """Platform modules override this to recognize auth errors."""
        return APIError(f"HTTP {status}: {str(body)[:300]}", status, None, body)


def _ok_error(err) -> bool:
    # TikTok always sends "error": {"code": "ok"} on success.
    return isinstance(err, dict) and err.get("code") == "ok"


# ---- Meta metric probing ----------------------------------------------------
def known_metrics(conn: sqlite3.Connection, kind: str) -> list[str] | None:
    """The metrics that worked last time for this kind (e.g. "ig_reel"), from settings."""
    return (settings.get(conn, "cache.meta_metrics") or {}).get(kind)


def remember_metrics(conn: sqlite3.Connection, kind: str, metrics: list[str]) -> None:
    cache = dict(settings.get(conn, "cache.meta_metrics") or {})
    if cache.get(kind) != metrics:
        cache[kind] = metrics
        settings.set(conn, "cache.meta_metrics", cache)


def probe(conn: sqlite3.Connection, kind: str, candidates: list[str], fetch, unsupported, notes: list[str]) -> dict:
    """Call fetch(metrics) -> {metric: value}. When the API rejects the request because a metric is not
    supported (unsupported(error) is True), find the bad ones one by one, drop them, and remember the rest."""
    metrics = known_metrics(conn, kind) or candidates
    try:
        return fetch(metrics)
    except APIError as e:
        if not unsupported(e):
            raise
    working, values = [], {}
    for m in metrics:
        try:
            values |= fetch([m])
            working.append(m)
        except APIError as e:
            if not unsupported(e):
                raise
            notes.append(f"metric {m} not supported, skipped")
    remember_metrics(conn, kind, working)
    return values
