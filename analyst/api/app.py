"""create_app(): the FastAPI app with the scheduler, the Telegram bot, and the React SPA."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from analyst import db, jobs, paths, schedule, security, telegram_bot
from analyst.api import ai as ai_api
from analyst.api import (
    campaigns,
    chat,
    cloud,
    connections,
    data,
    oauth,
    proposals,
    reports,
    system,
)
from analyst.api import imports as imports_api
from analyst.api import settings as settings_api

log = logging.getLogger(__name__)


class BotRunner:
    """The Telegram bot task. Restarted when the bot token changes. Call from the event loop."""

    def __init__(self) -> None:
        self.task: asyncio.Task | None = None
        self.bot: telegram_bot.Bot | None = None

    def start(self) -> None:
        self.stop()
        self.bot = telegram_bot.from_secrets()
        if self.bot:
            self.task = asyncio.get_running_loop().create_task(self.bot.run())

    def stop(self) -> None:
        if self.task:
            self.task.cancel()
        self.task, self.bot = None, None

    @property
    def running(self) -> bool:
        return bool(self.task and not self.task.done())


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    db.connect(jobs.DB_PATH).close()  # run migrations before the first request
    if os.environ.get("ANALYST_SCHEDULER", "1") == "1":
        app.state.schedule = schedule.Schedule()
        app.state.schedule.start()
        schedule.ACTIVE = app.state.schedule
    app.state.bot.start()
    yield
    app.state.bot.stop()
    if app.state.schedule:
        app.state.schedule.shutdown()
        if schedule.ACTIVE is app.state.schedule:
            schedule.ACTIVE = None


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
    app.state.schedule = None
    app.state.bot = BotRunner()
    app.middleware("http")(security.guard_middleware)
    app.include_router(security.router)
    app.include_router(system.public)
    app.include_router(oauth.router)
    for module in (data, reports, proposals, chat, campaigns, system, settings_api, connections, ai_api,
                   imports_api, cloud):
        app.include_router(module.router)
    _mount_spa(app)
    return app
