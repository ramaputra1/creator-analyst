"""Secrets (status only) and account connections (BLUEPRINT sections 5.5 and 7)."""

from __future__ import annotations

import logging
import webbrowser

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from analyst import accounts, secrets, settings, telegram_bot
from analyst.ai import registry
from analyst.api.deps import Conn, auth
from analyst.collectors import youtube
from analyst.oauth import google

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


@router.get("/connections")
def connections(request: Request, c: Conn):
    out = {"youtube": _youtube(c), "telegram": _telegram(c, request)}
    for platform in ("instagram", "facebook", "tiktok"):
        out[platform] = accounts.get(c, platform)  # M5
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
    raise HTTPException(404, "Testing this platform comes in a later stage.")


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
