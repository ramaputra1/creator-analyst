"""Jobs run by the scheduler, web buttons, and Telegram commands."""

from __future__ import annotations

import datetime as dt
import logging
import threading

from analyst import (
    accounts,
    alerts,
    db,
    metrics,
    notify,
    paths,
    proposals,
    report,
    settings,
)

log = logging.getLogger(__name__)

DB_PATH = str(paths.db_path())  # `serve --db` and the tests point this somewhere else
JOBS = ("collect", "alerts", "report", "backup")
_running: set[str] = set()
_lock = threading.Lock()


def running() -> list[str]:
    with _lock:
        return sorted(_running)


def _run(name: str, fn) -> str:
    """Run one job and record the result in job_runs. The same job never runs twice at once."""
    with _lock:
        if name in _running:
            return "already running"
        _running.add(name)
    conn = db.connect(DB_PATH)
    cur = conn.execute("INSERT INTO job_runs (job, started_at) VALUES (?, ?)", (name, db.now()))
    conn.commit()
    run_id = cur.lastrowid
    try:
        detail = fn(conn) or "done"
        conn.execute("UPDATE job_runs SET finished_at=?, ok=1, detail=? WHERE id=?", (db.now(), str(detail)[:1000], run_id))
        return str(detail)
    except Exception as e:
        log.exception("Job %s failed", name)
        conn.execute("UPDATE job_runs SET finished_at=?, ok=0, detail=? WHERE id=?", (db.now(), str(e)[:1000], run_id))
        notify.send(f"Job \"{name}\" failed: {e}")
        return f"failed: {e}"
    finally:
        conn.commit()
        conn.close()
        with _lock:
            _running.discard(name)


def start(name: str) -> str:
    """Run a job on a separate thread (for web buttons, the tray, and Telegram)."""
    threading.Thread(target=FUNCTIONS[name], daemon=True).start()
    return "started"


def last_success(conn) -> dict[str, dt.datetime]:
    """When each job last finished without an error (UTC)."""
    rows = conn.execute("SELECT job, MAX(finished_at) AS t FROM job_runs WHERE ok=1 GROUP BY job").fetchall()
    return {r["job"]: dt.datetime.fromisoformat(r["t"]) for r in rows if r["t"]}


def _collect_youtube(conn) -> str:
    from analyst.collectors import youtube
    try:
        result = youtube.YouTubeCollector(conn).collect()
    except Exception as e:  # noqa: BLE001 - one platform failing must not stop the others
        needs_login = youtube.is_auth_error(e)
        accounts.failed(conn, "youtube", youtube.describe_error(e), needs_login=needs_login)
        log.warning("YouTube collect failed: %s", youtube.describe_error(e))
        return "YouTube: " + ("login expired, connect again in Settings" if needs_login else f"failed ({e})")
    accounts.connected_ok(conn, "youtube")
    return f"YouTube {result}"


def collect() -> str:
    def work(conn):
        from analyst.collectors import youtube
        done = []
        if youtube.connected():
            done.append(_collect_youtube(conn))
        # M5: Instagram, Facebook, TikTok.
        if not done:
            return "No accounts connected yet."
        if all("failed" in d or "expired" in d for d in done):
            raise RuntimeError("; ".join(done))
        return "; ".join(done)
    return _run("collect", work)


def backup() -> str:
    def work(conn):
        path = db.backup(conn, paths.backups_dir(), dt.date.today().isoformat())
        return f"Backup saved: {path.name}"
    return _run("backup", work)


def check_alerts() -> str:
    def work(conn):
        msgs = alerts.check(conn, settings.all(conn))
        for m in msgs:
            conn.execute("INSERT INTO alert_log (created_at, message) VALUES (?, ?)", (db.now(), m))
        if msgs:
            notify.send("Social media alerts\n\n" + "\n\n".join(msgs))
        return f"{len(msgs)} alert(s)"
    return _run("alerts", work)


def weekly() -> str:
    def work(conn):
        config = settings.all(conn)
        summary = metrics.build_summary(conn, config)
        if not summary["accounts"]:
            return "Database is empty, report skipped."
        res = report.write_report(conn, summary, config)
        report.save(conn, res, summary)
        text, cost = res.text, res.cost_usd
        notify.send(f"Weekly social media report\n\n{text}")
        ids, cost2 = proposals.generate(conn, summary, config)
        for pid in ids:
            notify.send_proposal(proposals.get(conn, pid))
        return f"report + {len(ids)} proposal(s), cost US${cost + cost2:.3f}"
    return _run("report", work)


FUNCTIONS = {"collect": collect, "alerts": check_alerts, "report": weekly, "backup": backup}
