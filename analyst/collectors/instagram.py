"""Instagram API with Instagram Login (BLUEPRINT section 19.2). Read only; the token is pasted in Settings."""

from __future__ import annotations

import datetime as dt
import sqlite3

import httpx

from analyst import db, secrets
from analyst.collectors.base import HTTP, APIError, AuthError, CollectResult, probe

PLATFORM = "instagram"
VERSION = "v27.0"  # Graph API version; check Meta's changelog when changing it
BASE = f"https://graph.instagram.com/{VERSION}"
MAX_MEDIA = 200
INSIGHT_DAYS = 90  # insights for posts this new, plus every Whop clip
BACKFILL_DAYS = 28
REFRESH_WHEN_LEFT = dt.timedelta(days=15)
TOKEN_DAYS = 60

MEDIA_FIELDS = "id,caption,media_type,media_product_type,permalink,timestamp,thumbnail_url,like_count,comments_count"
MEDIA_FIELDS_BASIC = "id,media_type,permalink,timestamp,thumbnail_url,like_count,comments_count"
REEL_METRICS = ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions",
                "ig_reels_avg_watch_time", "ig_reels_video_view_total_time", "reels_skip_rate"]
POST_METRICS = ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions"]


class Graph(HTTP):
    def __init__(self, token: str, transport: httpx.BaseTransport | None = None):
        super().__init__(BASE, transport)
        self.token = token

    def get(self, path: str, **params) -> dict:
        return super().get(path, access_token=self.token, **params)

    def error(self, status: int, body: dict) -> Exception:
        return meta_error(status, body, "Instagram")


def meta_error(status: int, body: dict, name: str) -> Exception:
    err = body.get("error") if isinstance(body.get("error"), dict) else {}
    code, message = err.get("code"), err.get("message") or f"HTTP {status}"
    if code == 190 or status == 401:
        return AuthError(f"{name} token expired or was revoked: {message}")
    return APIError(f"{name}: {message}", status, code, body)


def unsupported_metric(e: APIError) -> bool:
    return e.code == 100


def connected() -> bool:
    return bool(secrets.get_secret("instagram_token"))


def _day(end_time: str) -> str:
    """Meta day values end at the next day's boundary: the value belongs to the day before end_time."""
    return (dt.datetime.fromisoformat(end_time.replace("+0000", "+00:00")) - dt.timedelta(days=1)).date().isoformat()


def _unix(d: dt.date) -> int:
    return int(dt.datetime.combine(d, dt.time(), dt.UTC).timestamp())


def _title(caption: str | None, ts: str) -> str:
    line = (caption or "").strip().split("\n")[0]
    return (line[:97] + "…") if len(line) > 100 else (line or f"Instagram post {ts[:10]}")


def _values(resp: dict) -> dict:
    out = {}
    for item in resp.get("data", []):
        if "total_value" in item:
            out[item["name"]] = item["total_value"].get("value")
        elif item.get("values"):
            out[item["name"]] = item["values"][0].get("value")
    return out


class InstagramCollector:
    platform = PLATFORM

    def __init__(self, token: str | None = None, transport: httpx.BaseTransport | None = None):
        self.graph = Graph(token or secrets.get_secret("instagram_token") or "", transport)

    def is_configured(self) -> bool:
        return bool(self.graph.token)

    def profile(self) -> dict:
        return self.graph.get("me", fields="id,username,name,followers_count,media_count")

    def test_connection(self) -> str:
        return "@" + self.profile()["username"]

    def media(self) -> list[dict]:
        try:
            page = self.graph.get("me/media", fields=MEDIA_FIELDS, limit=50)
        except APIError as e:
            if e.code != 100:
                raise
            page = self.graph.get("me/media", fields=MEDIA_FIELDS_BASIC, limit=50)  # fields not offered
        items = list(page.get("data", []))
        while page.get("paging", {}).get("next") and len(items) < MAX_MEDIA:
            page = self.graph.request("GET", page["paging"]["next"])
            items += page.get("data", [])
        return items[:MAX_MEDIA]

    def collect(self, conn: sqlite3.Connection, today: dt.date) -> CollectResult:
        res = CollectResult(PLATFORM)
        prof = self.profile()
        account = prof["id"]
        linked = {r[0] for r in conn.execute("SELECT post_id FROM posts WHERE platform=? AND campaign_id IS NOT NULL",
                                              (PLATFORM,))}
        cutoff = today - dt.timedelta(days=INSIGHT_DAYS)
        for m in self.media():
            video = m.get("media_type") == "VIDEO" or m.get("media_product_type") == "REELS"
            db.upsert_post(conn, {
                "platform": PLATFORM, "post_id": m["id"], "account": account,
                "title": _title(m.get("caption"), m.get("timestamp", "")),
                "published_at": m.get("timestamp", "").replace("+0000", "+00:00") or None,
                "format": "short" if video else "post", "url": m.get("permalink"),
                "description": m.get("caption"), "thumbnail_url": m.get("thumbnail_url"),
            })
            res.posts += 1
            published = dt.date.fromisoformat(m["timestamp"][:10]) if m.get("timestamp") else today
            if published < cutoff and m["id"] not in linked:
                continue
            kind, candidates = ("ig_reel", REEL_METRICS) if video else ("ig_post", POST_METRICS)
            v = probe(conn, kind, candidates,
                      lambda metrics, mid=m["id"]: _values(self.graph.get(f"{mid}/insights", metric=",".join(metrics))),
                      unsupported_metric, res.notes)
            avg_ms, total_ms = v.get("ig_reels_avg_watch_time"), v.get("ig_reels_video_view_total_time")
            db.upsert(conn, "post_snapshots", {
                "platform": PLATFORM, "post_id": m["id"], "date": today.isoformat(),
                "views": v.get("views"), "reach": v.get("reach"),
                "likes": v.get("likes", m.get("like_count")), "comments": v.get("comments", m.get("comments_count")),
                "shares": v.get("shares"), "saves": v.get("saved"),
                "avg_view_sec": avg_ms / 1000 if avg_ms is not None else None,
                "watch_minutes": total_ms / 60000 if total_ms is not None else None,
                "skip_rate": v.get("reels_skip_rate"),
            })
            res.snapshots += 1
        self._account_days(conn, account, prof, today, res)
        conn.commit()
        return res

    def _account_days(self, conn, account: str, prof: dict, today: dt.date, res: CollectResult) -> None:
        db.upsert(conn, "account_daily", {"platform": PLATFORM, "account": account, "date": today.isoformat(),
                                          "followers": prof.get("followers_count")})
        since, until = today - dt.timedelta(days=29), today
        for metric, column in (("reach", "reach"), ("follower_count", "subs_gained")):
            try:
                resp = self.graph.get(f"{account}/insights", metric=metric, period="day", metric_type="time_series",
                                      since=_unix(since), until=_unix(until))
            except APIError as e:
                res.notes.append(f"account {metric} not available ({e})")
                continue
            for item in resp.get("data", []):
                for point in item.get("values", []):
                    db.upsert(conn, "account_daily", {"platform": PLATFORM, "account": account,
                                                      "date": _day(point["end_time"]), column: point.get("value")})
        # Account views only exist as one total per range: fill the days that are still missing.
        have = {r[0] for r in conn.execute(
            "SELECT date FROM account_daily WHERE platform=? AND account=? AND views IS NOT NULL", (PLATFORM, account))}
        for back in range(1, BACKFILL_DAYS + 1):
            day = today - dt.timedelta(days=back)
            if day.isoformat() in have:
                continue
            try:
                resp = self.graph.get(f"{account}/insights", metric="views", period="day", metric_type="total_value",
                                      since=_unix(day), until=_unix(day + dt.timedelta(days=1)))
            except APIError as e:
                res.notes.append(f"account views not available ({e})")
                break
            db.upsert(conn, "account_daily", {"platform": PLATFORM, "account": account, "date": day.isoformat(),
                                              "views": _values(resp).get("views")})


def refresh_token(conn: sqlite3.Connection, now: dt.datetime, transport: httpx.BaseTransport | None = None) -> str:
    """Refresh the long-lived token when less than 15 days are left (BLUEPRINT 19.2)."""
    from analyst import accounts
    token = secrets.get_secret("instagram_token")
    if not token:
        return "not connected"
    expires = accounts.get(conn, PLATFORM).get("token_expires_at")
    if expires and dt.datetime.fromisoformat(expires) - now > REFRESH_WHEN_LEFT:
        return "not due"
    http = HTTP("https://graph.instagram.com", transport)
    http.error = lambda status, body: meta_error(status, body, "Instagram")  # type: ignore[method-assign]
    body = http.get("refresh_access_token", grant_type="ig_refresh_token", access_token=token)
    secrets.set_secret("instagram_token", body["access_token"])
    until = now + dt.timedelta(seconds=int(body.get("expires_in") or TOKEN_DAYS * 86400))
    accounts.update(conn, PLATFORM, token_expires_at=until.isoformat(timespec="seconds"))
    return f"refreshed, valid until {until:%Y-%m-%d}"
