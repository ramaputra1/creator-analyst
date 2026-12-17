"""Secrets (status only) and account connections (BLUEPRINT sections 5.5 and 7)."""

from __future__ import annotations

import datetime as dt
import logging
import threading
import time
import webbrowser

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from analyst import accounts, secrets, settings, telegram_bot
from analyst.ai import registry
from analyst.api.deps import Conn, auth
from analyst.collectors import facebook, instagram, tiktok, youtube
from analyst.collectors.base import APIError, AuthError
from analyst.oauth import google
from analyst.oauth import tiktok as tiktok_login

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", dependencies=auth)

# Secrets Rama types or uploads. Tokens from a login flow are only written by that flow.
SETTABLE = ("anthropic_api_key", "openai_api_key", "gemini_api_key", "telegram_bot_token", "google_oauth_client",
            "instagram_token", "meta_app_secret", "tiktok_client_secret")
DELETABLE = (*SETTABLE, "youtube_refresh_token", "facebook_page_token", "tiktok_access_token", "tiktok_refresh_token")


def _secrets_call(fn, *args):
    try:
        return fn(*args)
    except secrets.SecretsError as e:
        raise HTTPException(503, str(e)) from None


# ---- secrets -------------------------------------------------------------
@router.get("/secrets")
def secret_status():
    status = _secrets_call(secrets.status)
    status.pop("cookie_secret", None)
    return status


class SecretValue(BaseModel):
    value: str = Field(min_length=1, max_length=4000)


@router.put("/secrets/{name}")
async def put_secret(name: str, body: SecretValue, request: Request):
    if name not in SETTABLE:
        raise HTTPException(404, "This secret cannot be set here.")
    value = body.value.strip()
    if name == "google_oauth_client":
        try:
            youtube.client_ids(value)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
    _secrets_call(secrets.set_secret, name, value)
    if name == "telegram_bot_token":
        request.app.state.bot.start()
    return {"name": name, "set": True, "hint": secrets.hint(value)}


@router.delete("/secrets/{name}")
async def delete_secret(name: str, request: Request, c: Conn):
    if name not in DELETABLE:
        raise HTTPException(404, "This secret cannot be deleted here.")
    _secrets_call(secrets.delete_secret, name)
    if name == "youtube_refresh_token":
        accounts.disconnect(c, "youtube")
    if name == "instagram_token":
        accounts.disconnect(c, "instagram")
    if name == "facebook_page_token":
        settings.set(c, "facebook.page_id", None)
        accounts.disconnect(c, "facebook")
    if name in ("tiktok_access_token", "tiktok_refresh_token"):
        for other in ("tiktok_access_token", "tiktok_refresh_token"):
            _secrets_call(secrets.delete_secret, other)
        accounts.disconnect(c, "tiktok")
    if name == "telegram_bot_token":
        request.app.state.bot.stop()
        accounts.disconnect(c, "telegram")
    return {"name": name, "set": False, "hint": None}


# ---- connections ---------------------------------------------------------
def _youtube(c) -> dict:
    row = accounts.get(c, "youtube")
    client_set = bool(secrets.get_secret("google_oauth_client"))
    if not youtube.connected() and row["status"] != "not_connected":
        row = accounts.disconnect(c, "youtube")
    return row | {"client_json_set": client_set, "reporting_jobs": len(settings.get(c, "youtube.reporting_jobs"))}


def _telegram(c, request: Request) -> dict:
    row = accounts.get(c, "telegram")
    chat_id = settings.get(c, "telegram.chat_id")
    token_set = bool(secrets.get_secret("telegram_bot_token"))
    status = "connected" if token_set and chat_id else ("needs_login" if row["status"] == "needs_login" else "not_connected")
    return row | {"status": status if token_set else "not_connected", "token_set": token_set, "paired": bool(chat_id),
                  "bot_running": request.app.state.bot.running, "pairing_active": telegram_bot.pairing_active()}


def _checked(c, platform: str, connected: bool) -> dict:
    row = accounts.get(c, platform)
    if not connected and row["status"] != "not_connected":
        row = accounts.disconnect(c, platform)
    return row


@router.get("/connections")
def connections(request: Request, c: Conn):
    out = {"youtube": _youtube(c), "telegram": _telegram(c, request)}
    out["instagram"] = _checked(c, "instagram", instagram.connected()) | {"token_set": instagram.connected()}
    out["facebook"] = _checked(c, "facebook", facebook.connected()) | {
        "app_id": settings.get(c, "facebook.app_id"), "app_secret_set": bool(secrets.get_secret("meta_app_secret")),
        "page_id": settings.get(c, "facebook.page_id")}
    out["tiktok"] = _checked(c, "tiktok", tiktok.connected()) | {
        "client_key": settings.get(c, "tiktok.client_key"),
        "client_secret_set": bool(secrets.get_secret("tiktok_client_secret"))}
    out["ai"] = {"platform": "ai", "status": "connected" if registry.available(c) else "not_connected",
                 "provider": settings.get(c, "ai.provider")}
    return out


@router.post("/connections/{platform}/test")
async def test_connection(platform: str, request: Request, c: Conn):
    if platform == "youtube":
        if not youtube.connected():
            raise HTTPException(400, "YouTube is not connected yet.")
        try:
            channel_id, title = youtube.test_connection()
        except Exception as e:  # noqa: BLE001 - shown to Rama
            accounts.failed(c, "youtube", youtube.describe_error(e), needs_login=youtube.is_auth_error(e))
            raise HTTPException(502, youtube.describe_error(e)) from None
        accounts.connected_ok(c, "youtube", account_id=channel_id, display_name=title)
        return {"ok": True, "message": f"Connected to {title}."}
    if platform == "telegram":
        if not secrets.get_secret("telegram_bot_token"):
            raise HTTPException(400, "Save the bot token first.")
        request.app.state.bot.start()
        return {"ok": True, "message": "Bot restarted. Send /help to it in Telegram."}
    collectors = {"instagram": (instagram.connected, instagram.InstagramCollector),
                  "facebook": (facebook.connected, facebook.FacebookCollector),
                  "tiktok": (tiktok.connected, tiktok.TikTokCollector)}
    if platform not in collectors:
        raise HTTPException(404, "Unknown platform.")
    is_connected, make = collectors[platform]
    if not is_connected():
        raise HTTPException(400, "Not connected yet.")
    try:
        collector = make()
        name = collector.test_connection(c) if platform == "tiktok" else collector.test_connection()
    except (AuthError, APIError, ValueError) as e:
        accounts.failed(c, platform, str(e), needs_login=isinstance(e, AuthError))
        raise HTTPException(502, str(e)) from None
    fields: dict = {"display_name": name}
    if platform == "instagram" and not accounts.get(c, platform).get("token_expires_at"):
        # A token made in the Meta dashboard lasts 60 days; refresh_tokens renews it before then.
        expires = dt.datetime.now(dt.UTC) + dt.timedelta(days=instagram.TOKEN_DAYS)
        fields["token_expires_at"] = expires.isoformat(timespec="seconds")
    accounts.connected_ok(c, platform, **fields)
    return {"ok": True, "message": f"Connected to {name}."}


class Start(BaseModel):
    write: bool = False


@router.post("/connections/youtube/start")
def youtube_start(body: Start, request: Request):
    port = request.app.state.guard.port or request.url.port
    try:
        url = google.start(port, body.write)
    except google.LoginError as e:
        raise HTTPException(400, str(e)) from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    opened = webbrowser.open(url)
    return {"auth_url": url, "opened": opened}


@router.post("/connections/telegram/pair")
async def telegram_pair(request: Request):
    if not secrets.get_secret("telegram_bot_token"):
        raise HTTPException(400, "Save the bot token first.")
    if not request.app.state.bot.running:
        request.app.state.bot.start()
    code, seconds = telegram_bot.new_pairing_code()
    return {"code": code, "valid_seconds": seconds}


# ---- Facebook: exchange a short-lived user token, then pick the Page ----------
FB_PAGES_SECONDS = 10 * 60
_fb_pages: dict[str, tuple[float, str, str]] = {}  # page id -> (time, name, page token); never sent out
_fb_lock = threading.Lock()


class FacebookExchange(BaseModel):
    app_id: str = Field(pattern=r"^\d{5,25}$")
    short_token: str = Field(min_length=20, max_length=1000)


@router.post("/connections/facebook/exchange")
def facebook_exchange(body: FacebookExchange, c: Conn):
    app_secret = secrets.get_secret("meta_app_secret")
    if not app_secret:
        raise HTTPException(400, "Save the App Secret first.")
    settings.set(c, "facebook.app_id", body.app_id)
    try:
        pages = facebook.exchange(body.app_id, app_secret, body.short_token.strip())
    except (AuthError, APIError) as e:
        raise HTTPException(502, str(e)) from None
    if not pages:
        raise HTTPException(400, "This Facebook account manages no Pages, or the token lacks pages_show_list.")
    with _fb_lock:
        _fb_pages.clear()
        now = time.monotonic()
        for p in pages:
            _fb_pages[p["id"]] = (now, p["name"], p["access_token"])
    return [{"id": p["id"], "name": p["name"]} for p in pages]


class FacebookPage(BaseModel):
    page_id: str = Field(pattern=r"^\d{5,25}$")


@router.post("/connections/facebook/page")
def facebook_page(body: FacebookPage, c: Conn):
    with _fb_lock:
        found = _fb_pages.pop(body.page_id, None)
        _fb_pages.clear()
    if not found or time.monotonic() - found[0] > FB_PAGES_SECONDS:
        raise HTTPException(400, "The Page list has expired. Press Exchange again.")
    _, name, token = found
    _secrets_call(secrets.set_secret, "facebook_page_token", token)
    settings.set(c, "facebook.page_id", body.page_id)
    accounts.connected_ok(c, "facebook", account_id=body.page_id, display_name=name)
    return {"ok": True, "message": f"Connected to {name}."}


# ---- TikTok: Login Kit for Desktop ---------------------------------------
class TikTokKey(BaseModel):
    client_key: str = Field(min_length=4, max_length=64)


@router.put("/connections/tiktok/client-key")
def tiktok_client_key(body: TikTokKey, c: Conn):
    settings.set(c, "tiktok.client_key", body.client_key.strip())
    return {"ok": True}


@router.post("/connections/tiktok/start")
def tiktok_start(request: Request, c: Conn):
    port = request.app.state.guard.port or request.url.port
    try:
        url = tiktok_login.start(c, port)
    except tiktok_login.LoginError as e:
        raise HTTPException(400, str(e)) from None
    return {"auth_url": url, "opened": webbrowser.open(url)}
