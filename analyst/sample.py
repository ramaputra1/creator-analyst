"""Sample (fake) data for testing the app before real accounts are connected.

Every title and number here is MADE UP, for testing only. Stored in data/sample.db,
separate from the real database.
"""

from __future__ import annotations

import datetime as dt
import random
import sqlite3

from analyst import db

TITLES_LONG = [
    "Joseph and His Brothers | Bible Sleep Story",
    "Noah's Ark | Bible Sleep Story",
    "Moses in the Desert | Bible Sleep Story",
    "David and Goliath | Bible Sleep Story",
    "Ruth and Naomi | Bible Sleep Story",
    "Daniel in the Lions' Den | Bible Sleep Story",
    "Jonah and the Great Fish | Bible Sleep Story",
    "Esther the Queen | Bible Sleep Story",
    "Elijah on Mount Carmel | Bible Sleep Story",
    "The Tower of Babel | Bible Sleep Story",
    "Abraham's Journey | Bible Sleep Story",
    "Solomon's Temple | Bible Sleep Story",
]


def generate(conn: sqlite3.Connection, today: dt.date | None = None, seed: int = 7) -> None:
    rng = random.Random(seed)
    today = today or dt.date.today()
    acc = "UC_SAMPLE"

    # 200 days of daily channel history, growing slowly, with data ending 2 days before today (like real YouTube).
    subs = 0
    for i in range(200, 1, -1):
        day = today - dt.timedelta(days=i)
        growth = (200 - i) / 200
        views = int(10 + 250 * growth ** 2 * rng.uniform(0.7, 1.3))
        if i == 2:
            views *= 4  # spike to test alerts
        gained, lost = int(views * 0.004 + rng.random() * 3), rng.randint(0, 2)
        subs += gained - lost
        db.upsert(conn, "account_daily", {
            "platform": "youtube", "account": acc, "date": day.isoformat(),
            "views": views, "watch_minutes": views * rng.uniform(8, 12),
            "subs_gained": gained, "subs_lost": lost, "followers": None,
        })
    db.upsert(conn, "account_daily", {"platform": "youtube", "account": acc, "date": today.isoformat(), "followers": subs})

    # A long video every 8 days + a Short every 3 days
    posts = []
    for n, title in enumerate(TITLES_LONG):
        pub = today - dt.timedelta(days=96 - n * 8)
        posts.append(("long", f"L{n:02d}", title, pub, rng.randint(60, 180) * 60))
    for n in range(28):
        pub = today - dt.timedelta(days=84 - n * 3)
        posts.append(("short", f"S{n:02d}", f"Short {n + 1}: {TITLES_LONG[n % 12].split(' |')[0]}", pub, rng.randint(30, 59)))

    for fmt, pid, title, pub, dur in posts:
        db.upsert_post(conn, {
            "platform": "youtube", "post_id": pid, "account": acc, "title": title,
            "published_at": pub.isoformat() + "T15:00:00Z", "duration_sec": dur, "format": fmt,
            "url": f"https://www.youtube.com/watch?v={pid}",
            "description": f"{title}. Relax and drift off to sleep with this calm retelling.\n\nNarration based on the KJV.",
            "tags": "bible sleep story, sleep story, bedtime story",
        })
        strength = rng.lognormvariate(0, 0.6) * (3 if pid == "L00" else 1)
        for back in range(14, -1, -1):
            day = today - dt.timedelta(days=back)
            age = (day - pub).days
            if age < 0:
                continue
            base = (900 if fmt == "long" else 1500) * strength
            views = int(base * (1 - 0.85 ** (age + 1)) + (age * 6 * strength if fmt == "long" else 0))
            db.upsert(conn, "post_snapshots", {
                "platform": "youtube", "post_id": pid, "date": day.isoformat(),
                "views": views, "engaged_views": int(views * (0.9 if fmt == "long" else 0.6)),
                "watch_minutes": views * (dur / 60) * (0.12 if fmt == "long" else 0.7),
                "avg_view_sec": dur * (0.12 if fmt == "long" else 0.7),
                "avg_view_pct": round((12 if fmt == "long" else 70) * rng.uniform(0.7, 1.3), 1),
                "likes": int(views * 0.03), "comments": int(views * 0.004), "shares": int(views * 0.002),
                "saves": None, "subs_gained": int(views * 0.006),
            })

    for key, share in (("YT_SEARCH", 34), ("SUBSCRIBER", 8), ("RELATED_VIDEO", 31), ("SHORTS", 18), ("BROWSE", 9)):
        db.upsert(conn, "breakdowns", {"platform": "youtube", "account": acc, "date": today.isoformat(),
                                       "kind": "traffic_source", "key": key, "views": share * 100, "watch_minutes": share * 1500})
    for key, share in (("US", 41), ("PH", 14), ("ID", 11), ("GB", 7), ("CA", 6), ("IN", 5)):
        db.upsert(conn, "breakdowns", {"platform": "youtube", "account": acc, "date": today.isoformat(),
                                       "kind": "country", "key": key, "views": share * 100, "watch_minutes": share * 1500})

    for _, pid, *_ in [p for p in posts if p[0] == "long"][-5:]:
        for step in range(1, 101):
            x = step / 100
            db.upsert(conn, "retention", {"platform": "youtube", "post_id": pid, "date": today.isoformat(),
                                          "elapsed_ratio": x, "watch_ratio": round(0.55 * (1 - x) ** 2.5 + 0.02, 4)})

    # Sample Whop clips on TikTok
    db.upsert(conn, "campaigns", {"campaign_id": "C1", "name": "Sample podcast campaign", "platforms": "tiktok",
                                  "cpm_usd": 1.5, "max_payout_usd": 300, "window_days": 30, "ends_on": None, "notes": "sample data"})
    for n in range(4):
        pub = today - dt.timedelta(days=4 + n * 7)
        pid = f"T{n}"
        db.upsert_post(conn, {"platform": "tiktok", "post_id": pid, "account": "tt_sample", "title": f"Podcast clip {n + 1}",
                              "published_at": pub.isoformat() + "T12:00:00Z", "duration_sec": 45, "format": "clip",
                              "url": f"https://www.tiktok.com/@sample/video/{pid}", "campaign_id": "C1"})
        conn.execute("UPDATE posts SET campaign_id='C1' WHERE platform='tiktok' AND post_id=?", (pid,))
        db.upsert(conn, "post_snapshots", {"platform": "tiktok", "post_id": pid, "date": today.isoformat(),
                                           "views": int(rng.lognormvariate(9, 1)), "likes": 100, "comments": 5, "shares": 9})

    # A few Instagram Reels and Facebook videos, so every platform shows up in the UI
    _other_platforms(conn, rng, today)

    # Sample report and proposals so the web UI can be tried out
    conn.execute("INSERT INTO reports (created_at, period_end, markdown, cost_usd) VALUES (?, ?, ?, ?)", (
        f"{today.isoformat()}T00:05:00+00:00", (today - dt.timedelta(days=2)).isoformat(),
        ("## Summary\n(SAMPLE report from fake data.) Views rose 57% this week, driven by new Shorts.\n\n"
         "## Actions for next week\n1. Make 2 Shorts from the video with the best retention.\n"
         "2. Change the title of videos below the median."), 0.21))
    for pid, kind, cur, new, why in [
        ("L09", "title", "The Tower of Babel | Bible Sleep Story",
         "The Tower of Babel: Calm Bible Story for Deep Sleep (2 Hours)", "SAMPLE: 7-day views are 0.2x the long-video median."),
        (None, "note", None, "Make a thumbnail with the character's face and brighter candlelight.", "SAMPLE: manual suggestion."),
    ]:
        conn.execute("INSERT INTO proposals (created_at, platform, post_id, kind, current_value, proposed_value, reason) "
                     "VALUES (?, 'youtube', ?, ?, ?, ?, ?)", (f"{today.isoformat()}T00:06:00+00:00", pid, kind, cur, new, why))
    conn.commit()
    if db.schema_version(conn) >= 4:  # the migration test builds a version-1 DB without these columns
        _sample_outcome(conn, today)


def _sample_outcome(conn: sqlite3.Connection, today: dt.date) -> None:
    """A title change applied 7 days ago with its day-7 check, so the Outcomes tab has something to show.

    The sample only keeps 15 days of snapshots, so the check runs as if it were tomorrow (a real check
    waits one day after its window ends)."""
    from analyst import outcomes, settings

    applied = dt.datetime.combine(today - dt.timedelta(days=7), dt.time(9), tzinfo=dt.UTC)
    stamp = applied.isoformat(timespec="seconds")
    old, new = "David and Goliath | Bible Sleep Story", "David and Goliath: Calm Bible Story for Deep Sleep"
    pid = conn.execute(
        "INSERT INTO proposals (created_at, platform, post_id, kind, current_value, proposed_value, reason, status, "
        "decided_at, executed_at, approved_via, result) VALUES (?, 'youtube', 'L03', 'title', ?, ?, ?, 'executed', "
        "?, ?, 'web', 'SAMPLE: not really changed on YouTube.')",
        (stamp, old, new, "SAMPLE: 7-day views are below the long-video median.", stamp, stamp)).lastrowid
    conn.execute("UPDATE posts SET title=? WHERE platform='youtube' AND post_id='L03'", (new,))
    conn.execute("INSERT INTO action_log (created_at, proposal_id, platform, post_id, action, before_value, "
                 "after_value, approved_via, ok) VALUES (?, ?, 'youtube', 'L03', 'set_title', ?, ?, 'web', 1)",
                 (stamp, pid, old, new))
    outcomes.record_baseline(conn, pid, applied)
    tomorrow = dt.datetime.combine(today + dt.timedelta(days=1), dt.time(9), tzinfo=dt.UTC)
    outcomes.check_due(conn, settings.get(conn, "outcomes"), tomorrow)


def _other_platforms(conn: sqlite3.Connection, rng: random.Random, today: dt.date) -> None:
    for platform, acc, count, followers in (("instagram", "ig_sample", 6, 850), ("facebook", "fb_sample", 4, 310)):
        for i in range(30, 0, -1):
            day = today - dt.timedelta(days=i)
            db.upsert(conn, "account_daily", {"platform": platform, "account": acc, "date": day.isoformat(),
                                              "views": int(rng.uniform(150, 400)), "subs_gained": rng.randint(0, 6)})
        db.upsert(conn, "account_daily", {"platform": platform, "account": acc, "date": today.isoformat(),
                                          "followers": followers})
        for n in range(count):
            pid = f"{platform[:2].upper()}{n}"
            pub = today - dt.timedelta(days=3 + n * 6)
            db.upsert_post(conn, {"platform": platform, "post_id": pid, "account": acc,
                                  "title": f"Sample {platform} reel {n + 1}", "published_at": pub.isoformat() + "T12:00:00Z",
                                  "duration_sec": 30, "format": "short",
                                  "url": f"https://example.com/{platform}/{pid}"})
            for back in (8, 0):
                views = int(rng.lognormvariate(7, 0.8)) * (1 if back else 2)
                db.upsert(conn, "post_snapshots", {
                    "platform": platform, "post_id": pid, "date": (today - dt.timedelta(days=back)).isoformat(),
                    "views": views, "likes": views // 20, "saves": views // 90,  # schema v1 columns only
                    "avg_view_sec": rng.uniform(5, 14)})
