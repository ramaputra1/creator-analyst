"""Health, status, manual job runs, backup, and opening the data or log folder."""

from __future__ import annotations

import datetime as dt
import subprocess
import sys
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from analyst import __version__, jobs, metrics, notify, paths, schedule, settings
from analyst.ai import registry
from analyst.api.deps import Conn, auth
from analyst.collectors import youtube

router = APIRouter(prefix="/api", dependencies=auth)
public = APIRouter(prefix="/api")  # no session cookie needed


@public.get("/health")
def health(request: Request):
    sched = request.app.state.schedule
    return {"ok": True, "version": __version__, "scheduler": bool(sched and sched.running),
            "bot": request.app.state.bot.running}


@router.get("/status")
def status(request: Request, c: Conn):
    sched = request.app.state.schedule
    runs = [dict(r) for r in c.execute("SELECT * FROM job_runs ORDER BY id DESC LIMIT 20")]
    return {
        "connections": {
            "youtube": youtube.connected(),
            "instagram": False,
            "facebook": False,
            "tiktok": False,
            "telegram": notify.configured(),
            "ai": registry.available(c),
        },
        "running_jobs": jobs.running(),
        "next_runs": sched.next_runs() if sched else {},
        "job_history": runs,
        "timezone": sched.tz if sched else schedule.timezone_name(settings.all(c)),
        "paused": settings.get(c, "schedule.paused"),
        "version": __version__,
        "ai_cost_month": metrics.ai_cost_month(c, dt.date.today()),
    }


@router.post("/jobs/{name}")
def run_job(name: str, c: Conn):
    if name not in jobs.JOBS:
        raise HTTPException(404, "Unknown job.")
    if name == "report" and not registry.available(c):
        raise HTTPException(503, registry.not_ready_message(c))
    return {"status": jobs.start(name)}


@router.post("/system/backup")
def backup_now():
    return {"status": jobs.start("backup")}


class Folder(BaseModel):
    which: Literal["data", "logs"]


@router.post("/system/open-folder")
def open_folder(body: Folder):
    """Open the data or log folder in Finder / Explorer. The engine runs on Rama's own machine."""
    folder = paths.data_dir() if body.which == "data" else paths.logs_dir()
    folder.mkdir(parents=True, exist_ok=True)
    opener = {"darwin": ["open"], "win32": ["explorer"]}.get(sys.platform, ["xdg-open"])
    subprocess.Popen([*opener, str(folder)])
    return {"ok": True, "path": str(folder)}
