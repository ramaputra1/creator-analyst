"""Health, status, and manual job runs."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from analyst import __version__, ai, jobs, notify
from analyst.api.deps import Conn, auth
from analyst.collectors import youtube

router = APIRouter(prefix="/api", dependencies=auth)
public = APIRouter(prefix="/api")  # no session cookie needed


@public.get("/health")
def health(request: Request):
    scheduler = request.app.state.scheduler
    return {"ok": True, "version": __version__,
            "scheduler": bool(scheduler and scheduler.running), "bot": request.app.state.bot_running}


@router.get("/status")
def status(request: Request, c: Conn):
    scheduler = request.app.state.scheduler
    runs = [dict(r) for r in c.execute("SELECT * FROM job_runs ORDER BY id DESC LIMIT 20")]
    nxt = ({j.id: j.next_run_time.isoformat() for j in scheduler.get_jobs() if j.next_run_time}
           if scheduler and scheduler.running else {})
    return {
        "connections": {
            "youtube": youtube.connected(),
            "instagram": False,
            "facebook": False,
            "tiktok": False,
            "telegram": notify.configured(),
            "claude": ai.available(),
        },
        "running_jobs": jobs.running(),
        "next_runs": nxt,
        "job_history": runs,
        "timezone": request.app.state.timezone,
    }


@router.post("/jobs/{name}")
def run_job(name: str):
    if name not in jobs.JOBS:
        raise HTTPException(404, "Unknown job.")
    if name == "report" and not ai.available():
        raise HTTPException(503, "No Claude API key is set.")
    return {"status": jobs.start(name)}
