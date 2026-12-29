"""YouTube collector: Data API v3 (video list) + Analytics API v2 (metrics).

Credentials come from the keychain (secrets.py): google_oauth_client (the OAuth client JSON) and
youtube_refresh_token. Save both once with:  python -m analyst youtube-login client_secret.json
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import sqlite3

from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from analyst import db, secrets

log = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
# Extra permission to change title/description/tags (only used after Rama presses Approve).
WRITE_SCOPE = "https://www.googleapis.com/auth/youtube.force-ssl"
PLATFORM = "youtube"
SHORTS_MAX_SEC = 180  # estimate: Shorts are at most 3 minutes
RETENTION_VIDEOS = 5  # retention curves for the N latest long videos
COMMENTS_MAX = 50  # latest comment threads per collection (1 quota unit)


def connected() -> bool:
    return bool(secrets.get_secret("youtube_refresh_token") and secrets.get_secret("google_oauth_client"))


def client_ids(client_json: str) -> tuple[str, str]:
    """client_id and client_secret from a Google OAuth client JSON (type Desktop or Web)."""
    try:
        data = json.loads(client_json)
    except ValueError:
        raise ValueError("This is not a JSON file. Download the OAuth client JSON from Google Cloud.") from None
    section = (data.get("installed") or data.get("web") or {}) if isinstance(data, dict) else {}
    if not section.get("client_id") or not section.get("client_secret"):
        raise ValueError("The file is not a Google OAuth client JSON (no client_id or client_secret).")
    return section["client_id"], section["client_secret"]


def is_auth_error(e: Exception) -> bool:
    """The saved login no longer works: Rama has to connect again."""
    return isinstance(e, RefreshError) or (isinstance(e, HttpError) and e.resp.status == 401)


def describe_error(e: Exception) -> str:
    if isinstance(e, RefreshError):
        return "Google rejected the saved login (expired or revoked)."
    if isinstance(e, HttpError):
        return f"YouTube API error {e.resp.status}: {e._get_reason()}"
    return f"{type(e).__name__}: {e}"


def channel_identity(creds: Credentials) -> tuple[str, str]:
    """(channel id, channel title) of the signed-in account."""
    data = build("youtube", "v3", credentials=creds, cache_discovery=False)
    items = data.channels().list(part="snippet", mine=True).execute().get("items", [])
    if not items:
        raise RuntimeError("This Google account has no YouTube channel.")
    return items[0]["id"], items[0]["snippet"]["title"]


def test_connection() -> tuple[str, str]:
    return channel_identity(stored_credentials())


def ensure_reporting_jobs(creds: Credentials) -> list[str]:
    """Create Reporting API jobs for the channel reach reports (impressions, thumbnail CTR), once.

    Google only starts generating a report after its job exists, so this runs at connect time
    even though the data is first used in M8. Returns the job ids."""
    svc = build("youtubereporting", "v1", credentials=creds, cache_discovery=False)
    types, token = [], None
    while True:
        resp = svc.reportTypes().list(pageToken=token).execute()
        types += [t["id"] for t in resp.get("reportTypes", [])]
        token = resp.get("nextPageToken")
        if not token:
            break
    wanted = sorted(t for t in types if t.startswith("channel_reach"))
    if not wanted:
        log.warning("No channel reach report type offered by the Reporting API.")
        return []
    existing, token = {}, None
    while True:
        resp = svc.jobs().list(pageToken=token).execute()
        existing |= {j["reportTypeId"]: j["id"] for j in resp.get("jobs", [])}
        token = resp.get("nextPageToken")
        if not token:
            break
    for report_type in wanted:
        if report_type not in existing:
            job = svc.jobs().create(body={"reportTypeId": report_type, "name": f"social-analyst {report_type}"}).execute()
            existing[report_type] = job["id"]
            log.info("Reporting API job created for %s.", report_type)
    return [existing[t] for t in wanted]


def stored_credentials() -> Credentials:
    refresh_token = secrets.get_secret("youtube_refresh_token")
    client_json = secrets.get_secret("google_oauth_client")
    if not refresh_token or not client_json:
        raise RuntimeError("YouTube is not connected. Run: python -m analyst youtube-login client_secret.json")
    client_id, client_secret = client_ids(client_json)
    return Credentials(
        token=None,
        refresh_token=refresh_token,
        client_id=client_id,
        client_secret=client_secret,
        token_uri="https://oauth2.googleapis.com/token",
        scopes=None,  # use whatever permissions were granted at login
    )


def login(client_secret_file: str, write: bool = False) -> tuple[str, str, bool]:
    """Open the browser once to grant permission, then save the client JSON and refresh token in the keychain.

    write=True adds permission to change video metadata (for the Proposals feature).
    Replaced by the in-app login (oauth/google.py) in M3.3."""
    from pathlib import Path

    from google_auth_oauthlib.flow import InstalledAppFlow

    client_json = Path(client_secret_file).read_text(encoding="utf-8")
    client_ids(client_json)  # fail early on a wrong file
    scopes = SCOPES + ([WRITE_SCOPE] if write else [])
    flow = InstalledAppFlow.from_client_secrets_file(client_secret_file, scopes)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    if not creds.refresh_token:
        raise RuntimeError("Google did not return a refresh token. Remove the app's access in your Google account and try again.")
    secrets.set_secret("google_oauth_client", client_json)
    secrets.set_secret("youtube_refresh_token", creds.refresh_token)
    log.info("YouTube connected; credentials saved in the keychain.")
    channel_id, title = channel_identity(creds)
    return channel_id, title, write


def parse_iso_duration(value: str) -> int:
    """'PT1H2M3S' -> 3723 seconds."""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value or "")
    if not m:
        return 0
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def _rows(resp: dict) -> list[dict]:
    names = [h["name"] for h in resp.get("columnHeaders", [])]
    return [dict(zip(names, r)) for r in resp.get("rows", []) or []]


def _thumbnail(snippet: dict) -> str | None:
    thumbs = snippet.get("thumbnails") or {}
    for size in ("maxres", "standard", "high", "medium", "default"):
        if thumbs.get(size, {}).get("url"):
            return thumbs[size]["url"]
    return None


def _count(stats: dict, key: str) -> int | None:
    """The Data API sends counters as strings, and leaves one out when the owner hides it."""
    value = stats.get(key)
    return int(value) if value not in (None, "") else None


def video_row(v: dict, account: str, now: str) -> dict:
    """One `videos` resource (parts snippet, contentDetails, status, statistics) as a `posts` row.

    A video that was never public (private, unlisted, or scheduled) has its upload time in publishedAt;
    status.publishAt is set only while the video is private and scheduled."""
    dur = parse_iso_duration(v["contentDetails"].get("duration", ""))
    status = v.get("status") or {}
    stats = v.get("statistics") or {}
    return {
        "platform": PLATFORM,
        "post_id": v["id"],
        "account": account,
        "title": v["snippet"]["title"],
        "published_at": v["snippet"]["publishedAt"],
        "duration_sec": dur,
        "format": "short" if dur <= SHORTS_MAX_SEC else "long",
        "url": f"https://www.youtube.com/watch?v={v['id']}",
        "description": v["snippet"].get("description", ""),
        "tags": ", ".join(v["snippet"].get("tags", [])),
        "thumbnail_url": _thumbnail(v["snippet"]),
        "privacy": status.get("privacyStatus"),
        "publish_at": status.get("publishAt"),
        "live_views": _count(stats, "viewCount"),
        "live_likes": _count(stats, "likeCount"),
        "live_comments": _count(stats, "commentCount"),
        "live_at": now,
    }


class YouTubeCollector:
    def __init__(self, conn: sqlite3.Connection, creds: Credentials | None = None, today: dt.date | None = None):
        self.conn = conn
        creds = creds or stored_credentials()
        self.data = build("youtube", "v3", credentials=creds, cache_discovery=False)
        self.analytics = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
        self.today = today or dt.date.today()
        self.account = ""

    # ---- Data API -------------------------------------------------------
    def channel(self) -> dict:
        resp = self.data.channels().list(part="snippet,contentDetails,statistics", mine=True).execute()
        items = resp.get("items", [])
        if not items:
            raise RuntimeError("This Google account has no YouTube channel yet.")
        return items[0]

    def videos(self, uploads_playlist: str) -> list[dict]:
        ids, token = [], None
        while True:
            resp = self.data.playlistItems().list(
                part="contentDetails", playlistId=uploads_playlist, maxResults=50, pageToken=token
            ).execute()
            ids += [it["contentDetails"]["videoId"] for it in resp.get("items", [])]
            token = resp.get("nextPageToken")
            if not token:
                break
        videos = []
        for i in range(0, len(ids), 50):
            resp = self.data.videos().list(part="snippet,contentDetails,status,statistics",
                                           id=",".join(ids[i : i + 50])).execute()
            videos += resp.get("items", [])
        return videos

    # ---- Analytics API --------------------------------------------------
    def query(self, **kwargs) -> list[dict]:
        resp = self.analytics.reports().query(ids="channel==MINE", **kwargs).execute()
        return _rows(resp)

    def collect(self) -> dict:
        today = self.today.isoformat()
        ch = self.channel()
        self.account = ch["id"]
        followers = int(ch["statistics"].get("subscriberCount", 0))

        # 1. Video metadata
        videos = self.videos(ch["contentDetails"]["relatedPlaylists"]["uploads"])
        now = db.now()
        for v in videos:
            db.upsert_post(self.conn, video_row(v, self.account, now))
        if not videos:
            self.conn.commit()
            return {"videos": 0}

        start = min(v["snippet"]["publishedAt"][:10] for v in videos)

        # 2. Lifetime metrics per video (today's snapshot)
        base_metrics = "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,comments,shares,subscribersGained"
        try:
            per_video = self.query(startDate=start, endDate=today, dimensions="video",
                                   metrics=base_metrics + ",engagedViews", sort="-views", maxResults=200)
        except HttpError:
            # engagedViews is not supported for this combination yet: fetch without it
            per_video = self.query(startDate=start, endDate=today, dimensions="video",
                                   metrics=base_metrics, sort="-views", maxResults=200)
        for r in per_video:
            db.upsert(self.conn, "post_snapshots", {
                "platform": PLATFORM, "post_id": r["video"], "date": today,
                "views": r.get("views"), "engaged_views": r.get("engagedViews"),
                "watch_minutes": r.get("estimatedMinutesWatched"),
                "avg_view_sec": r.get("averageViewDuration"), "avg_view_pct": r.get("averageViewPercentage"),
                "likes": r.get("likes"), "comments": r.get("comments"), "shares": r.get("shares"),
                "saves": None, "subs_gained": r.get("subscribersGained"),
            })

        # 3. Daily channel numbers, last 35 days (overwritten daily because YouTube data lags 2-3 days)
        since = (self.today - dt.timedelta(days=35)).isoformat()
        daily = self.query(startDate=since, endDate=today, dimensions="day",
                           metrics="views,estimatedMinutesWatched,subscribersGained,subscribersLost", sort="day")
        for r in daily:
            db.upsert(self.conn, "account_daily", {
                "platform": PLATFORM, "account": self.account, "date": r["day"],
                "views": r["views"], "engaged_views": None, "watch_minutes": r["estimatedMinutesWatched"],
                "subs_gained": r["subscribersGained"], "subs_lost": r["subscribersLost"],
                "followers": None,
            })
        # Today's subscriber count (YouTube daily data usually only arrives 2-3 days later).
        db.upsert(self.conn, "account_daily", {
            "platform": PLATFORM, "account": self.account, "date": today, "followers": followers,
        })

        # 4. Traffic sources and countries, last 28 days
        since28 = (self.today - dt.timedelta(days=28)).isoformat()
        for kind, dim in (("traffic_source", "insightTrafficSourceType"), ("country", "country")):
            rows = self.query(startDate=since28, endDate=today, dimensions=dim,
                              metrics="views,estimatedMinutesWatched", sort="-views", maxResults=25)
            for r in rows:
                db.upsert(self.conn, "breakdowns", {
                    "platform": PLATFORM, "account": self.account, "date": today, "kind": kind,
                    "key": r[dim], "views": r["views"], "watch_minutes": r["estimatedMinutesWatched"],
                })

        # 5. Retention curves for the latest long videos that viewers can watch (not private or scheduled)
        longs = sorted((v for v in videos if parse_iso_duration(v["contentDetails"].get("duration", "")) > SHORTS_MAX_SEC
                        and (v.get("status") or {}).get("privacyStatus") != "private"),
                       key=lambda v: v["snippet"]["publishedAt"], reverse=True)[:RETENTION_VIDEOS]
        for v in longs:
            rows = self.query(startDate=start, endDate=today, dimensions="elapsedVideoTimeRatio",
                              metrics="audienceWatchRatio", filters=f"video=={v['id']}")
            for r in rows:
                db.upsert(self.conn, "retention", {
                    "platform": PLATFORM, "post_id": v["id"], "date": today,
                    "elapsed_ratio": r["elapsedVideoTimeRatio"], "watch_ratio": r["audienceWatchRatio"],
                })

        # 6. Latest comments (for reply drafts) and the channel's playlists (for playlist proposals).
        # Optional: comments can be turned off on a channel, so a failure here does not fail the collection.
        comments = self.comments_and_playlists()

        self.conn.commit()
        return {"videos": len(videos), "per_video_rows": len(per_video), "daily_rows": len(daily),
                "comments": comments}

    def comments_and_playlists(self) -> int:
        from analyst import comments, settings

        saved = 0
        try:
            resp = self.data.commentThreads().list(
                part="snippet,replies", allThreadsRelatedToChannelId=self.account, maxResults=COMMENTS_MAX,
                order="time", textFormat="plainText").execute()
            # Threads Rama already answered (in YouTube Studio, say) need no draft.
            items = resp.get("items", [])
            saved = comments.save(self.conn, PLATFORM, [t for t in items if not _answered_by(t, self.account)])
            for t in items:
                if _answered_by(t, self.account):
                    self.conn.execute("UPDATE comments SET reply_status='replied' WHERE platform=? AND comment_id=? "
                                      "AND reply_status='new'", (PLATFORM, t["snippet"]["topLevelComment"]["id"]))
        except HttpError as e:
            log.warning("YouTube comments not fetched: %s", describe_error(e))
        try:
            resp = self.data.playlists().list(part="snippet", mine=True, maxResults=50).execute()
            settings.set(self.conn, "youtube.playlists",
                         [{"id": p["id"], "title": p["snippet"]["title"]} for p in resp.get("items", [])])
        except HttpError as e:
            log.warning("YouTube playlists not fetched: %s", describe_error(e))
        return saved


def _answered_by(thread: dict, channel_id: str) -> bool:
    """True when the comment is the channel's own, or the channel already replied in the thread."""
    top = thread.get("snippet", {}).get("topLevelComment", {}).get("snippet", {})
    if top.get("authorChannelId", {}).get("value") == channel_id:
        return True
    return any(r.get("snippet", {}).get("authorChannelId", {}).get("value") == channel_id
               for r in thread.get("replies", {}).get("comments", []))
