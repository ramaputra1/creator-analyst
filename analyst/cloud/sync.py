"""The cloud history job, sign-in, turn off, and delete (BLUEPRINT 24.3, 24.5, 24.6, 25.2).

Decisions from the web page reach an account only through proposals.decide() (AGENTS.md hard rule 1),
so every safeguard there still applies. Time-dependent functions take `now` for the tests.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import sqlite3
import threading
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from analyst import notify, proposals, settings
from analyst.actions.base import ActionError
from analyst.cloud import export, home
from analyst.cloud.drive import Drive, DriveError, DriveFull, File, Unauthorized
from analyst.oauth import google_cloud

log = logging.getLogger(__name__)

INTERVAL_MINUTES = 5
CONSENT_VERSION = 2  # 2 added the data copy (BLUEPRINT 24.2, 25.4)
DATA_EVERY = dt.timedelta(hours=1)
FULL_RETRY = dt.timedelta(hours=6)
DECISION_PREFIX = "decision-"
MAX_DECISIONS = 50
MAX_DECISION_BYTES = 4096
DECISION_MAX_AGE = dt.timedelta(days=14)
MAX_NOTES = 50
FULL_MESSAGE = ("Your Google Drive is full. Cloud history is paused; everything is still saved on this computer. "
                "Free up space in Google Drive; Social Analyst tries again every 6 hours.")

_lock = threading.Lock()


class Decision(BaseModel):
    """A decision file written by the web page. Anything else is refused."""

    model_config = ConfigDict(extra="forbid", strict=True)
    format: Literal[1]
    proposal_id: int = Field(gt=0)
    approve: bool
    value_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    decided_at: str = Field(min_length=10, max_length=40)


def _iso(t: dt.datetime) -> str:
    return t.isoformat(timespec="seconds")


def value_hash(value: str | None) -> str:
    return hashlib.sha256((value or "").encode("utf-8")).hexdigest()


def new_drive() -> Drive:
    """The Drive client for the signed-in account. Tests replace this with a fake."""
    return Drive(google_cloud.access_token)


def consented(conn: sqlite3.Connection) -> bool:
    """The user agreed to the current notice (24.2): an older agreement did not cover the data copy."""
    return bool(settings.get(conn, "cloud.consent_at")) and settings.get(conn, "cloud.consent_version") >= CONSENT_VERSION


def active(conn: sqlite3.Connection) -> bool:
    """Consent given, turned on, and signed in: only then is anything sent (hard rule 15)."""
    return bool(consented(conn) and settings.get(conn, "cloud.enabled")
                and google_cloud.client() and google_cloud.signed_in())


def status(conn: sqlite3.Connection) -> dict:
    client = google_cloud.client()
    state = settings.get(conn, "cloud.state")
    enabled = settings.get(conn, "cloud.enabled")
    away = home.away(conn)
    name = settings.get(conn, "device.name")
    if not enabled:
        kind = "off"
    elif state.get("needs_login") or not google_cloud.signed_in():
        kind = "needs_login"
    elif not consented(conn):
        kind = "needs_consent"
    elif away:
        kind = "away"
    elif not name:
        kind = "needs_name"
    elif state.get("full_since"):
        kind = "full"
    elif state.get("last_error"):
        kind = "error"
    else:
        kind = "on"
    if away:
        role = "away"
    elif enabled and consented(conn) and google_cloud.signed_in():
        role = "home"
    else:
        role = "solo"
    other = state.get("home") if away else None
    return {"available": client is not None, "consent_at": settings.get(conn, "cloud.consent_at"),
            "consent_current": consented(conn), "enabled": enabled, "account": settings.get(conn, "cloud.account"),
            "status": kind, "last_sync_at": state.get("last_sync_at"), "last_error": state.get("last_error"),
            "used_bytes": state.get("used_bytes"), "web_url": client.web_url if client else None,
            "interval_minutes": INTERVAL_MINUTES,
            "device": {"id": settings.get(conn, "device.id"), "name": name, "suggested_name": home.suggested_name()},
            "role": role, "away": away, "home": other, "moved_from": state.get("moved_from")}


def record_consent(conn: sqlite3.Connection, now: dt.datetime | None = None, device_name: str | None = None) -> None:
    """The user pressed "Yes, use my Google Drive" under the current notice, with this computer's name."""
    if device_name is not None:
        settings.set(conn, "device.name", device_name.strip())
    settings.set(conn, "cloud.consent_at", _iso(now or dt.datetime.now(dt.UTC)))
    settings.set(conn, "cloud.consent_version", CONSENT_VERSION)


def rename(conn: sqlite3.Connection, name: str) -> None:
    """Name or rename this computer. home.json follows at the next sync."""
    settings.set(conn, "device.name", name.strip())


def finish_sign_in(conn: sqlite3.Connection, state: str, code: str | None, error: str | None = None,
                   transport: httpx.BaseTransport | None = None) -> str:
    """The OAuth callback: keep the token, read the account email, turn cloud history on."""
    if not settings.get(conn, "cloud.consent_at"):
        raise google_cloud.LoginError("Agree to the cloud history notice in Settings first.")
    google_cloud.finish(state, code, error, transport)
    email = None
    try:
        with Drive(google_cloud.access_token, transport) as drive:
            email = (drive.about().get("user") or {}).get("emailAddress")
    except (DriveError, httpx.HTTPError) as e:
        log.warning("Cloud history: could not read the Google account name (%s).", e)
    settings.set(conn, "cloud.account", email)
    settings.set(conn, "cloud.state", {})
    settings.set(conn, "cloud.enabled", True)
    log.info("Cloud history turned on.")
    return email or "your Google account"


def sync(conn: sqlite3.Connection, drive: Drive | None = None, now: dt.datetime | None = None) -> str:
    """One run of the 5-minute job. Returns at once when cloud history is off."""
    if not active(conn):
        return "Cloud history is off."
    if not _lock.acquire(blocking=False):
        return "already running"
    try:
        return _sync(conn, drive, now or dt.datetime.now(dt.UTC))
    finally:
        _lock.release()


def check_home(conn: sqlite3.Connection, drive: Drive | None = None, now: dt.datetime | None = None) -> str | None:
    """Only read home.json and settle the role (BLUEPRINT 25.3). None when it could not be checked: the
    last known role then stands."""
    if not active(conn) or not _lock.acquire(blocking=False):
        return None
    own = drive is None
    try:
        drive = drive or new_drive()
        state = settings.get(conn, "cloud.state")
        role = home.check(conn, drive, drive.files(), state, now or dt.datetime.now(dt.UTC))
        settings.set(conn, "cloud.state", state)
        return role
    except (DriveError, httpx.HTTPError, google_cloud.NeedsLogin, google_cloud.LoginError) as e:
        log.info("Cloud history: could not check which computer is the home (%s).", e)
        return None
    finally:
        if own and drive is not None:
            drive.close()
        _lock.release()


def _sync(conn: sqlite3.Connection, drive: Drive | None, now: dt.datetime) -> str:
    state = settings.get(conn, "cloud.state")
    full = state.get("full_since")
    if full and now - dt.datetime.fromisoformat(full) < FULL_RETRY:
        return "paused: Google Drive is full"
    own = drive is None
    drive = drive or new_drive()
    try:
        files = drive.files()
        role = home.check(conn, drive, files, state, now)
        if role != "home":
            state.update(last_error=None, needs_login=False)
            return "paused: another computer is the home" if role == "away" else "waiting: name this computer"
        applied = _apply_decisions(conn, drive, files, state, now)
        uploaded, used = _upload(conn, drive, files, state, now)
        state.update(last_sync_at=_iso(now), last_error=None, full_since=None, needs_login=False, used_bytes=used)
        return f"{applied} decision(s) applied, {uploaded} file(s) uploaded"
    except DriveFull:
        if not state.get("full_since"):
            notify.send(f"Social Analyst: {FULL_MESSAGE}")
        state.update(full_since=_iso(now), last_error=FULL_MESSAGE)
        log.warning("Cloud history paused: Google Drive is full.")
        return "paused: Google Drive is full"
    except google_cloud.NeedsLogin as e:
        google_cloud.forget_access_token()
        state.update(needs_login=True, last_error=str(e))
        return "needs login"
    except (Unauthorized, DriveError, google_cloud.LoginError, httpx.HTTPError, export.SecretInExport) as e:
        if isinstance(e, Unauthorized):
            google_cloud.forget_access_token()  # a fresh access token is fetched on the next run
        message = str(e) if not isinstance(e, httpx.HTTPError) else f"Could not reach Google ({type(e).__name__})."
        state["last_error"] = message[:300]
        log.warning("Cloud history sync failed: %s", message)
        return f"failed: {message}"
    finally:
        settings.set(conn, "cloud.state", state)
        if own:
            drive.close()


# ---- decisions from the web page ------------------------------------------------
def _apply_decisions(conn: sqlite3.Connection, drive: Drive, files: list[File], state: dict,
                     now: dt.datetime) -> int:
    notes: dict = state.setdefault("decision_notes", {})
    todo = sorted((f for f in files if f.name.startswith(DECISION_PREFIX)), key=lambda f: f.modified)
    applied = 0
    for f in todo[:MAX_DECISIONS]:
        decision = None
        if f.size <= MAX_DECISION_BYTES:
            try:
                decision = Decision.model_validate_json(drive.download(f.id)[:MAX_DECISION_BYTES])
            except ValidationError:
                log.warning("Cloud history: a decision file in the wrong format was deleted.")
        else:
            log.warning("Cloud history: a decision file larger than %d bytes was deleted.", MAX_DECISION_BYTES)
        if decision is not None:
            note = decide(conn, decision, now)
            key = str(decision.proposal_id)
            if note:
                notes[key] = {"at": _iso(now), "message": note}
            else:
                notes.pop(key, None)
                applied += 1
        drive.delete(f.id)
    if len(notes) > MAX_NOTES:
        for key in sorted(notes, key=lambda k: notes[k]["at"])[:len(notes) - MAX_NOTES]:
            del notes[key]
    return applied


def decide(conn: sqlite3.Connection, d: Decision, now: dt.datetime) -> str | None:
    """Apply one decision through proposals.decide(). Returns why it was not applied, or None."""
    try:
        at = dt.datetime.fromisoformat(d.decided_at)  # accepts "Z" since Python 3.11
    except ValueError:
        return "Not applied: the decision has no valid time."
    if at.tzinfo is None:
        at = at.replace(tzinfo=dt.UTC)
    if now - at > DECISION_MAX_AGE:
        return "Not applied: the decision is older than 14 days."
    p = proposals.get(conn, d.proposal_id)
    if not p:
        return "Not applied: this proposal is no longer in the app."
    if p["status"] != "pending":
        return f"Not applied: this proposal is already {p['status']}."
    if value_hash(p["proposed_value"]) != d.value_sha256:
        return "Not applied: the proposal was edited in the app after the page was loaded. Check it again."
    try:
        result = proposals.decide(conn, d.proposal_id, d.approve, via="cloud", now=now)
    except ActionError as e:
        return f"Not applied yet: {e}"
    log.info("Cloud history: proposal %d %s from the web page, now %s.", d.proposal_id,
             "approved" if d.approve else "rejected", result["status"])
    return None


# ---- uploads ---------------------------------------------------------------------
def _upload(conn: sqlite3.Connection, drive: Drive, files: list[File], state: dict,
            now: dt.datetime) -> tuple[int, int]:
    """Upload files whose content changed: a new copy first, then the old copies are deleted, so Drive
    keeps no old revisions. Returns (files uploaded, bytes used in the app folder)."""
    hashes: dict = state.setdefault("hashes", {})
    copies: dict[str, list[File]] = {}
    for f in files:
        if not f.name.startswith(DECISION_PREFIX):
            copies.setdefault(f.name, []).append(f)
    for found in copies.values():
        found.sort(key=lambda f: f.modified, reverse=True)
    account = settings.get(conn, "cloud.account")
    items = export.build(conn, account, state.get("decision_notes", {}), now, settings.get(conn, "device.name"))
    last_action = conn.execute("SELECT COALESCE(MAX(id), 0) FROM action_log").fetchone()[0]
    if _data_due(state, export.DATA_COPY in copies, last_action, now):
        items.append(export.data_copy(conn))
        state.update(data_checked_at=_iso(now), data_action_id=last_action)
    values: list[str] | None = None
    count = 0
    for item in items:
        found = copies.get(item.name, [])
        if found and hashes.get(item.name) == item.digest:
            for old in found[1:]:  # left over from an interrupted run
                drive.delete(old.id)
            copies[item.name] = found[:1]
            continue
        if values is None:
            values = export.secret_values()
        export.check_no_secrets(item.data, values)
        new = drive.create(item.name, item.gz(), export.MIME)
        for old in found:
            drive.delete(old.id)
        hashes[item.name] = item.digest
        copies[item.name] = [new]
        count += 1
    return count, sum(found[0].size for found in copies.values() if found)


def _data_due(state: dict, in_drive: bool, last_action: int, now: dt.datetime) -> bool:
    """The data copy is built when Drive has none, after an account change, or once an hour (25.4)."""
    checked = state.get("data_checked_at")
    return (not in_drive or last_action > state.get("data_action_id", 0) or not checked
            or now - dt.datetime.fromisoformat(checked) >= DATA_EVERY)


# ---- move here (BLUEPRINT 25.5) -------------------------------------------------------
def move_here(conn: sqlite3.Connection, start_empty: bool = False, drive: Drive | None = None,
              now: dt.datetime | None = None) -> dict:
    """Make this computer the home, then run the first sync. Raises restore.MoveError (nothing changed)."""
    from analyst.cloud import restore

    if not active(conn):
        raise restore.MoveError("Turn on cloud history on this computer first.")
    if not _lock.acquire(timeout=120):
        raise restore.MoveError("Cloud history is busy. Try again in a minute.")
    now = now or dt.datetime.now(dt.UTC)
    own = drive is None
    try:
        drive = drive or new_drive()
        result = restore.move(conn, drive, now, start_empty)
        result["sync"] = _sync(conn, drive, now)
        return result
    finally:
        if own and drive is not None:
            drive.close()
        _lock.release()


# ---- turn off and delete -----------------------------------------------------------
def turn_off(conn: sqlite3.Connection, transport: httpx.BaseTransport | None = None) -> None:
    """Sign out and stop syncing. The files stay in Drive. An away computer does not revoke: Google
    revokes per project, which would also sign the home out (BLUEPRINT 25.2)."""
    google_cloud.sign_out(conn, transport, revoke=home.away(conn) is None)
    settings.set(conn, "cloud.state", {})
    settings.set(conn, "cloud.account", None)
    log.info("Cloud history turned off.")


def delete_all(conn: sqlite3.Connection, drive: Drive | None = None,
               transport: httpx.BaseTransport | None = None) -> int:
    """Delete every file in the app folder, then turn off and forget the consent. Returns the count."""
    if home.away(conn):
        raise home.Paused("This computer is paused, so it cannot delete the cloud history of the computer "
                          "that runs Social Analyst. Delete it there, or move Social Analyst here first.")
    if not google_cloud.signed_in():
        raise google_cloud.NeedsLogin("Sign in to Google again first (Turn on), then delete.")
    with _lock:
        own = drive is None
        drive = drive or Drive(google_cloud.access_token, transport)
        try:
            files = drive.files()
            for f in files:
                drive.delete(f.id)
        finally:
            if own:
                drive.close()
    turn_off(conn, transport)
    settings.set(conn, "cloud.consent_at", None)
    log.info("Cloud history deleted from Google Drive (%d file(s)).", len(files))
    return len(files)
