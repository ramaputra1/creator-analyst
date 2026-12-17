"""TikTok Display API (BLUEPRINT section 19.4, path 2): followers and per-video counts.

Access tokens last 2 hours and refresh tokens 180 days; every refresh returns a new refresh token
that replaces the old one (always store the latest)."""

from __future__ import annotations

import datetime as dt
import sqlite3

import httpx

from analyst import accounts, db, secrets, settings
from analyst.collectors.base import HTTP, APIError, AuthError, CollectResult

PLATFORM = "tiktok"
API = "https://open.tiktokapis.com/v2"
TOKEN_URL = f"{API}/oauth/token/"
MAX_VIDEOS = 200
REFRESH_MARGIN = dt.timedelta(minutes=5)
USER_FIELDS = "open_id,display_name,avatar_url,follower_count,following_count,likes_count,video_count"
VIDEO_FIELDS = ("id,title,video_description,create_time,duration,cover_image_url,share_url,"
                "view_count,like_count,comment_count,share_count")
AUTH_CODES = {"access_token_invalid", "scope_not_authorized", "invalid_grant"}


class Client(HTTP):
    def error(self, status: int, body: dict) -> Exception:
        err = body.get("error")
        if isinstance(err, dict):  # API v2: {"error": {"code", "message", "log_id"}}
            code, message = err.get("code"), err.get("message") or f"HTTP {status}"
        else:  # OAuth: {"error": "invalid_grant", "error_description": ...}
            code, message = err, body.get("error_description") or f"HTTP {status}"
        if code in AUTH_CODES or status == 401:
            return AuthError(f"TikTok login expired: {message}")
        return APIError(f"TikTok: {message}", status, code, body)


def connected() -> bool:
    return bool(secrets.get_secret("tiktok_refresh_token"))


def client_credentials(conn: sqlite3.Connection) -> tuple[str, str]:
    key, secret = settings.get(conn, "tiktok.client_key"), secrets.get_secret("tiktok_client_secret")
    if not key or not secret:
        raise ValueError("Save the TikTok client key and client secret first (Settings > Accounts > TikTok).")
    return key, secret


def save_tokens(conn: sqlite3.Connection, body: dict, now: dt.datetime) -> None:
    secrets.set_secret("tiktok_access_token", body["access_token"])
    if body.get("refresh_token"):
        secrets.set_secret("tiktok_refresh_token", body["refresh_token"])
    until = now + dt.timedelta(seconds=int(body.get("expires_in") or 7200))
    accounts.update(conn, PLATFORM, token_expires_at=until.isoformat(timespec="seconds"))


def refresh(conn: sqlite3.Connection, now: dt.datetime, transport: httpx.BaseTransport | None = None) -> str:
    token = secrets.get_secret("tiktok_refresh_token")
    if not token:
        return "not connected"
    key, secret = client_credentials(conn)
    body = Client(API, transport).request("POST", TOKEN_URL, data={
        "client_key": key, "client_secret": secret, "grant_type": "refresh_token", "refresh_token": token})
    save_tokens(conn, body, now)
    return "refreshed"


class TikTokCollector:
    platform = PLATFORM

    def __init__(self, transport: httpx.BaseTransport | None = None):
        self.transport = transport
        self.http = Client(API, transport)

    def is_configured(self) -> bool:
        return connected()

    def _token(self, conn: sqlite3.Connection | None, now: dt.datetime) -> str:
        if conn is not None:
            expires = accounts.get(conn, PLATFORM).get("token_expires_at")
            if not expires or dt.datetime.fromisoformat(expires) - now < REFRESH_MARGIN:
                refresh(conn, now, self.transport)
        token = secrets.get_secret("tiktok_access_token")
        if not token:
            raise AuthError("TikTok is not connected.")
        return token

    def user(self, token: str) -> dict:
        body = self.http.request("GET", "user/info/", params={"fields": USER_FIELDS},
                                 headers={"Authorization": f"Bearer {token}"})
        return body.get("data", {}).get("user", {})

    def videos(self, token: str) -> list[dict]:
        items, cursor = [], None
        while len(items) < MAX_VIDEOS:
            payload = {"max_count": 20} | ({"cursor": cursor} if cursor else {})
            body = self.http.request("POST", "video/list/", params={"fields": VIDEO_FIELDS}, json=payload,
                                     headers={"Authorization": f"Bearer {token}"})
            data = body.get("data", {})
            items += data.get("videos", [])
            cursor = data.get("cursor")
            if not data.get("has_more") or not cursor:
                break
        return items[:MAX_VIDEOS]

    def test_connection(self, conn: sqlite3.Connection | None = None) -> str:
        user = self.user(self._token(conn, dt.datetime.now(dt.UTC)))
        return user.get("display_name") or user.get("open_id", "TikTok")

    def collect(self, conn: sqlite3.Connection, today: dt.date, now: dt.datetime | None = None) -> CollectResult:
        res = CollectResult(PLATFORM)
        token = self._token(conn, now or dt.datetime.now(dt.UTC))
        user = self.user(token)
        account = user["open_id"]
        previous = conn.execute(
            "SELECT MAX(date) FROM post_snapshots WHERE platform=? AND date < ?", (PLATFORM, today.isoformat())
        ).fetchone()[0]
        old_views = dict(conn.execute("SELECT post_id, views FROM post_snapshots WHERE platform=? AND date=?",
                                      (PLATFORM, previous)).fetchall()) if previous else {}
        gained = 0
        for v in self.videos(token):
            created = dt.datetime.fromtimestamp(int(v.get("create_time") or 0), dt.UTC)
            title = v.get("title") or (v.get("video_description") or "").split("\n")[0][:100]
            db.upsert_post(conn, {
                "platform": PLATFORM, "post_id": str(v["id"]), "account": account,
                "title": title or f"TikTok video {created:%Y-%m-%d}",
                "published_at": created.isoformat(timespec="seconds"), "duration_sec": v.get("duration"),
                "format": "short", "url": v.get("share_url"), "description": v.get("video_description"),
                "thumbnail_url": v.get("cover_image_url"),
            })
            db.upsert(conn, "post_snapshots", {
                "platform": PLATFORM, "post_id": str(v["id"]), "date": today.isoformat(),
                "views": v.get("view_count"), "likes": v.get("like_count"),
                "comments": v.get("comment_count"), "shares": v.get("share_count"),
            })
            if str(v["id"]) in old_views and v.get("view_count") is not None:
                gained += max(0, v["view_count"] - (old_views[str(v["id"])] or 0))
            res.posts += 1
            res.snapshots += 1
        # TikTok has no daily account views: today's views = growth since the previous snapshot.
        db.upsert(conn, "account_daily", {"platform": PLATFORM, "account": account, "date": today.isoformat(),
                                          "followers": user.get("follower_count"),
                                          "views": gained if previous else None})
        conn.commit()
        return res
