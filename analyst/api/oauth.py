"""OAuth callbacks. Reached by the system browser, so no session cookie; `state` is the check."""

from __future__ import annotations

import html
import threading

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from analyst import db, jobs
from analyst.cloud import sync as cloud_sync
from analyst.oauth import google, google_cloud
from analyst.oauth import tiktok as tiktok_login

router = APIRouter()

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Social Analyst</title>
<style>body{{font:16px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;display:flex;min-height:90vh;
align-items:center;justify-content:center;color:#111}}main{{max-width:28rem;text-align:center}}</style></head>
<body><main><h1>{title}</h1><p>{message}</p></main></body></html>"""


def _page(title: str, message: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(PAGE.format(title=html.escape(title), message=html.escape(message)), status_code=status)


@router.get(google.CALLBACK_PATH, include_in_schema=False)
def google_callback(state: str = "", code: str | None = None, error: str | None = None):
    conn = db.connect(jobs.DB_PATH)
    try:
        channel = google.finish(conn, state, code, error)
    except google.LoginError as e:
        return _page("YouTube not connected", str(e), 400)
    finally:
        conn.close()
    return _page("YouTube connected", f"Channel: {channel}. You can close this tab and go back to Social Analyst.")


@router.get(google_cloud.CALLBACK_PATH, include_in_schema=False)
def google_cloud_callback(state: str = "", code: str | None = None, error: str | None = None):
    conn = db.connect(jobs.DB_PATH)
    try:
        account = cloud_sync.finish_sign_in(conn, state, code, error)
    except google_cloud.LoginError as e:
        return _page("Cloud history not turned on", str(e), 400)
    finally:
        conn.close()
    threading.Thread(target=jobs.cloud_sync, daemon=True).start()  # the first upload
    return _page("Cloud history is on", f"Signed in as {account}. You can close this tab and go back to "
                 "Social Analyst.")


@router.get(tiktok_login.CALLBACK_PATH, include_in_schema=False)
def tiktok_callback(state: str = "", code: str | None = None, error: str | None = None):
    conn = db.connect(jobs.DB_PATH)
    try:
        name = tiktok_login.finish(conn, state, code, error)
    except tiktok_login.LoginError as e:
        return _page("TikTok not connected", str(e), 400)
    finally:
        conn.close()
    return _page("TikTok connected", f"Account: {name}. You can close this tab and go back to Social Analyst.")
