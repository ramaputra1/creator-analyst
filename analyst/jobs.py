"""Jobs run by the scheduler, web buttons, and Telegram commands."""

from __future__ import annotations

import logging
import threading

from analyst import alerts, db, metrics, notify, paths, proposals, report, settings

log = logging.getLogger(__name__)

DB_PATH = str(paths.db_path())  # `serve --db` and the tests point this somewhere else
JOBS = ("collect", "alerts", "report")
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
    """Run a job on a separate thread (for web buttons and Telegram)."""
    fn = {"collect": collect, "alerts": check_alerts, "report": weekly}[name]
    threading.Thread(target=fn, daemon=True).start()
    return "started"


def collect() -> str:
    def work(conn):
        done = []
        from analyst.collectors import youtube
        if youtube.connected():
            done.append(f"YouTube {youtube.YouTubeCollector(conn).collect()}")
        # Next phase: Instagram, Facebook, TikTok.
        return "; ".join(done) or "No accounts connected yet."
    return _run("collect", work)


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
        text, cost = report.write_report(summary, config)
        report.save(conn, text, cost, summary)
        notify.send(f"Weekly social media report\n\n{text}")
        ids, cost2 = proposals.generate(conn, summary, config)
        for pid in ids:
            notify.send_proposal(proposals.get(conn, pid))
        return f"report + {len(ids)} proposal(s), cost US${cost + cost2:.3f}"
    return _run("report", work)
