"""In-app TikTok login (Login Kit for Desktop, BLUEPRINT section 19.4): loopback redirect and PKCE.

TikTok's desktop flow wants the code challenge as the HEX SHA-256 of the verifier (not base64url),
with code_challenge_method=S256, as the Login Kit for Desktop docs show."""

from __future__ import annotations

import datetime as dt
import hashlib
import secrets as pysecrets
import sqlite3
import string
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode

import httpx

from analyst import accounts
from analyst.collectors import tiktok

AUTHORIZE_URL = "https://www.tiktok.com/v2/auth/authorize/"
CALLBACK_PATH = "/oauth/tiktok/callback"
SCOPES = "user.info.basic,user.info.stats,video.list"
PENDING_SECONDS = 10 * 60
VERIFIER_CHARS = string.ascii_letters + string.digits + "-._~"


class LoginError(RuntimeError):
    """A message that can be shown to Rama as is."""


@dataclass
class _Pending:
    verifier: str
    redirect_uri: str
    created: float = field(default_factory=time.monotonic)


_pending: dict[str, _Pending] = {}
_lock = threading.Lock()


def redirect_uri(port: int) -> str:
    return f"http://127.0.0.1:{port}{CALLBACK_PATH}"


def code_challenge(verifier: str) -> str:
    return hashlib.sha256(verifier.encode()).hexdigest()


def start(conn: sqlite3.Connection, port: int) -> str:
    try:
        key, _ = tiktok.client_credentials(conn)
    except ValueError as e:
        raise LoginError(str(e)) from None
    verifier = "".join(pysecrets.choice(VERIFIER_CHARS) for _ in range(64))
    state = pysecrets.token_urlsafe(24)
    uri = redirect_uri(port)
    with _lock:
        now = time.monotonic()
        for s in [s for s, p in _pending.items() if now - p.created > PENDING_SECONDS]:
            del _pending[s]
        _pending[state] = _Pending(verifier, uri)
    query = {"client_key": key, "scope": SCOPES, "response_type": "code", "redirect_uri": uri, "state": state,
             "code_challenge": code_challenge(verifier), "code_challenge_method": "S256"}
    return f"{AUTHORIZE_URL}?{urlencode(query)}"


def finish(conn: sqlite3.Connection, state: str, code: str | None, error: str | None = None,
           transport: httpx.BaseTransport | None = None, now: dt.datetime | None = None) -> str:
    """Handle TikTok's redirect. Returns the account name; raises LoginError with a readable message."""
    with _lock:
        pending = _pending.pop(state, None)
    if pending is None or time.monotonic() - pending.created > PENDING_SECONDS:
        raise LoginError("This sign-in link has expired. Press Connect TikTok again.")
    if error or not code:
        raise LoginError(f"TikTok did not grant access ({error or 'no code'}).")
    key, secret = tiktok.client_credentials(conn)
    now = now or dt.datetime.now(dt.UTC)
    try:
        body = tiktok.Client(tiktok.API, transport).request("POST", tiktok.TOKEN_URL, data={
            "client_key": key, "client_secret": secret, "code": code, "grant_type": "authorization_code",
            "redirect_uri": pending.redirect_uri, "code_verifier": pending.verifier})
    except (tiktok.AuthError, tiktok.APIError) as e:
        raise LoginError(f"TikTok sign-in failed: {e}") from None
    tiktok.save_tokens(conn, body, now)
    name = tiktok.TikTokCollector(transport).test_connection()
    accounts.connected_ok(conn, "tiktok", account_id=body.get("open_id"), display_name=name)
    return name
