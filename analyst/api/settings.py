"""Non-secret settings (BLUEPRINT section 5.4)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from analyst import settings
from analyst.api.deps import Conn, auth

router = APIRouter(prefix="/api", dependencies=auth)

RELOAD_KEYS = ("general.timezone", "schedule.collect", "schedule.alerts", "schedule.weekly")


@router.get("/settings")
def get_settings(c: Conn):
    return settings.all(c)


@router.put("/settings")
def put_settings(body: dict[str, Any], request: Request, c: Conn):
    """Save one or more settings. Everything is validated first; nothing is saved if one value is wrong."""
    if refused := sorted(key for key in body if key in settings.INTERNAL):
        raise HTTPException(400, f"{refused[0]} is changed in Settings > Cloud history, not here.")
    try:
        clean = {key: settings.validate(key, value) for key, value in body.items()}
    except (KeyError, ValueError) as e:
        raise HTTPException(400, str(e).strip("'")) from None
    for key, value in clean.items():
        if key == "schedule.paused":
            from analyst import schedule
            schedule.set_paused(value)
        else:
            settings.set(c, key, value)
    sched = request.app.state.schedule
    if sched and any(key in RELOAD_KEYS for key in clean):
        sched.reload()
    return settings.all(c)
