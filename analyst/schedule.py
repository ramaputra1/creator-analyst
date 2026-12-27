"""Scheduled jobs from settings, catch-up after start, and pause (BLUEPRINT section 10).

One Schedule runs per engine process; `ACTIVE` points at it so the tray (stdin) and Telegram can
pause or resume it. Time-dependent functions take `now` so they can be tested.
"""

from __future__ import annotations

import datetime as dt
import logging
import threading

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from analyst import db, jobs, settings
from analyst.ai import registry
from analyst.cloud.sync import INTERVAL_MINUTES as CLOUD_MINUTES

log = logging.getLogger(__name__)

JOB_DEFAULTS = {"coalesce": True, "misfire_grace_time": 6 * 3600, "max_instances": 1}
BACKUP_TIME = "05:00"
REFRESH_TIME = "05:30"
OUTCOMES_TIME = "07:30"
CATCH_UP_DELAY_SECONDS = 60
COLLECT_MAX_AGE = dt.timedelta(hours=20)
LOOKBACK = dt.timedelta(days=8)

ACTIVE: Schedule | None = None


def timezone_name(cfg: dict) -> str:
    """general.timezone, where "auto" is the laptop's own zone (tzlocal)."""
    name = cfg.get("general.timezone", "auto")
    if name != "auto":
        return name
    try:
        import tzlocal
        return tzlocal.get_localzone_name() or "UTC"
    except Exception:  # noqa: BLE001 - an odd OS setup must not stop the engine
        log.warning("Could not read the OS time zone, using UTC.")
        return "UTC"


def _hm(value: str) -> tuple[int, int]:
    hour, minute = value.split(":")
    return int(hour), int(minute)


def triggers(cfg: dict, tz: str) -> dict[str, CronTrigger]:
    weekly = cfg["schedule.weekly"]
    out = {}
    for job, value in (("backup", BACKUP_TIME), ("refresh_tokens", REFRESH_TIME), ("outcomes", OUTCOMES_TIME),
                       ("collect", cfg["schedule.collect"]),
                       ("alerts", cfg["schedule.alerts"])):
        hour, minute = _hm(value)
        out[job] = CronTrigger(hour=hour, minute=minute, timezone=tz)
    hour, minute = _hm(weekly["time"])
    out["report"] = CronTrigger(day_of_week=weekly["day"], hour=hour, minute=minute, timezone=tz)
    return out


def last_fire_time(trigger: CronTrigger, now: dt.datetime) -> dt.datetime | None:
    """The most recent time the trigger fired at or before `now` (within the last 8 days)."""
    last = None
    t = trigger.get_next_fire_time(None, now - LOOKBACK)
    while t is not None and t <= now:
        last = t
        t = trigger.get_next_fire_time(t, t + dt.timedelta(seconds=1))
    return last


def due_jobs(last_success: dict[str, dt.datetime], now: dt.datetime, cfg: dict, tz: str,
             ai_ready: bool) -> list[str]:
    """Jobs to run once after start: collect when older than 20 hours, report when its last
    scheduled time passed without a successful run. Nothing while the schedule is paused."""
    if cfg["schedule.paused"]:
        return []
    due = []
    collected = last_success.get("collect")
    if collected is None or now - collected > COLLECT_MAX_AGE:
        due.append("collect")
    scheduled = last_fire_time(triggers(cfg, tz)["report"], now)
    reported = last_success.get("report")
    if ai_ready and scheduled is not None and (reported is None or reported < scheduled):
        due.append("report")
    return due


class Schedule:
    def __init__(self) -> None:
        self.scheduler: AsyncIOScheduler | None = None
        self.tz = "UTC"
        self._catch_up_timer: threading.Timer | None = None

    def _config(self) -> dict:
        conn = db.connect(jobs.DB_PATH)
        try:
            return settings.all(conn)
        finally:
            conn.close()

    def _register(self, cfg: dict) -> None:
        self.tz = timezone_name(cfg)
        for job, trigger in triggers(cfg, self.tz).items():
            self.scheduler.add_job(jobs.FUNCTIONS[job], trigger, id=job, replace_existing=True)
        # Cloud history (BLUEPRINT 24.5): returns at once while it is off. It also runs right away, so a
        # computer that was off during a move learns it before the catch-up jobs (BLUEPRINT 25.3).
        self.scheduler.add_job(jobs.cloud_sync, IntervalTrigger(minutes=CLOUD_MINUTES), id="cloud",
                               replace_existing=True, next_run_time=dt.datetime.now(dt.UTC))

    def start(self, catch_up: bool = True) -> None:
        cfg = self._config()
        self.scheduler = AsyncIOScheduler(timezone=timezone_name(cfg), job_defaults=JOB_DEFAULTS)
        self._register(cfg)
        self.scheduler.start(paused=cfg["schedule.paused"])
        log.info("Schedule started (%s)%s.", self.tz, ", paused" if cfg["schedule.paused"] else "")
        if cfg["schedule.collect_on_open"] and not cfg["schedule.paused"]:
            jobs.start("collect")
        if catch_up:
            self._catch_up_timer = threading.Timer(CATCH_UP_DELAY_SECONDS, self.catch_up)
            self._catch_up_timer.daemon = True
            self._catch_up_timer.start()

    def reload(self) -> None:
        """Re-register the jobs after the schedule or time zone settings changed."""
        if self.scheduler and self.scheduler.running:
            self._register(self._config())
            log.info("Schedule reloaded (%s).", self.tz)

    @property
    def running(self) -> bool:
        return bool(self.scheduler and self.scheduler.running)

    def next_runs(self) -> dict[str, str]:
        if not self.running:
            return {}
        return {j.id: j.next_run_time.isoformat() for j in self.scheduler.get_jobs() if j.next_run_time}

    def pause(self, paused: bool) -> None:
        if self.running:
            if paused:
                self.scheduler.pause()
            else:
                self.scheduler.resume()

    def catch_up(self, now: dt.datetime | None = None) -> list[str]:
        now = now or dt.datetime.now(dt.UTC)
        conn = db.connect(jobs.DB_PATH)
        try:
            due = due_jobs(jobs.last_success(conn), now, settings.all(conn), self.tz, registry.available(conn))
        finally:
            conn.close()
        for job in due:
            log.info("Catch-up: running %s.", job)
            jobs.FUNCTIONS[job]()
        return due

    def shutdown(self) -> None:
        if self._catch_up_timer:
            self._catch_up_timer.cancel()
        if self.running:
            self.scheduler.shutdown(wait=False)


def set_paused(paused: bool) -> None:
    """Pause or resume every schedule (tray, Telegram, Settings). The choice survives a restart."""
    conn = db.connect(jobs.DB_PATH)
    try:
        settings.set(conn, "schedule.paused", paused)
    finally:
        conn.close()
    if ACTIVE:
        ACTIVE.pause(paused)
    log.info("Schedule %s.", "paused" if paused else "resumed")
