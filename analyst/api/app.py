"""create_app(): the FastAPI app with the scheduler, the Telegram bot, and the React SPA."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from analyst import db, jobs, paths, security, settings, telegram_bot
from analyst.api import campaigns, chat, data, proposals, reports, system

log = logging.getLogger(__name__)


def _timezone() -> str:
    # Moves to the general.timezone setting in M3.6.
    return os.environ.get("ANALYST_TZ", "Asia/Jakarta")


def _start_scheduler(app: FastAPI) -> None:
    tz = app.state.timezone
    scheduler = AsyncIOScheduler(timezone=tz)
    scheduler.add_job(jobs.collect, CronTrigger(hour=6, minute=0, timezone=tz), id="collect", replace_existing=True)
    scheduler.add_job(jobs.check_alerts, CronTrigger(hour=6, minute=30, timezone=tz), id="alerts", replace_existing=True)
    scheduler.add_job(jobs.weekly, CronTrigger(day_of_week="mon", hour=7, minute=0, timezone=tz), id="report",
                      replace_existing=True)
    conn = db.connect(jobs.DB_PATH)
    try:
        paused = settings.get(conn, "schedule.paused")
    finally:
        conn.close()
    scheduler.start(paused=paused)
    app.state.scheduler = scheduler


def set_paused(app: FastAPI, paused: bool) -> None:
    """Pause or resume every schedule (tray menu). Safe to call from another thread."""
    conn = db.connect(jobs.DB_PATH)
    try:
        settings.set(conn, "schedule.paused", paused)
    finally:
        conn.close()
    scheduler = app.state.scheduler
    if scheduler and scheduler.running:
        if paused:
            scheduler.pause()
        else:
            scheduler.resume()
    log.info("Schedule %s.", "paused" if paused else "resumed")


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    db.connect(jobs.DB_PATH).close()  # run migrations before the first request
    if os.environ.get("ANALYST_SCHEDULER", "1") == "1":
        _start_scheduler(app)
    bot = telegram_bot.from_secrets()
    bot_task = asyncio.create_task(bot.run()) if bot else None
    app.state.bot_running = bot_task is not None
    yield
    if bot_task:
        bot_task.cancel()
    if app.state.scheduler and app.state.scheduler.running:
        app.state.scheduler.shutdown(wait=False)


def _mount_spa(app: FastAPI) -> None:
    static = paths.static_dir()
    if (static / "assets").exists():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        target = (static / path).resolve()
        if path and target.is_file() and static.resolve() in target.parents:
            return FileResponse(target)
        index = static / "index.html"
        if not index.exists():
            return Response("The web UI has not been built yet. Run: cd web && npm install && npm run build",
                            media_type="text/plain")
        return FileResponse(index)


def create_app(port: int | None = None, launch_token: str | None = None, dev: bool | None = None) -> FastAPI:
    """port: the port the engine listens on (the Host check needs it).
    launch_token: exchanged for the session cookie at /auth/launch."""
    app = FastAPI(title="Social Analyst", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.guard = security.Guard(port=port, launch_token=launch_token,
                                     dev=security.dev_mode() if dev is None else dev)
    app.state.scheduler = None
    app.state.bot_running = False
    app.state.timezone = _timezone()
    app.middleware("http")(security.guard_middleware)
    app.include_router(security.router)
    app.include_router(system.public)
    for module in (data, reports, proposals, chat, campaigns, system):
        app.include_router(module.router)
    _mount_spa(app)
    return app
