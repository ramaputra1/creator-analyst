"""Outcome tracker (BLUEPRINT section 9.4): did an applied change help, compared with similar posts?

The numbers come from `metrics.py`; this module only decides when to measure and stores the results.
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3

from analyst import metrics

CHECK_DAYS = (7, 14)
WINDOW = 7
NOTE = "Directional evidence, not proof: small channels vary a lot from day to day."


def _iso(t: dt.datetime) -> str:
    return t.isoformat(timespec="seconds")


def record_baseline(conn: sqlite3.Connection, pid: int, now: dt.datetime) -> dict | None:
    """Store the 7 days before the change and a control group. Called by proposals.decide() after executing."""
    p = conn.execute("SELECT platform, post_id FROM proposals WHERE id=?", (pid,)).fetchone()
    if not p or not p["post_id"]:
        return None
    day = now.date()
    start = day - dt.timedelta(days=WINDOW)
    post = conn.execute("SELECT published_at FROM posts WHERE platform=? AND post_id=?",
                        (p["platform"], p["post_id"])).fetchone()
    controls = [c for c in metrics.control_candidates(conn, p["platform"], p["post_id"], day) if c != p["post_id"]]
    control_before, n = metrics.control_median(conn, p["platform"], controls, start, day)
    baseline = {
        "date": day.isoformat(),
        "age_days": (day - dt.date.fromisoformat(post["published_at"][:10])).days if post and post["published_at"] else None,
        "before": metrics.window_metrics(conn, p["platform"], p["post_id"], start, day),
        "controls": controls,
        "control_before": control_before,
        "control_count": n,
    }
    conn.execute(
        "INSERT INTO proposal_outcomes (proposal_id, applied_at, baseline, check_7, check_14, verdict, verdict_note, "
        "updated_at) VALUES (?, ?, ?, NULL, NULL, NULL, NULL, ?) ON CONFLICT(proposal_id) DO UPDATE SET "
        "applied_at=excluded.applied_at, baseline=excluded.baseline, check_7=NULL, check_14=NULL, verdict=NULL, "
        "verdict_note=NULL, updated_at=excluded.updated_at",
        (pid, _iso(now), json.dumps(baseline), _iso(now)))
    return baseline


def _check(conn: sqlite3.Connection, platform: str, post_id: str, baseline: dict, applied: dt.date, days: int,
           rules: dict) -> dict:
    end = applied + dt.timedelta(days=days)
    start = end - dt.timedelta(days=WINDOW)
    after = metrics.window_metrics(conn, platform, post_id, start, end)
    control_after, n = metrics.control_median(conn, platform, baseline["controls"], start, end)
    before = (baseline.get("before") or {}).get("views")
    views_after = after["views"] if after else None
    effect = metrics.outcome_effect(before, views_after, baseline.get("control_before"), control_after)
    controls = min(n, baseline.get("control_count") or 0)
    verdict = metrics.outcome_verdict(effect, views_after, controls, rules)
    return {"day": days, "window": [start.isoformat(), end.isoformat()], "after": after,
            "control_after": control_after, "control_count": controls, "effect": effect, "verdict": verdict}


def _note(check: dict, rules: dict) -> str:
    if check["verdict"] != "insufficient_data":
        return f"Day {check['day']}: {check['effect']:+.0%} views compared with {check['control_count']} similar videos."
    if check["control_count"] < 3:
        return f"Day {check['day']}: fewer than 3 similar videos to compare with."
    if check["after"] is None or check["effect"] is None:
        return f"Day {check['day']}: views data is missing for this period."
    return f"Day {check['day']}: fewer than {rules.get('min_views', 200)} views in 7 days, too few to judge."


def check_due(conn: sqlite3.Connection, rules: dict, now: dt.datetime | None = None) -> int:
    """Run the day-7 and day-14 checks that are due. A check waits one extra day for the data to arrive.
    Reverted changes are no longer measured."""
    today = (now or dt.datetime.now(dt.UTC)).date()
    done = 0
    rows = conn.execute(
        "SELECT o.*, p.platform, p.post_id FROM proposal_outcomes o JOIN proposals p ON p.id = o.proposal_id "
        "WHERE p.status='executed' AND (o.check_7 IS NULL OR o.check_14 IS NULL)").fetchall()
    for r in rows:
        baseline = json.loads(r["baseline"])
        applied = dt.date.fromisoformat(r["applied_at"][:10])
        for days in CHECK_DAYS:
            column = f"check_{days}"
            if r[column] is not None or today < applied + dt.timedelta(days=days + 1):
                continue
            check = _check(conn, r["platform"], r["post_id"], baseline, applied, days, rules)
            conn.execute(f"UPDATE proposal_outcomes SET {column}=?, verdict=?, verdict_note=?, updated_at=? "
                         "WHERE proposal_id=?",
                         (json.dumps(check), check["verdict"], _note(check, rules), today.isoformat(),
                          r["proposal_id"]))
            done += 1
    conn.commit()
    return done


def list_all(conn: sqlite3.Connection, limit: int = 100) -> list[dict]:
    out = []
    for r in conn.execute(
            "SELECT o.*, p.platform, p.post_id, p.kind, p.current_value, p.proposed_value, p.status, "
            "x.title AS post_title, x.url AS post_url FROM proposal_outcomes o "
            "JOIN proposals p ON p.id = o.proposal_id "
            "LEFT JOIN posts x ON x.platform = p.platform AND x.post_id = p.post_id "
            "ORDER BY o.applied_at DESC LIMIT ?", (limit,)):
        d = dict(r)
        for key in ("baseline", "check_7", "check_14"):
            d[key] = json.loads(d[key]) if d[key] else None
        out.append(d)
    return out


def history_block(conn: sqlite3.Connection, limit: int = 10) -> str:
    """The last outcomes with a verdict, for the report and proposal prompts (BLUEPRINT 8.4)."""
    lines = []
    for o in list_all(conn, 50):
        if not o["verdict"]:
            continue
        what = f"{o['kind']} change on \"{o['post_title'] or o['post_id']}\""
        if o["kind"] in ("title", "description", "tags"):
            what += f" from \"{(o['current_value'] or '')[:80]}\" to \"{o['proposed_value'][:80]}\""
        lines.append(f"- {o['applied_at'][:10]}: {what}. Verdict: {o['verdict']}. {o['verdict_note'] or ''}".strip())
        if len(lines) >= limit:
            break
    if not lines:
        return "Outcomes of earlier changes: none measured yet."
    return "Outcomes of earlier changes (" + NOTE.lower().rstrip(".") + "):\n" + "\n".join(lines)
