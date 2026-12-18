"""Metrics engine: every number is computed here, not by the AI."""

from __future__ import annotations

import datetime as dt
import sqlite3
from statistics import median


def _d(s: str) -> dt.date:
    return dt.date.fromisoformat(s[:10])


def _pct_change(now: float, before: float) -> float | None:
    if not before:
        return None
    return round((now - before) / before * 100, 1)


def account_summary(conn: sqlite3.Connection, platform: str, account: str, today: dt.date, targets: dict) -> dict:
    rows = conn.execute(
        "SELECT * FROM account_daily WHERE platform=? AND account=? ORDER BY date", (platform, account)
    ).fetchall()
    with_data = [r for r in rows if r["views"] is not None]
    out: dict = {"platform": platform, "account": account}
    followers = [r["followers"] for r in rows if r["followers"] is not None]
    out["followers"] = followers[-1] if followers else None
    if not with_data:
        return out

    # YouTube data lags 2-3 days: the week is counted back from the last date that has data.
    last = _d(with_data[-1]["date"])
    out["data_until"] = last.isoformat()

    def window(days_back_start: int, days_back_end: int) -> dict:
        lo, hi = last - dt.timedelta(days=days_back_start - 1), last - dt.timedelta(days=days_back_end)
        sel = [r for r in with_data if lo <= _d(r["date"]) <= hi]
        return {
            "views": sum(r["views"] or 0 for r in sel),
            "watch_hours": round(sum(r["watch_minutes"] or 0 for r in sel) / 60, 1),
            "subs_net": sum((r["subs_gained"] or 0) - (r["subs_lost"] or 0) for r in sel),
            "days": len(sel),
        }

    this_week, prev_week = window(7, 0), window(14, 7)
    out["this_week"] = this_week
    out["last_week"] = prev_week
    out["change_pct"] = {
        k: _pct_change(this_week[k], prev_week[k]) for k in ("views", "watch_hours", "subs_net")
    }

    last28 = [r["views"] or 0 for r in with_data if _d(r["date"]) > last - dt.timedelta(days=28)]
    out["median_daily_views_28d"] = median(last28) if last28 else 0

    if platform == "youtube":
        year = [r for r in with_data if _d(r["date"]) > last - dt.timedelta(days=365)]
        hours_365 = sum(r["watch_minutes"] or 0 for r in year) / 60
        recent28 = [r for r in with_data if _d(r["date"]) > last - dt.timedelta(days=28)]
        hours_per_day = sum(r["watch_minutes"] or 0 for r in recent28) / 60 / max(len(recent28), 1)
        target_h = targets.get("yt_watch_hours_12m", 4000)
        target_s = targets.get("yt_subscribers", 1000)
        subs = out["followers"] or 0
        subs_per_day = sum((r["subs_gained"] or 0) - (r["subs_lost"] or 0) for r in recent28) / max(len(recent28), 1)
        out["monetization_progress"] = {
            "watch_hours_365d": round(hours_365, 1),
            "target_hours": target_h,
            "hours_pct": round(hours_365 / target_h * 100, 1),
            "eta_days_to_target_hours": _eta(target_h - hours_365, hours_per_day),
            "subscribers": subs,
            "target_subscribers": target_s,
            "subscribers_pct": round(subs / target_s * 100, 1) if target_s else None,
            "eta_days_to_target_subscribers": _eta(target_s - subs, subs_per_day),
            "note": "Watch hours here include Shorts; YPP only counts public long-form videos, so the real number is a bit lower.",
        }
    return out


def _eta(remaining: float, per_day: float) -> int | None:
    if remaining <= 0:
        return 0
    if per_day <= 0:
        return None
    return round(remaining / per_day)


def post_table(conn: sqlite3.Connection, platform: str, account: str, today: dt.date) -> list[dict]:
    posts = conn.execute(
        "SELECT * FROM posts WHERE platform=? AND account=?", (platform, account)
    ).fetchall()
    result = []
    for p in posts:
        snaps = conn.execute(
            "SELECT * FROM post_snapshots WHERE platform=? AND post_id=? ORDER BY date", (platform, p["post_id"])
        ).fetchall()
        if not snaps:
            continue
        latest = snaps[-1]
        week_ago = _d(latest["date"]) - dt.timedelta(days=7)
        base = next((s for s in reversed(snaps) if _d(s["date"]) <= week_ago), None)
        age = (today - _d(p["published_at"])).days if p["published_at"] else None
        if base is not None:
            views_7d = (latest["views"] or 0) - (base["views"] or 0)
        elif age is not None and age <= 7:
            views_7d = latest["views"] or 0  # new post: every view happened this week
        else:
            views_7d = None  # not enough snapshot history yet
        result.append({
            "post_id": p["post_id"],
            "title": p["title"],
            "format": p["format"],
            "age_days": age,
            "duration_min": round((p["duration_sec"] or 0) / 60, 1),
            "views_total": latest["views"],
            "views_7d": views_7d,
            # None = the platform does not report it (shown as "–", never as 0)
            "watch_hours_total": round(latest["watch_minutes"] / 60, 1) if latest["watch_minutes"] is not None else None,
            "avg_pct_viewed": latest["avg_view_pct"],
            "avg_min_viewed": round(latest["avg_view_sec"] / 60, 1) if latest["avg_view_sec"] is not None else None,
            "avg_view_sec": latest["avg_view_sec"],
            "likes": latest["likes"],
            "comments": latest["comments"],
            "shares": latest["shares"],
            "saves": latest["saves"],
            "reach": latest["reach"],
            "skip_rate": latest["skip_rate"],
            "subs_gained": latest["subs_gained"],
            "campaign_id": p["campaign_id"],
            "url": p["url"],
        })

    # Compare each post with the median of the same format.
    for fmt in {r["format"] for r in result}:
        # Older posts naturally grow slowly, so peers are posts from the last 28 days (at least 3 posts, otherwise 90 days).
        peers = [r for r in result if r["format"] == fmt and r["age_days"] is not None and r["age_days"] <= 28]
        if len(peers) < 3:
            peers = [r for r in result if r["format"] == fmt and r["age_days"] is not None and r["age_days"] <= 90]
        vals = [r["views_7d"] for r in peers if r["views_7d"] is not None]
        med = median(vals) if vals else 0
        for r in result:
            if r["format"] == fmt:
                r["format_median_views_7d"] = med
                r["ratio_vs_median"] = round(r["views_7d"] / med, 2) if med and r["views_7d"] is not None else None
    result.sort(key=lambda r: r["views_7d"] or 0, reverse=True)
    return result


def _remaining_pct_at(curve: list, x: float) -> float:
    """Audience remaining (%) at the curve point closest to elapsed ratio x."""
    best = min(curve, key=lambda c: abs(c["elapsed_ratio"] - x))
    return round(best["watch_ratio"] * 100, 1)


def retention_points(conn: sqlite3.Connection, platform: str) -> list[dict]:
    """Share of viewers still watching at 5%, 25%, 50%, and 90% of the duration."""
    out = []
    ids = conn.execute(
        "SELECT post_id, MAX(date) AS d FROM retention WHERE platform=? GROUP BY post_id", (platform,)
    ).fetchall()
    for row in ids:
        curve = conn.execute(
            "SELECT elapsed_ratio, watch_ratio FROM retention WHERE platform=? AND post_id=? AND date=? ORDER BY elapsed_ratio",
            (platform, row["post_id"], row["d"]),
        ).fetchall()
        if not curve:
            continue
        title = conn.execute("SELECT title, duration_sec FROM posts WHERE platform=? AND post_id=?",
                             (platform, row["post_id"])).fetchone()

        out.append({
            "post_id": row["post_id"],
            "title": title["title"] if title else None,
            "duration_min": round((title["duration_sec"] or 0) / 60, 1) if title else None,
            "audience_remaining_pct": {k: _remaining_pct_at(curve, x)
                                       for k, x in (("5%", 0.05), ("25%", 0.25), ("50%", 0.5), ("90%", 0.9))},
        })
    return out


def breakdown_shares(conn: sqlite3.Connection, platform: str, account: str) -> dict:
    latest = conn.execute(
        "SELECT MAX(date) AS d FROM breakdowns WHERE platform=? AND account=?", (platform, account)
    ).fetchone()["d"]
    if not latest:
        return {}
    out = {}
    for kind in ("traffic_source", "country"):
        rows = conn.execute(
            "SELECT key, views FROM breakdowns WHERE platform=? AND account=? AND date=? AND kind=? ORDER BY views DESC",
            (platform, account, latest, kind),
        ).fetchall()
        total = sum(r["views"] or 0 for r in rows) or 1
        out[kind] = [{"name": r["key"], "views_pct": round((r["views"] or 0) / total * 100, 1)} for r in rows[:8]]
    return out


def whop_estimates(conn: sqlite3.Connection, today: dt.date) -> list[dict]:
    rows = conn.execute(
        """SELECT p.platform, p.post_id, p.title, p.published_at, p.url, c.*
           FROM posts p JOIN campaigns c ON p.campaign_id = c.campaign_id"""
    ).fetchall()
    out = []
    for r in rows:
        snap = conn.execute(
            "SELECT views FROM post_snapshots WHERE platform=? AND post_id=? ORDER BY date DESC LIMIT 1",
            (r["platform"], r["post_id"]),
        ).fetchone()
        views = (snap["views"] if snap else 0) or 0
        payout = views / 1000 * r["cpm_usd"]
        if r["max_payout_usd"]:
            payout = min(payout, r["max_payout_usd"])
        age = (today - _d(r["published_at"])).days if r["published_at"] else None
        out.append({
            "campaign": r["name"],
            "platform": r["platform"],
            "clip": r["title"],
            "url": r["url"],
            "views": views,
            "rate_per_1000_usd": r["cpm_usd"],
            "estimated_payout_usd": round(payout, 2),
            "days_left_in_window": (r["window_days"] - age) if age is not None and r["window_days"] else None,
        })
    return out


def _compact(row: dict) -> dict:
    """Drop empty fields so the prompt to the AI uses fewer tokens."""
    return {k: v for k, v in row.items() if v is not None and k != "url"}


def build_summary(conn: sqlite3.Connection, config: dict, today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    targets = config.get("targets", {})
    accounts = conn.execute("SELECT DISTINCT platform, account FROM posts ORDER BY platform").fetchall()
    summary = {"report_date": today.isoformat(), "accounts": []}
    for a in accounts:
        acc = account_summary(conn, a["platform"], a["account"], today, targets)
        posts = post_table(conn, a["platform"], a["account"], today)
        acc["top_posts_7d"] = [_compact(p) for p in posts[:5]]
        # Weakest = posts from the last 28 days with the smallest view growth (older posts naturally slow down).
        rest = [p for p in posts[5:] if p["views_7d"] is not None and (p["age_days"] or 0) <= 28]
        acc["weakest_posts_7d"] = [_compact(p) for p in rest[-5:][::-1]]
        acc["post_count"] = len(posts)
        acc["breakdown_28d"] = breakdown_shares(conn, a["platform"], a["account"])
        if a["platform"] == "youtube":
            acc["latest_long_video_retention"] = retention_points(conn, "youtube")
        summary["accounts"].append(acc)
    summary["whop"] = whop_estimates(conn, today)
    summary["whop_total_estimate_usd"] = round(sum(w["estimated_payout_usd"] for w in summary["whop"]), 2)
    return summary


def ai_cost_month(conn: sqlite3.Connection, today: dt.date) -> float:
    """AI spend in today's calendar month (US$), from ai_usage (every AI call)."""
    from analyst.ai import registry
    return registry.month_cost(conn, today)


# ---- Outcome tracker numbers (BLUEPRINT section 9.4) ------------------------------------------

def snapshot_on(conn: sqlite3.Connection, platform: str, post_id: str, day: dt.date) -> sqlite3.Row | None:
    """The latest lifetime snapshot dated on or before `day`."""
    return conn.execute(
        "SELECT * FROM post_snapshots WHERE platform=? AND post_id=? AND date<=? ORDER BY date DESC LIMIT 1",
        (platform, post_id, day.isoformat())).fetchone()


def window_metrics(conn: sqlite3.Connection, platform: str, post_id: str, start: dt.date, end: dt.date,
                   max_gap_days: int = 2) -> dict | None:
    """Views and engaged views gained between `start` and `end`, plus avg_view_pct at `end`.

    None when there is no snapshot within `max_gap_days` of either end (data missing)."""
    a, b = snapshot_on(conn, platform, post_id, start), snapshot_on(conn, platform, post_id, end)
    if not b or (end - _d(b["date"])).days > max_gap_days:
        return None
    if a and (start - _d(a["date"])).days > max_gap_days:
        return None
    if not a:
        # No snapshot at the start counts as 0 only for a post published inside the window.
        post = conn.execute("SELECT published_at FROM posts WHERE platform=? AND post_id=?",
                            (platform, post_id)).fetchone()
        if not post or not post["published_at"] or _d(post["published_at"]) < start - dt.timedelta(days=max_gap_days):
            return None

    def gained(field: str) -> int | None:
        if b[field] is None:
            return None
        return max(0, b[field] - ((a[field] or 0) if a else 0))

    return {"views": gained("views"), "engaged_views": gained("engaged_views"), "avg_view_pct": b["avg_view_pct"]}


def control_candidates(conn: sqlite3.Connection, platform: str, post_id: str, day: dt.date,
                       changed_days: int = 28) -> list[str]:
    """Same format, age 0.5-2x this post's age on `day`, not changed in the last `changed_days`, no campaign."""
    post = conn.execute("SELECT format, published_at FROM posts WHERE platform=? AND post_id=?",
                        (platform, post_id)).fetchone()
    if not post or not post["published_at"]:
        return []
    age = max(1, (day - _d(post["published_at"])).days)
    since = (day - dt.timedelta(days=changed_days)).isoformat()
    changed = {r[0] for r in conn.execute(
        "SELECT post_id FROM proposals WHERE platform=? AND executed_at IS NOT NULL AND executed_at>=? "
        "AND kind IN ('title','description','tags','thumbnail')", (platform, since))}
    out = []
    for r in conn.execute("SELECT post_id, published_at FROM posts WHERE platform=? AND format IS ? AND post_id<>? "
                          "AND campaign_id IS NULL AND published_at IS NOT NULL",
                          (platform, post["format"], post_id)):
        other_age = (day - _d(r["published_at"])).days
        if 0.5 * age <= other_age <= 2 * age and r["post_id"] not in changed:
            out.append(r["post_id"])
    return out


def control_median(conn: sqlite3.Connection, platform: str, post_ids: list[str], start: dt.date,
                   end: dt.date) -> tuple[float | None, int]:
    """Median views gained by the control posts in the window, and how many had data."""
    vals = [w["views"] for pid in post_ids
            if (w := window_metrics(conn, platform, pid, start, end)) and w["views"] is not None]
    return (median(vals) if vals else None), len(vals)


def outcome_effect(before: float | None, after: float | None, control_before: float | None,
                   control_after: float | None) -> float | None:
    """effect = (after / before) / (control_after / control_before) - 1; None when any part is 0 or missing."""
    if not before or after is None or not control_before or not control_after:
        return None
    return round((after / before) / (control_after / control_before) - 1, 4)


def outcome_verdict(effect: float | None, views_after: int | None, controls: int, rules: dict) -> str:
    threshold = rules.get("threshold_pct", 10) / 100
    if effect is None or controls < 3 or (views_after or 0) < rules.get("min_views", 200):
        return "insufficient_data"
    if effect >= threshold:
        return "helped"
    if effect <= -threshold:
        return "hurt"
    return "neutral"
