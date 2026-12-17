"""Facebook Page (BLUEPRINT section 19.3): Page token exchange and a read-only collector."""

from __future__ import annotations

import datetime as dt
import sqlite3

import httpx

from analyst import db, secrets, settings
from analyst.collectors.base import HTTP, APIError, CollectResult, probe
from analyst.collectors.instagram import (
    INSIGHT_DAYS,
    VERSION,
    _day,
    _unix,
    meta_error,
    unsupported_metric,
)

PLATFORM = "facebook"
BASE = f"https://graph.facebook.com/{VERSION}"
MAX_VIDEOS = 200
SHORT_MAX_SEC = 90  # Facebook Reels are at most 90 seconds
VIDEO_FIELDS = "id,title,description,created_time,length,permalink_url,picture"
VIDEO_FIELDS_BASIC = "id,description,created_time,length,permalink_url"
REEL_METRICS = ["blue_reels_play_count", "post_video_avg_time_watched", "post_video_view_time"]
VIDEO_METRICS = ["total_video_views", "total_video_avg_time_watched", "total_video_view_total_time"]
PAGE_METRICS = ["page_media_view", "page_total_media_view_unique", "page_daily_follows_unique"]


class Graph(HTTP):
    def __init__(self, token: str, transport: httpx.BaseTransport | None = None):
        super().__init__(BASE, transport)
        self.token = token

    def get(self, path: str, **params) -> dict:
        if self.token:
            params["access_token"] = self.token
        return super().get(path, **params)

    def error(self, status: int, body: dict) -> Exception:
        return meta_error(status, body, "Facebook")


def connected() -> bool:
    return bool(secrets.get_secret("facebook_page_token"))


def exchange(app_id: str, app_secret: str, short_token: str,
             transport: httpx.BaseTransport | None = None) -> list[dict]:
    """Short-lived user token -> 60-day user token -> the Pages Rama manages, each with its Page token."""
    graph = Graph("", transport)
    long = graph.get("oauth/access_token", grant_type="fb_exchange_token", client_id=app_id,
                    client_secret=app_secret, fb_exchange_token=short_token)
    graph.token = long["access_token"]
    pages, page = [], graph.get("me/accounts", fields="id,name,access_token", limit=100)
    pages += page.get("data", [])
    while page.get("paging", {}).get("next"):
        page = graph.request("GET", page["paging"]["next"])
        pages += page.get("data", [])
    return [{"id": p["id"], "name": p.get("name", p["id"]), "access_token": p["access_token"]}
            for p in pages if p.get("access_token")]


def _series(resp: dict) -> dict:
    return {item["name"]: item.get("values", []) for item in resp.get("data", [])}


def _values(resp: dict) -> dict:
    return {item["name"]: (item.get("values") or [{}])[0].get("value") for item in resp.get("data", [])}


class FacebookCollector:
    platform = PLATFORM

    def __init__(self, token: str | None = None, page_id: str | None = None,
                 transport: httpx.BaseTransport | None = None):
        self.graph = Graph(token or secrets.get_secret("facebook_page_token") or "", transport)
        self.page_id = page_id

    def is_configured(self) -> bool:
        return bool(self.graph.token)

    def page(self, conn: sqlite3.Connection | None = None) -> dict:
        page_id = self.page_id or (settings.get(conn, "facebook.page_id") if conn is not None else None) or "me"
        try:
            return self.graph.get(page_id, fields="id,name,followers_count,fan_count")
        except APIError as e:
            if e.code != 100:
                raise
            return self.graph.get(page_id, fields="id,name")

    def test_connection(self) -> str:
        return self.page()["name"]

    def videos(self, page_id: str) -> list[dict]:
        try:
            page = self.graph.get(f"{page_id}/videos", fields=VIDEO_FIELDS, limit=50)
        except APIError as e:
            if e.code != 100:
                raise
            page = self.graph.get(f"{page_id}/videos", fields=VIDEO_FIELDS_BASIC, limit=50)
        items = list(page.get("data", []))
        while page.get("paging", {}).get("next") and len(items) < MAX_VIDEOS:
            page = self.graph.request("GET", page["paging"]["next"])
            items += page.get("data", [])
        return items[:MAX_VIDEOS]

    def collect(self, conn: sqlite3.Connection, today: dt.date) -> CollectResult:
        res = CollectResult(PLATFORM)
        info = self.page(conn)
        page_id = info["id"]
        linked = {r[0] for r in conn.execute("SELECT post_id FROM posts WHERE platform=? AND campaign_id IS NOT NULL",
                                              (PLATFORM,))}
        cutoff = today - dt.timedelta(days=INSIGHT_DAYS)
        for v in self.videos(page_id):
            length = v.get("length")
            short = length is not None and length <= SHORT_MAX_SEC
            created = v.get("created_time", "")
            url = v.get("permalink_url") or ""
            db.upsert_post(conn, {
                "platform": PLATFORM, "post_id": v["id"], "account": page_id,
                "title": (v.get("title") or (v.get("description") or "").split("\n")[0][:100]
                          or f"Facebook video {created[:10]}"),
                "published_at": created.replace("+0000", "+00:00") or None,
                "duration_sec": round(length) if length is not None else None,
                "format": "short" if short else "long",
                "url": url if url.startswith("http") else f"https://www.facebook.com{url}" if url else None,
                "description": v.get("description"), "thumbnail_url": v.get("picture"),
            })
            res.posts += 1
            published = dt.date.fromisoformat(created[:10]) if created else today
            if published < cutoff and v["id"] not in linked:
                continue
            kind, candidates = ("fb_reel", REEL_METRICS) if short else ("fb_video", VIDEO_METRICS)
            m = probe(conn, kind, candidates,
                      lambda metrics, vid=v["id"]: _values(self.graph.get(f"{vid}/video_insights",
                                                                          metric=",".join(metrics))),
                      unsupported_metric, res.notes)
            avg_ms = m.get("post_video_avg_time_watched", m.get("total_video_avg_time_watched"))
            total_ms = m.get("post_video_view_time", m.get("total_video_view_total_time"))
            db.upsert(conn, "post_snapshots", {
                "platform": PLATFORM, "post_id": v["id"], "date": today.isoformat(),
                "views": m.get("blue_reels_play_count", m.get("total_video_views")),
                "avg_view_sec": avg_ms / 1000 if avg_ms is not None else None,
                "watch_minutes": total_ms / 60000 if total_ms is not None else None,
            })
            res.snapshots += 1
        self._page_days(conn, info, today, res)
        conn.commit()
        return res

    def _page_days(self, conn, info: dict, today: dt.date, res: CollectResult) -> None:
        page_id = info["id"]
        followers = info.get("followers_count", info.get("fan_count"))
        db.upsert(conn, "account_daily", {"platform": PLATFORM, "account": page_id, "date": today.isoformat(),
                                          "followers": followers})
        since, until = _unix(today - dt.timedelta(days=28)), _unix(today)
        series = probe(conn, "fb_page", PAGE_METRICS,
                       lambda metrics: _series(self.graph.get(f"{page_id}/insights", metric=",".join(metrics),
                                                              period="day", since=since, until=until)),
                       unsupported_metric, res.notes)
        views = series.get("page_media_view") or series.get("page_total_media_view_unique") or []
        for point in views:
            db.upsert(conn, "account_daily", {"platform": PLATFORM, "account": page_id,
                                              "date": _day(point["end_time"]), "views": point.get("value")})
        for point in series.get("page_daily_follows_unique", []):
            db.upsert(conn, "account_daily", {"platform": PLATFORM, "account": page_id,
                                              "date": _day(point["end_time"]), "subs_gained": point.get("value")})
