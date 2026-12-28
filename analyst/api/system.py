"""Health, status, manual job runs, backup, opening the data or log folder, and opening help links."""

from __future__ import annotations

import datetime as dt
import subprocess
import sys
import webbrowser
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from analyst import __version__, jobs, metrics, notify, paths, schedule, settings
from analyst.ai import registry
from analyst.api.deps import Conn, auth
from analyst.collectors import youtube
from analyst.oauth import google_cloud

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


# Sites the setup guides and post links point to. The page cannot make the engine open any other site.
LINK_DOMAINS = ("google.com", "youtube.com", "youtu.be", "facebook.com", "instagram.com", "tiktok.com",
                "telegram.org", "t.me", "whop.com")


class Link(BaseModel):
    url: str = Field(max_length=2000)


def link_allowed(url: str) -> bool:
    """https only, no user:password part, and a host on LINK_DOMAINS or the cloud web page's host."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    if parts.scheme != "https" or not host or "@" in parts.netloc:
        return False
    if any(host == d or host.endswith("." + d) for d in LINK_DOMAINS):
        return True
    client = google_cloud.client()
    web = urlsplit(client.web_url).hostname if client and client.web_url else None
    return bool(web) and host == web.lower()


@router.post("/system/open-link")
def open_link(body: Link):
    """Open a link in the default browser: the desktop window does not open new windows itself."""
    if not link_allowed(body.url):
        raise HTTPException(400, "The app only opens links to the platforms and help pages it knows.")
    return {"opened": webbrowser.open(body.url)}
