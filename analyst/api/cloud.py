"""Cloud history: status, consent + sign-in, sync now, turn off, delete (BLUEPRINT sections 7 and 24)."""

from __future__ import annotations

import webbrowser
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from analyst.api.deps import Conn, auth
from analyst.cloud import sync
from analyst.cloud.drive import DriveError
from analyst.oauth import google_cloud

router = APIRouter(prefix="/api", dependencies=auth)


@router.get("/cloud")
def cloud_status(c: Conn):
    return sync.status(c)


class Start(BaseModel):
    consent: Literal[True]  # the user pressed "Yes, use my Google Drive" under the notice (24.2)


@router.post("/cloud/start")
def cloud_start(body: Start, request: Request, c: Conn):
    if google_cloud.client() is None:
        raise HTTPException(400, "Cloud history is not available in this build of Social Analyst.")
    sync.record_consent(c)
    port = request.app.state.guard.port or request.url.port
    url = google_cloud.start(port)
    return {"auth_url": url, "opened": webbrowser.open(url)}


@router.post("/cloud/sync")
def cloud_sync_now(c: Conn):
    if not sync.active(c):
        raise HTTPException(400, "Cloud history is off.")
    return {"detail": sync.sync(c), **sync.status(c)}


@router.post("/cloud/off")
def cloud_off(c: Conn):
    sync.turn_off(c)
    return sync.status(c)


class Delete(BaseModel):
    confirm: Literal[True]


@router.post("/cloud/delete")
def cloud_delete(body: Delete, c: Conn):
    try:
        deleted = sync.delete_all(c)
    except google_cloud.NeedsLogin as e:
        raise HTTPException(400, str(e)) from None
    except (DriveError, google_cloud.LoginError) as e:
        raise HTTPException(502, f"Nothing was turned off: {e}") from None
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Could not reach Google ({type(e).__name__}). Nothing was turned off.") from None
    return {"deleted": deleted, **sync.status(c)}
