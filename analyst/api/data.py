"""Numbers for the dashboard: summary, daily, posts, alerts."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter

from analyst import metrics, settings
from analyst.api.deps import Conn, auth

router = APIRouter(prefix="/api", dependencies=auth)


@router.get("/summary")
def summary(c: Conn):
    return metrics.build_summary(c, settings.all(c))


@router.get("/daily")
def daily(c: Conn, days: int = 120):
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    rows = c.execute(
        "SELECT platform, date, views, watch_minutes, subs_gained, subs_lost FROM account_daily "
        "WHERE date >= ? AND views IS NOT NULL ORDER BY date", (since,)).fetchall()
    return [dict(r) for r in rows]


@router.get("/posts")
def posts(c: Conn):
    out = []
    for a in c.execute("SELECT DISTINCT platform, account FROM posts").fetchall():
        for p in metrics.post_table(c, a["platform"], a["account"], dt.date.today()):
            out.append({"platform": a["platform"], **p})
    return out


@router.get("/alerts")
def alert_log(c: Conn):
    return [dict(r) for r in c.execute("SELECT * FROM alert_log ORDER BY id DESC LIMIT 50")]
