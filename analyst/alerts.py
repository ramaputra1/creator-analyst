"""Rule-based daily alerts (no AI)."""

from __future__ import annotations

import datetime as dt
import sqlite3
from statistics import median


def check(conn: sqlite3.Connection, config: dict, today: dt.date | None = None) -> list[str]:
    today = today or dt.date.today()
    rules = config.get("alert_thresholds", {})
    spike = rules.get("spike_x_median", 3.0)
    drop = rules.get("drop_x_median", 0.3)
    min_views = rules.get("min_daily_views", 50)
    messages = []

    accounts = conn.execute("SELECT DISTINCT platform, account FROM account_daily").fetchall()
    for a in accounts:
        rows = conn.execute(
            "SELECT date, views FROM account_daily WHERE platform=? AND account=? AND views IS NOT NULL ORDER BY date",
            (a["platform"], a["account"]),
        ).fetchall()
        if len(rows) < 8:
            continue
        last = rows[-1]
        history = [r["views"] for r in rows[-29:-1]]
        med = median(history)
        if med < min_views:
            continue
        ratio = last["views"] / med if med else 0
        if ratio >= spike:
            messages.append(
                f"[{a['platform']}] Spike: {last['views']:,} views on {last['date']} "
                f"({ratio:.1f}x the daily median of {med:,.0f}). Check which video took off and make follow-up content."
            )
        elif ratio <= drop:
            messages.append(
                f"[{a['platform']}] Sharp drop: {last['views']:,} views on {last['date']} "
                f"({ratio:.1f}x the daily median of {med:,.0f}). Check whether a video was restricted or got a claim."
            )

    # Whop clips whose counting window is almost over
    for r in conn.execute(
        """SELECT p.title, p.published_at, c.name, c.window_days FROM posts p
           JOIN campaigns c ON p.campaign_id = c.campaign_id"""
    ).fetchall():
        if not r["published_at"] or not r["window_days"]:
            continue
        left = r["window_days"] - (today - dt.date.fromisoformat(r["published_at"][:10])).days
        if left in (3, 1):
            messages.append(f"[whop] Clip \"{r['title']}\" ({r['name']}) has {left} day(s) left in the campaign window.")
    return messages
