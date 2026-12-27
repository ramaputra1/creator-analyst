"""Which computer runs Social Analyst: the home (BLUEPRINT 25.1-25.3).

With cloud history on, one computer is the home and `home.json` in the Drive app folder names it. Every
other computer signed in to the same Google account is away: its jobs, decide()/revert(), and Telegram
bot pause (AGENTS.md hard rule 15), so two computers never change the same accounts.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import socket
import sqlite3
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from analyst import notify, settings
from analyst.actions.base import ActionError
from analyst.cloud import export
from analyst.cloud.drive import Drive, File

log = logging.getLogger(__name__)

CHECK_EVERY = dt.timedelta(minutes=5)
MAX_HOME_BYTES = 4096
HOME_MIME = "application/json"


class Paused(ActionError):
    """This computer is away: another one runs Social Analyst."""


class HomeFile(BaseModel):
    model_config = ConfigDict(extra="ignore")
    format: Literal[1]
    device_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    device_name: str = Field(min_length=1, max_length=60)
    since: str = Field(min_length=10, max_length=40)


def _iso(t: dt.datetime) -> str:
    return t.isoformat(timespec="seconds")


def device_id(conn: sqlite3.Connection) -> str:
    """This computer's random id, made on first use. It never leaves this computer's settings
    except inside home.json."""
    did = settings.get(conn, "device.id")
    if not did:
        did = uuid.uuid4().hex
        settings.set(conn, "device.id", did)
    return did


def suggested_name() -> str:
    """The computer's own name as a starting point for the name field ("Ramas-MacBook-Pro.local" ->
    "Ramas MacBook Pro")."""
    try:
        host = socket.gethostname()
    except OSError:
        host = ""
    name = re.sub(r"[-_]+", " ", host.split(".")[0]).strip()
    return name[:60] or "This computer"


def away(conn: sqlite3.Connection) -> dict | None:
    return settings.get(conn, "device.away")


def paused_message(info: dict) -> str:
    return (f"Paused: Social Analyst runs on {info['device_name']}. To use it on this computer, open "
            "Settings > Cloud history and choose Move here.")


def _newest(files: list[File], name: str) -> list[File]:
    return sorted((f for f in files if f.name == name), key=lambda f: f.modified, reverse=True)


def read(drive: Drive, files: list[File]) -> dict | None:
    """The newest home.json, or None when there is none or it is not valid."""
    copies = _newest(files, export.HOME)
    if not copies:
        return None
    if copies[0].size > MAX_HOME_BYTES:
        log.warning("Cloud history: home.json is too large and was ignored.")
        return None
    try:
        return HomeFile.model_validate_json(drive.download(copies[0].id)).model_dump()
    except ValidationError:
        log.warning("Cloud history: home.json is not valid and was ignored.")
        return None


def write(conn: sqlite3.Connection, drive: Drive, files: list[File], since: str) -> dict:
    """Name this computer as the home: a new home.json first, then the old copies are deleted."""
    name = settings.get(conn, "device.name")
    if not name:
        raise ValueError("Name this computer first.")
    did = device_id(conn)
    drive.create(export.HOME, export.home_file(did, name, since), HOME_MIME)
    for old in _newest(files, export.HOME):
        drive.delete(old.id)
    return {"device_id": did, "device_name": name, "since": since}


def check(conn: sqlite3.Connection, drive: Drive, files: list[File], state: dict, now: dt.datetime) -> str:
    """Read home.json and settle this computer's role (BLUEPRINT 25.2). Returns "home", "away", or
    "needs_name". Updates `state` (cloud.state) and the device.away setting."""
    me = device_id(conn)
    before = state.get("home") or {}
    home = read(drive, files)
    state["home_checked_at"] = _iso(now)
    if home and home["device_id"] != me:
        snapshots = _newest(files, export.SNAPSHOT)
        state["home"] = {"device_id": home["device_id"], "device_name": home["device_name"], "since": home["since"],
                         "last_active": snapshots[0].modified if snapshots else None}
        _set_away(conn, home, was_home=before.get("device_id") == me)
        return "away"
    name = settings.get(conn, "device.name")
    if not name:
        return "needs_name"
    if home is None:
        home = write(conn, drive, files, _iso(now))
        log.info("Cloud history: %s is now the home computer.", name)
    elif home["device_name"] != name:  # renamed here
        home = write(conn, drive, files, home["since"])
    state["home"] = {"device_id": me, "device_name": name, "since": home["since"], "last_active": _iso(now)}
    if away(conn):
        settings.set(conn, "device.away", None)
    return "home"


def _set_away(conn: sqlite3.Connection, home: dict, was_home: bool) -> None:
    current = away(conn)
    if current and current["device_name"] == home["device_name"] and current["since"] == home["since"]:
        return
    was_home = was_home or bool(current and current.get("was_home"))
    settings.set(conn, "device.away", {"device_name": home["device_name"], "since": home["since"],
                                       "was_home": was_home})
    here = settings.get(conn, "device.name") or "This computer"
    log.warning("Cloud history: Social Analyst runs on %s. This computer is paused.", home["device_name"])
    if was_home:
        notify.send(f"Social Analyst moved to {home['device_name']} on {home['since'][:10]}. {here} is paused. "
                    f"To use it there again, open Social Analyst on {here} and choose Move here.")


def ensure_here(conn: sqlite3.Connection, now: dt.datetime | None = None) -> None:
    """Raise Paused when another computer is the home. When cloud history is on and the last check is
    older than 5 minutes, read home.json first (BLUEPRINT 25.3)."""
    from analyst.cloud import sync

    info = away(conn)
    if not info and sync.active(conn):
        now = now or dt.datetime.now(dt.UTC)
        checked = settings.get(conn, "cloud.state").get("home_checked_at")
        if not checked or now - dt.datetime.fromisoformat(checked) >= CHECK_EVERY:
            sync.check_home(conn, now=now)
            info = away(conn)
    if info:
        raise Paused(paused_message(info))


def paused_reason(conn: sqlite3.Connection) -> str | None:
    """For jobs: the reason to skip, or None to run."""
    try:
        ensure_here(conn)
    except Paused as e:
        return str(e)
    return None


def unpause(conn: sqlite3.Connection) -> None:
    """Let an away computer run again without moving (BLUEPRINT 25.2). The user confirmed that Social
    Analyst no longer runs on the other computer."""
    settings.set(conn, "device.away", None)
    settings.set(conn, "cloud.enabled", False)
    log.warning("This computer was unpaused by the user; cloud history is off here.")
