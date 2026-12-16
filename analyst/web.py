"""Web app: dashboard API + scheduler + Telegram bot in one process.

Run:  uvicorn analyst.web:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import hmac
import os
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel, Field

from analyst import ai, chat, db, jobs, metrics, notify, proposals, telegram_bot

TZ = os.environ.get("ANALYST_TZ", "Asia/Jakarta")
STATIC = Path(os.environ.get("ANALYST_STATIC", Path(__file__).resolve().parent.parent / "web" / "dist"))
COOKIE = "analyst_session"
SESSION_DAYS = 30

scheduler = AsyncIOScheduler(timezone=TZ)


def _secret() -> str:
    key = os.environ.get("APP_SECRET_KEY")
    if key:
        return key
    # Without a fixed key, login sessions are lost every time the app restarts.
    path = Path(jobs.DB_PATH).with_name(".secret_key")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(os.urandom(32).hex())
    return path.read_text().strip()


signer = URLSafeTimedSerializer(_secret(), salt="analyst-login")


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    db.connect(jobs.DB_PATH).close()  # create tables if missing
    if os.environ.get("ANALYST_SCHEDULER", "1") == "1":
        scheduler.add_job(jobs.collect, CronTrigger(hour=6, minute=0, timezone=TZ), id="collect", replace_existing=True)
        scheduler.add_job(jobs.check_alerts, CronTrigger(hour=6, minute=30, timezone=TZ), id="alerts", replace_existing=True)
        scheduler.add_job(jobs.weekly, CronTrigger(day_of_week="mon", hour=7, minute=0, timezone=TZ), id="report", replace_existing=True)
        scheduler.start()
    bot = telegram_bot.from_env()
    bot_task = asyncio.create_task(bot.run()) if bot else None
    yield
    if bot_task:
        bot_task.cancel()
    if scheduler.running:
        scheduler.shutdown(wait=False)


app = FastAPI(title="Social Analyst", lifespan=lifespan, docs_url=None, redoc_url=None)


# ---- login ---------------------------------------------------------------
def require_login(request: Request) -> None:
    if not os.environ.get("APP_PASSWORD"):
        if os.environ.get("ANALYST_DEV") == "1":
            return
        raise HTTPException(503, "APP_PASSWORD is not set on the server.")
    token = request.cookies.get(COOKIE)
    try:
        signer.loads(token or "", max_age=SESSION_DAYS * 86400)
    except BadSignature:
        raise HTTPException(401, "Not logged in.") from None


class Login(BaseModel):
    password: str


@app.post("/api/login")
def login(body: Login, request: Request, response: Response):
    expected = os.environ.get("APP_PASSWORD", "")
    if not expected or not hmac.compare_digest(body.password.encode(), expected.encode()):
        raise HTTPException(401, "Wrong password.")
    response.set_cookie(COOKIE, signer.dumps("rama"), max_age=SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=request.url.scheme == "https")
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}


auth = [Depends(require_login)]


def conn():
    c = db.connect(jobs.DB_PATH)
    try:
        yield c
    finally:
        c.close()


# ---- data ------------------------------------------------------------------
@app.get("/api/summary", dependencies=auth)
def summary(c=Depends(conn)):
    return metrics.build_summary(c, jobs.load_config())


@app.get("/api/daily", dependencies=auth)
def daily(days: int = 120, c=Depends(conn)):
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    rows = c.execute(
        "SELECT platform, date, views, watch_minutes, subs_gained, subs_lost FROM account_daily "
        "WHERE date >= ? AND views IS NOT NULL ORDER BY date", (since,)).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/posts", dependencies=auth)
def posts(c=Depends(conn)):
    out = []
    for a in c.execute("SELECT DISTINCT platform, account FROM posts").fetchall():
        for p in metrics.post_table(c, a["platform"], a["account"], dt.date.today()):
            out.append({"platform": a["platform"], **p})
    return out


@app.get("/api/reports", dependencies=auth)
def reports(c=Depends(conn)):
    return [dict(r) for r in c.execute(
        "SELECT id, created_at, period_end, cost_usd, markdown FROM reports ORDER BY id DESC LIMIT 52")]


@app.get("/api/proposals", dependencies=auth)
def list_proposals(c=Depends(conn)):
    ids = [r["id"] for r in c.execute("SELECT id FROM proposals ORDER BY id DESC LIMIT 100")]
    return [proposals.get(c, i) | {"executable": proposals.applicable(proposals.get(c, i))} for i in ids]


class Decision(BaseModel):
    approve: bool


@app.post("/api/proposals/{pid}", dependencies=auth)
def decide(pid: int, body: Decision, c=Depends(conn)):
    try:
        return proposals.decide(c, pid, body.approve)
    except KeyError:
        raise HTTPException(404, "Proposal not found.") from None


@app.get("/api/chat", dependencies=auth)
def chat_history(c=Depends(conn)):
    return chat.history(c, 100)


class Question(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


@app.post("/api/chat", dependencies=auth)
def ask(body: Question, c=Depends(conn)):
    if not ai.available():
        raise HTTPException(503, "ANTHROPIC_API_KEY is not set on the server.")
    return {"answer": chat.answer(c, jobs.load_config(), body.message, "web")}


@app.get("/api/campaigns", dependencies=auth)
def campaigns(c=Depends(conn)):
    return [dict(r) for r in c.execute("SELECT * FROM campaigns ORDER BY campaign_id")]


class Campaign(BaseModel):
    campaign_id: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=200)
    platforms: str = ""
    cpm_usd: float = Field(gt=0)
    max_payout_usd: float | None = None
    window_days: int = 30
    notes: str | None = None


@app.post("/api/campaigns", dependencies=auth)
def save_campaign(body: Campaign, c=Depends(conn)):
    db.upsert(c, "campaigns", body.model_dump())
    c.commit()
    return {"ok": True}


@app.delete("/api/campaigns/{cid}", dependencies=auth)
def delete_campaign(cid: str, c=Depends(conn)):
    c.execute("UPDATE posts SET campaign_id=NULL WHERE campaign_id=?", (cid,))
    c.execute("DELETE FROM campaigns WHERE campaign_id=?", (cid,))
    c.commit()
    return {"ok": True}


class Link(BaseModel):
    platform: str
    post_id: str
    campaign_id: str | None = None  # None = unlink from the campaign


@app.post("/api/campaigns/link", dependencies=auth)
def link_clip(body: Link, c=Depends(conn)):
    cur = c.execute("UPDATE posts SET campaign_id=? WHERE platform=? AND post_id=?",
                    (body.campaign_id, body.platform, body.post_id))
    c.commit()
    if not cur.rowcount:
        raise HTTPException(404, "Clip is not in the database yet.")
    return {"ok": True}


@app.get("/api/alerts", dependencies=auth)
def alert_log(c=Depends(conn)):
    return [dict(r) for r in c.execute("SELECT * FROM alert_log ORDER BY id DESC LIMIT 50")]


@app.get("/api/status", dependencies=auth)
def status(c=Depends(conn)):
    runs = [dict(r) for r in c.execute("SELECT * FROM job_runs ORDER BY id DESC LIMIT 20")]
    nxt = {j.id: j.next_run_time.isoformat() for j in scheduler.get_jobs()} if scheduler.running else {}
    return {
        "connections": {
            "youtube": bool(os.environ.get("YT_REFRESH_TOKEN")),
            "instagram": False,
            "facebook": False,
            "tiktok": False,
            "telegram": notify.configured(),
            "claude": ai.available(),
        },
        "running_jobs": jobs.running(),
        "next_runs": nxt,
        "job_history": runs,
        "timezone": TZ,
    }


@app.post("/api/jobs/{name}", dependencies=auth)
def run_job(name: str):
    if name not in ("collect", "alerts", "report"):
        raise HTTPException(404, "Unknown job.")
    if name == "report" and not ai.available():
        raise HTTPException(503, "ANTHROPIC_API_KEY is not set on the server.")
    return {"status": jobs.start(name)}


@app.get("/api/health")
def health():
    return {"ok": True}


# ---- web UI (React build output) -------------------------------------------
if (STATIC / "assets").exists():
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404)
    target = (STATIC / path).resolve()
    if path and target.is_file() and STATIC.resolve() in target.parents:
        return FileResponse(target)
    index = STATIC / "index.html"
    if not index.exists():
        return Response("The web UI has not been built yet. Run: cd web && npm install && npm run build",
                        media_type="text/plain")
    return FileResponse(index)
