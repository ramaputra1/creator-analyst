"""Cloud history: status, consent + sign-in, sync now, turn off, delete, and moving between computers
(BLUEPRINT sections 7, 24, and 25)."""

from __future__ import annotations

import threading
import webbrowser
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from analyst import jobs, schedule, settings
from analyst.api.deps import Conn, auth
from analyst.cloud import home, restore, sync
from analyst.cloud.drive import DriveError
from analyst.oauth import google_cloud

router = APIRouter(prefix="/api", dependencies=auth)

DeviceName = Annotated[str, Field(min_length=1, max_length=60)]


@router.get("/cloud")
def cloud_status(c: Conn):
    return sync.status(c)


def _name(c, name: str | None) -> str | None:
    name = (name or "").strip() or None
    if not name and not settings.get(c, "device.name"):
        raise HTTPException(400, "Give this computer a name first.")
    return name


class Start(BaseModel):
    consent: Literal[True]  # the user pressed "Yes, use my Google Drive" under the notice (24.2)
    device_name: DeviceName | None = None


@router.post("/cloud/start")
def cloud_start(body: Start, request: Request, c: Conn):
    if google_cloud.client() is None:
        raise HTTPException(400, "Cloud history is not available in this build of Social Analyst.")
    sync.record_consent(c, device_name=_name(c, body.device_name))
    port = request.app.state.guard.port or request.url.port
    url = google_cloud.start(port)
    return {"auth_url": url, "opened": webbrowser.open(url)}


@router.post("/cloud/consent")
def cloud_consent(body: Start, c: Conn):
    """Agree to a newer notice without signing in again (BLUEPRINT 24.2)."""
    sync.record_consent(c, device_name=_name(c, body.device_name))
    threading.Thread(target=jobs.cloud_sync, daemon=True).start()
    return sync.status(c)


class Device(BaseModel):
    name: DeviceName


@router.post("/cloud/device")
def cloud_device(body: Device, c: Conn):
    if not body.name.strip():
        raise HTTPException(400, "The name cannot be empty.")
    sync.rename(c, body.name)
    threading.Thread(target=jobs.cloud_sync, daemon=True).start()  # home.json follows
    return sync.status(c)


@router.post("/cloud/sync")
def cloud_sync_now(c: Conn):
    if not sync.active(c):
        raise HTTPException(400, "Cloud history is off.")
    return {"detail": sync.sync(c), **sync.status(c)}


class Move(BaseModel):
    confirm: Literal[True]
    start_empty: bool = False


@router.post("/cloud/move")
def cloud_move(body: Move, c: Conn):
    """Move Social Analyst to this computer (BLUEPRINT 25.5)."""
    try:
        result = sync.move_here(c, start_empty=body.start_empty)
    except restore.NoCopy as e:
        raise HTTPException(409, str(e)) from None
    except restore.MoveError as e:
        raise HTTPException(400, str(e)) from None
    except google_cloud.NeedsLogin as e:
        raise HTTPException(400, str(e)) from None
    except (DriveError, google_cloud.LoginError) as e:
        raise HTTPException(502, f"Nothing was moved: {e}") from None
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Could not reach Google ({type(e).__name__}). Nothing was moved.") from None
    if schedule.ACTIVE:  # the copied settings may have another schedule or time zone
        schedule.ACTIVE.reload()
        schedule.ACTIVE.pause(settings.get(c, "schedule.paused"))
    return {**result, **sync.status(c)}


class Confirm(BaseModel):
    confirm: Literal[True]


@router.post("/cloud/unpause")
def cloud_unpause(body: Confirm, c: Conn):
    home.unpause(c)
    return sync.status(c)


@router.post("/cloud/off")
def cloud_off(c: Conn):
    sync.turn_off(c)
    return sync.status(c)


@router.post("/cloud/delete")
def cloud_delete(body: Confirm, c: Conn):
    try:
        deleted = sync.delete_all(c)
    except (google_cloud.NeedsLogin, home.Paused) as e:
        raise HTTPException(400, str(e)) from None
    except (DriveError, google_cloud.LoginError) as e:
        raise HTTPException(502, f"Nothing was turned off: {e}") from None
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Could not reach Google ({type(e).__name__}). Nothing was turned off.") from None
    return {"deleted": deleted, **sync.status(c)}
