"""The cloud history job, sign-in, turn off, and delete (BLUEPRINT 24.3, 24.5, 24.6).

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
from analyst.cloud import export
from analyst.cloud.drive import Drive, DriveError, DriveFull, File, Unauthorized
from analyst.oauth import google_cloud

log = logging.getLogger(__name__)

INTERVAL_MINUTES = 5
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


def active(conn: sqlite3.Connection) -> bool:
    """Consent given, turned on, and signed in: only then is anything sent (hard rule 15)."""
    return bool(settings.get(conn, "cloud.consent_at") and settings.get(conn, "cloud.enabled")
                and google_cloud.client() and google_cloud.signed_in())


def status(conn: sqlite3.Connection) -> dict:
    client = google_cloud.client()
    state = settings.get(conn, "cloud.state")
    enabled = settings.get(conn, "cloud.enabled")
    if not enabled:
        kind = "off"
    elif state.get("needs_login") or not google_cloud.signed_in():
        kind = "needs_login"
    elif state.get("full_since"):
        kind = "full"
    elif state.get("last_error"):
        kind = "error"
    else:
        kind = "on"
    return {"available": client is not None, "consent_at": settings.get(conn, "cloud.consent_at"),
            "enabled": enabled, "account": settings.get(conn, "cloud.account"), "status": kind,
            "last_sync_at": state.get("last_sync_at"), "last_error": state.get("last_error"),
            "used_bytes": state.get("used_bytes"), "web_url": client.web_url if client else None,
            "interval_minutes": INTERVAL_MINUTES}


def record_consent(conn: sqlite3.Connection, now: dt.datetime | None = None) -> None:
    settings.set(conn, "cloud.consent_at", _iso(now or dt.datetime.now(dt.UTC)))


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


def _sync(conn: sqlite3.Connection, drive: Drive | None, now: dt.datetime) -> str:
    state = settings.get(conn, "cloud.state")
    full = state.get("full_since")
    if full and now - dt.datetime.fromisoformat(full) < FULL_RETRY:
        return "paused: Google Drive is full"
    own = drive is None
    drive = drive or Drive(google_cloud.access_token)
    try:
        files = drive.files()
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
    values: list[str] | None = None
    count = 0
    for item in export.build(conn, account, state.get("decision_notes", {}), now):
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


# ---- turn off and delete -----------------------------------------------------------
def turn_off(conn: sqlite3.Connection, transport: httpx.BaseTransport | None = None) -> None:
    """Sign out and stop syncing. The files stay in Drive."""
    google_cloud.sign_out(conn, transport)
    settings.set(conn, "cloud.state", {})
    settings.set(conn, "cloud.account", None)
    log.info("Cloud history turned off.")


def delete_all(conn: sqlite3.Connection, drive: Drive | None = None,
               transport: httpx.BaseTransport | None = None) -> int:
    """Delete every file in the app folder, then turn off and forget the consent. Returns the count."""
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
