"""In-app YouTube login: loopback redirect to the engine, PKCE, read and write scopes kept separate
(BLUEPRINT section 19.1). The client JSON comes from the keychain; the refresh token goes back there.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
from dataclasses import dataclass, field

from google_auth_oauthlib.flow import Flow

from analyst import accounts, secrets, settings
from analyst.collectors import youtube

log = logging.getLogger(__name__)

# Google may list the granted scopes differently from the request; that is not an error here.
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")

PENDING_SECONDS = 10 * 60
CALLBACK_PATH = "/oauth/google/callback"


class LoginError(RuntimeError):
    """A message that can be shown to Rama as is."""


@dataclass
class _Pending:
    flow: Flow
    write: bool
    created: float = field(default_factory=time.monotonic)


_pending: dict[str, _Pending] = {}
_lock = threading.Lock()


def client_config() -> dict:
    raw = secrets.get_secret("google_oauth_client")
    if not raw:
        raise LoginError("Upload the Google OAuth client JSON first (Settings > YouTube).")
    youtube.client_ids(raw)  # raises on a wrong file
    return json.loads(raw)


def redirect_uri(port: int) -> str:
    return f"http://127.0.0.1:{port}{CALLBACK_PATH}"


def start(port: int, write: bool) -> str:
    """Create the Google consent URL. write=True also asks to change titles, descriptions, and tags."""
    scopes = youtube.SCOPES + ([youtube.WRITE_SCOPE] if write else [])
    flow = Flow.from_client_config(client_config(), scopes=scopes, redirect_uri=redirect_uri(port),
                                   autogenerate_code_verifier=True)
    url, state = flow.authorization_url(access_type="offline", prompt="consent")
    with _lock:
        _purge()
        _pending[state] = _Pending(flow, write)
    return url


def _purge() -> None:
    now = time.monotonic()
    for state in [s for s, p in _pending.items() if now - p.created > PENDING_SECONDS]:
        del _pending[state]


def _granted(creds) -> set[str]:
    scopes = getattr(creds, "granted_scopes", None) or creds.scopes or []
    return set(scopes.split() if isinstance(scopes, str) else scopes)


def finish(conn: sqlite3.Connection, state: str, code: str | None, error: str | None = None) -> str:
    """Handle Google's redirect. Returns the channel name; raises LoginError with a readable message."""
    with _lock:
        _purge()
        pending = _pending.pop(state, None)
    if pending is None:
        raise LoginError("This login link has expired or was already used. Start again from Settings.")
    if error or not code:
        raise LoginError(f"Google login was not completed ({error or 'no code'}).")
    try:
        pending.flow.fetch_token(code=code)
    except Exception as e:  # noqa: BLE001 - shown to Rama, never with token values
        log.warning("Google token exchange failed: %s", type(e).__name__)
        raise LoginError(f"Google did not accept the login ({type(e).__name__}). Try again.") from None
    creds = pending.flow.credentials
    if not creds.refresh_token:
        raise LoginError("Google did not return a refresh token. Remove the app's access in your "
                         "Google account (Security > Third-party access), then connect again.")
    secrets.set_secret("youtube_refresh_token", creds.refresh_token)
    can_write = youtube.WRITE_SCOPE in _granted(creds)
    channel_id, title = youtube.channel_identity(creds)
    accounts.connected_ok(conn, "youtube", account_id=channel_id, display_name=title, can_write=int(can_write))
    log.info("YouTube connected (%s access).", "read and write" if can_write else "read-only")
    try:
        job_ids = youtube.ensure_reporting_jobs(creds)
        settings.set(conn, "youtube.reporting_jobs", job_ids)
    except Exception as e:  # noqa: BLE001 - reach reports are optional (used in M8)
        log.warning("Could not create the YouTube Reporting API job: %s", youtube.describe_error(e))
    return title
