"""Google sign-in for cloud history (BLUEPRINT section 24.3): loopback redirect, PKCE S256, and only
the drive.appdata scope.

The OAuth client is Rama's "Desktop app" client in the cloud history project. It is put in at build
time (packaging/build_sidecar.py writes analyst/cloud_client.json, which is git-ignored) or read from
ANALYST_CLOUD_CLIENT_ID / ANALYST_CLOUD_CLIENT_SECRET / ANALYST_CLOUD_WEB_URL when running from source.
Desktop clients are public clients, so the client secret is not confidential; PKCE protects the code.

The refresh token lives in the keychain (secrets.py); access tokens only in memory.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import secrets as pysecrets
import sqlite3
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlencode

import httpx

from analyst import secrets, settings

log = logging.getLogger(__name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SCOPE = "https://www.googleapis.com/auth/drive.appdata"
CALLBACK_PATH = "/oauth/google-cloud/callback"
SECRET = "google_cloud_refresh_token"
PENDING_SECONDS = 10 * 60
TIMEOUT = 30.0
# Written by packaging/build_sidecar.py: analyst/cloud_client.json in the repo (git-ignored), and the
# bundle's root folder in the PyInstaller sidecar (like web_dist in paths.static_dir).
_BUNDLE = getattr(sys, "_MEIPASS", None)
CLIENT_FILE = (Path(_BUNDLE) if _BUNDLE else Path(__file__).resolve().parent.parent) / "cloud_client.json"


class LoginError(RuntimeError):
    """A message that can be shown to Rama as is."""


class NeedsLogin(RuntimeError):
    """The refresh token is missing, expired, or revoked: sign in again."""


@dataclass(frozen=True)
class Client:
    client_id: str
    client_secret: str | None = None
    web_url: str | None = None


@dataclass
class _Pending:
    verifier: str
    redirect_uri: str
    created: float = field(default_factory=time.monotonic)


_pending: dict[str, _Pending] = {}
_lock = threading.Lock()
_access: tuple[str, float] | None = None  # (access token, monotonic expiry); never written anywhere


def client() -> Client | None:
    """The cloud history OAuth client, or None when this build has none (the feature is then off)."""
    cid = os.environ.get("ANALYST_CLOUD_CLIENT_ID", "").strip()
    if cid:
        return Client(cid, os.environ.get("ANALYST_CLOUD_CLIENT_SECRET", "").strip() or None,
                      os.environ.get("ANALYST_CLOUD_WEB_URL", "").strip() or None)
    try:
        data = json.loads(CLIENT_FILE.read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        log.warning("cloud_client.json is unreadable; cloud history is off in this build.")
        return None
    if not isinstance(data, dict) or not isinstance(data.get("client_id"), str) or not data["client_id"]:
        return None
    return Client(data["client_id"], data.get("client_secret") or None, data.get("web_url") or None)


def require_client() -> Client:
    c = client()
    if c is None:
        raise LoginError("Cloud history is not available in this build of Social Analyst.")
    return c


def redirect_uri(port: int) -> str:
    return f"http://127.0.0.1:{port}{CALLBACK_PATH}"


def code_challenge(verifier: str) -> str:
    """PKCE S256: base64url of the SHA-256 of the verifier, without padding (RFC 7636)."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def start(port: int) -> str:
    """Create the Google consent URL. The caller has already recorded the user's consent (24.2)."""
    c = require_client()
    verifier = pysecrets.token_urlsafe(64)  # 86 characters from the allowed set
    state = pysecrets.token_urlsafe(24)
    uri = redirect_uri(port)
    with _lock:
        now = time.monotonic()
        for s in [s for s, p in _pending.items() if now - p.created > PENDING_SECONDS]:
            del _pending[s]
        _pending[state] = _Pending(verifier, uri)
    query = {"client_id": c.client_id, "redirect_uri": uri, "response_type": "code", "scope": SCOPE,
             "state": state, "code_challenge": code_challenge(verifier), "code_challenge_method": "S256",
             "access_type": "offline", "prompt": "consent"}
    return f"{AUTH_URL}?{urlencode(query)}"


def _token_request(data: dict, transport: httpx.BaseTransport | None) -> dict:
    c = require_client()
    data = {**data, "client_id": c.client_id}
    if c.client_secret:
        data["client_secret"] = c.client_secret
    with httpx.Client(transport=transport, timeout=TIMEOUT) as http:
        res = http.post(TOKEN_URL, data=data)
    try:
        body = res.json()
    except ValueError:
        body = {}
    if res.status_code >= 400 or "access_token" not in body:
        error = body.get("error", f"HTTP {res.status_code}") if isinstance(body, dict) else f"HTTP {res.status_code}"
        if error in ("invalid_grant", "unauthorized_client"):
            raise NeedsLogin(f"Google sign-in for cloud history expired ({error}). Sign in again.")
        raise LoginError(f"Google did not accept the sign-in ({error}).")
    return body


def _remember(body: dict) -> str:
    global _access
    token = body["access_token"]
    _access = (token, time.monotonic() + int(body.get("expires_in", 3600)))
    return token


def finish(state: str, code: str | None, error: str | None = None,
           transport: httpx.BaseTransport | None = None) -> str:
    """Handle Google's redirect: keep the refresh token, return a fresh access token."""
    with _lock:
        pending = _pending.pop(state, None)
    if pending is None or time.monotonic() - pending.created > PENDING_SECONDS:
        raise LoginError("This sign-in link has expired or was already used. Start again from Settings.")
    if error or not code:
        raise LoginError(f"Google sign-in was not completed ({error or 'no code'}).")
    try:
        body = _token_request({"code": code, "grant_type": "authorization_code",
                               "redirect_uri": pending.redirect_uri, "code_verifier": pending.verifier},
                              transport)
    except NeedsLogin as e:
        raise LoginError(str(e)) from None
    except httpx.HTTPError as e:
        raise LoginError(f"Could not reach Google ({type(e).__name__}). Try again.") from None
    if SCOPE not in str(body.get("scope", "")).split():
        raise LoginError("Google did not give access to the hidden app folder. Sign in again and tick "
                         "the box for Social Analyst's own data in Google Drive.")
    if not body.get("refresh_token"):
        raise LoginError("Google did not return a refresh token. Sign in again.")
    secrets.set_secret(SECRET, body["refresh_token"])
    return _remember(body)


def signed_in() -> bool:
    return bool(secrets.get_secret(SECRET))


def access_token(transport: httpx.BaseTransport | None = None) -> str:
    """A valid access token, refreshed when it has less than a minute left."""
    if _access and _access[1] - time.monotonic() > 60:
        return _access[0]
    refresh = secrets.get_secret(SECRET)
    if not refresh:
        raise NeedsLogin("Not signed in to Google for cloud history.")
    return _remember(_token_request({"refresh_token": refresh, "grant_type": "refresh_token"}, transport))


def forget_access_token() -> None:
    global _access
    _access = None


def sign_out(conn: sqlite3.Connection, transport: httpx.BaseTransport | None = None, revoke: bool = True) -> None:
    """Revoke the grant (Google revokes it for the whole project, so the web page and other computers
    sign out too), delete the refresh token, and turn cloud history off. A failed revoke is logged, not
    raised. An away computer passes revoke=False so the home keeps working (BLUEPRINT 25.2)."""
    refresh = secrets.get_secret(SECRET)
    if refresh and not revoke:
        secrets.delete_secret(SECRET)
    elif refresh:
        try:
            with httpx.Client(transport=transport, timeout=TIMEOUT) as http:
                res = http.post(REVOKE_URL, data={"token": refresh})
            if res.status_code >= 400:
                log.warning("Google revoke answered HTTP %s; the token is deleted here anyway.", res.status_code)
        except httpx.HTTPError as e:
            log.warning("Google revoke failed (%s); the token is deleted here anyway.", type(e).__name__)
        secrets.delete_secret(SECRET)
    forget_access_token()
    settings.set(conn, "cloud.enabled", False)
