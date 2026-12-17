"""Local access control (BLUEPRINT section 15).

- The Host header must be 127.0.0.1:<port> or localhost:<port> (blocks DNS rebinding).
- Requests other than GET/HEAD/OPTIONS must carry a matching Origin header (blocks CSRF).
- /api needs the session cookie, which only /auth/launch hands out, in exchange for the launch
  token the shell passes in ANALYST_LAUNCH_TOKEN.
- Dev mode (ANALYST_DEV=1) skips the cookie and accepts any loopback port, for the Vite dev server.
  It still only accepts loopback hosts.
"""

from __future__ import annotations

import hmac
import logging
import os
from dataclasses import dataclass, field
from secrets import token_hex
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer

from analyst import secrets

log = logging.getLogger(__name__)

COOKIE = "analyst_session"
SESSION_DAYS = 30
LOOPBACK = ("127.0.0.1", "localhost")
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def dev_mode() -> bool:
    return os.environ.get("ANALYST_DEV") == "1"


def cookie_key() -> str:
    """Signing key for the session cookie, kept in the keychain and created on first use."""
    key = secrets.get_secret("cookie_secret")
    if key:
        return key
    key = token_hex(32)
    try:
        secrets.set_secret("cookie_secret", key)
    except secrets.SecretsError:
        log.warning("cookie_secret could not be saved; sessions end when the engine stops.")
    return key


@dataclass
class Guard:
    port: int | None
    launch_token: str | None
    dev: bool = False
    key: str = field(default_factory=cookie_key, repr=False)

    def __post_init__(self) -> None:
        self.signer = URLSafeTimedSerializer(self.key, salt="analyst-session")

    # ---- Host and Origin -------------------------------------------------
    def host_ok(self, host: str) -> bool:
        name, _, port = host.rpartition(":")
        if name not in LOOPBACK or not port.isdigit():
            return False
        return self.dev or (self.port is not None and int(port) == self.port)

    def origin_ok(self, origin: str | None) -> bool:
        if not origin:
            return False
        parts = urlsplit(origin)
        return parts.scheme == "http" and not parts.path and self.host_ok(parts.netloc)

    # ---- session cookie --------------------------------------------------
    def launch_ok(self, token: str) -> bool:
        if not self.launch_token or not token:
            return False
        return hmac.compare_digest(token.encode(), self.launch_token.encode())

    def new_session(self) -> str:
        return self.signer.dumps("rama")

    def session_ok(self, value: str | None) -> bool:
        try:
            self.signer.loads(value or "", max_age=SESSION_DAYS * 86400)
            return True
        except BadSignature:
            return False


async def guard_middleware(request: Request, call_next):
    guard: Guard = request.app.state.guard
    if not guard.host_ok(request.headers.get("host", "")):
        return JSONResponse({"detail": "Forbidden host."}, status_code=403)
    if request.method not in SAFE_METHODS and not guard.origin_ok(request.headers.get("origin")):
        return JSONResponse({"detail": "Forbidden origin."}, status_code=403)
    return await call_next(request)


def require_session(request: Request) -> None:
    guard: Guard = request.app.state.guard
    if guard.dev:
        return
    if not guard.session_ok(request.cookies.get(COOKIE)):
        raise HTTPException(401, "Not signed in. Open Social Analyst from its window or tray icon.")


router = APIRouter()


@router.get("/auth/launch", include_in_schema=False)
def launch(request: Request, token: str = ""):
    guard: Guard = request.app.state.guard
    if not guard.launch_ok(token):
        return PlainTextResponse("This launch link is not valid. Open Social Analyst from its window or tray icon.",
                                 status_code=403)
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(COOKIE, guard.new_session(), max_age=SESSION_DAYS * 86400, path="/",
                        httponly=True, samesite="strict", secure=False)  # plain http on 127.0.0.1
    return response
