"""Move here: bring the home's data copy to this computer and make it the home (BLUEPRINT 25.5).

The data copy is never trusted or run (AGENTS.md hard rule 15): it is opened read-only with
trusted_schema=OFF, checked, and only rows of this app's own tables and columns are copied, inside one
transaction, after a backup of this computer's database.
"""

from __future__ import annotations

import datetime as dt
import ipaddress
import json
import logging
import sqlite3
import tempfile
import zlib
from pathlib import Path
from urllib.parse import urlparse

from analyst import db, paths, secrets, settings
from analyst.cloud import export, home
from analyst.cloud.drive import Drive

log = logging.getLogger(__name__)

MAX_COMPRESSED = 50 * 1024 * 1024
MAX_UNPACKED = 500 * 1024 * 1024
# Settings that keep this computer's own value: its identity and cloud state, and the Telegram pairing
# (a planted copy must not pair someone else's chat; moving back keeps the pairing that was here).
KEEP_LOCAL = ("cloud.", "device.", "telegram.chat_id")
# A platform keeps its connection status only when this computer's keychain has its login.
LOGINS = {
    "youtube": ("youtube_refresh_token",),
    "instagram": ("instagram_token",),
    "facebook": ("facebook_page_token",),
    "tiktok": ("tiktok_access_token", "tiktok_refresh_token"),
    "telegram": ("telegram_bot_token",),
}


class MoveError(RuntimeError):
    """The move did not happen; nothing on this computer changed."""


class NoCopy(MoveError):
    """The home has not uploaded a data copy yet."""


def _keep_local(key: str) -> bool:
    return key.startswith(KEEP_LOCAL)


def _gunzip(data: bytes) -> bytes:
    """Unpack with a size limit, so a small file cannot expand into gigabytes."""
    out = zlib.decompressobj(wbits=16 + zlib.MAX_WBITS)
    try:
        raw = out.decompress(data, MAX_UNPACKED + 1)
    except zlib.error:
        raise MoveError("The data copy in Google Drive is damaged.") from None
    if len(raw) > MAX_UNPACKED or out.unconsumed_tail:
        raise MoveError("The data copy in Google Drive is too large.")
    if not out.eof:
        raise MoveError("The data copy in Google Drive is incomplete.")
    return raw


def _open(path: Path) -> sqlite3.Connection:
    """Open the copy read-only, without trusting anything in its schema."""
    data = bytearray(path.read_bytes())
    if data[:16] != b"SQLite format 3\x00":
        raise MoveError("The data copy in Google Drive is not a Social Analyst database.")
    if data[18:20] == b"\x02\x02":  # WAL mode in the header: read it as a plain file (no -wal or -shm files)
        data[18:20] = b"\x01\x01"
        path.write_bytes(bytes(data))
    src = sqlite3.connect(f"{path.as_uri()}?mode=ro&immutable=1", uri=True)
    src.row_factory = sqlite3.Row
    try:
        src.execute("PRAGMA trusted_schema=OFF")
        src.execute("PRAGMA query_only=ON")
        if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise MoveError("The data copy in Google Drive is damaged.")
        if db.schema_version(src) > len(db.MIGRATIONS):
            raise MoveError("The data copy comes from a newer Social Analyst. Update Social Analyst on this computer "
                            "first, then move.")
    except sqlite3.DatabaseError:
        src.close()
        raise MoveError("The data copy in Google Drive is damaged.") from None
    except MoveError:
        src.close()
        raise
    return src


def _tables(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]


def _safe_setting(key: str, value: object) -> object:
    """The stored form of one setting from the copy, or raise ValueError to skip it."""
    stored = settings.validate(key, value)
    if key == "ai.ollama_url":
        host = urlparse(str(stored)).hostname or ""
        try:
            local = host == "localhost" or ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = False
        if not local:
            raise ValueError("not on this computer")
    return stored


def _copy_settings(conn: sqlite3.Connection, src: sqlite3.Connection) -> int:
    for (key,) in conn.execute("SELECT key FROM settings").fetchall():
        if not _keep_local(key):
            conn.execute("DELETE FROM settings WHERE key=?", (key,))
    if "settings" not in _tables(src) or not {"key", "value"} <= set(_columns(src, "settings")):
        return 0
    count = 0
    for row in src.execute("SELECT key, value FROM settings"):
        key = row["key"]
        if not isinstance(key, str) or key not in settings.TYPES or _keep_local(key):
            continue
        try:
            stored = _safe_setting(key, json.loads(row["value"]))
        except (ValueError, TypeError):
            log.warning("Move: setting %s from the data copy was skipped.", key)
            continue
        conn.execute("INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                     (key, json.dumps(stored), db.now()))
        count += 1
    conn.execute("INSERT INTO settings (key, value, updated_at) VALUES ('general.welcome_done', 'false', ?) "
                 "ON CONFLICT(key) DO UPDATE SET value='false', updated_at=excluded.updated_at", (db.now(),))
    return count


def _fix_accounts(conn: sqlite3.Connection) -> list[str]:
    """Platforms whose login is not on this computer become needs_login. Returns them."""
    missing = []
    for row in conn.execute("SELECT platform, status FROM accounts").fetchall():
        names = LOGINS.get(row["platform"], ())
        if row["status"] == "not_connected":
            continue
        if not any(secrets.get_secret(n) for n in names):
            conn.execute("UPDATE accounts SET status='needs_login', last_error=? WHERE platform=?",
                         ("Connect this account again on this computer.", row["platform"]))
            missing.append(row["platform"])
    return missing


def _import(conn: sqlite3.Connection, src: sqlite3.Connection) -> tuple[dict[str, int], list[str]]:
    """Replace this computer's rows with the copy's, in one transaction."""
    theirs = set(_tables(src))
    counts: dict[str, int] = {}
    conn.execute("BEGIN IMMEDIATE")
    try:
        for table in _tables(conn):
            if table == "settings":
                counts[table] = _copy_settings(conn, src)
                continue
            conn.execute(f'DELETE FROM "{table}"')
            if table not in theirs:
                continue
            available = set(_columns(src, table))
            cols = [c for c in _columns(conn, table) if c in available]
            if not cols:
                continue
            names = ", ".join(f'"{c}"' for c in cols)
            marks = ", ".join("?" for _ in cols)
            rows = src.execute(f'SELECT {names} FROM "{table}"')
            n = 0
            while batch := rows.fetchmany(1000):
                conn.executemany(f'INSERT OR REPLACE INTO "{table}" ({names}) VALUES ({marks})',
                                 [tuple(r) for r in batch])
                n += len(batch)
            counts[table] = n
        missing = _fix_accounts(conn)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return counts, missing


def _backup(conn: sqlite3.Connection, now: dt.datetime) -> Path:
    folder = paths.backups_dir()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"before-move-{now:%Y%m%d-%H%M%S}.db"
    dest = sqlite3.connect(target)
    try:
        conn.backup(dest)
    finally:
        dest.close()
    return target


def move(conn: sqlite3.Connection, drive: Drive, now: dt.datetime, start_empty: bool = False) -> dict:
    """Make this computer the home. Raises NoCopy or MoveError; then nothing on this computer changed."""
    if not settings.get(conn, "device.name"):
        raise MoveError("Name this computer first.")
    files = drive.files()
    current = home.read(drive, files)
    previous = current["device_name"] if current else None
    if current and current["device_id"] == home.device_id(conn):
        previous = None  # already the home: a move only refreshes home.json
    copies = sorted((f for f in files if f.name == export.DATA_COPY), key=lambda f: f.modified, reverse=True)
    counts: dict[str, int] = {}
    missing: list[str] = []
    backup = None
    if previous and copies and not start_empty:
        if copies[0].size > MAX_COMPRESSED:
            raise MoveError("The data copy in Google Drive is too large.")
        raw = _gunzip(drive.download(copies[0].id))
        with tempfile.TemporaryDirectory(dir=paths.work_dir()) as tmp:
            path = Path(tmp) / "copy.db"
            path.write_bytes(raw)
            src = _open(path)
            try:
                backup = _backup(conn, now)
                counts, missing = _import(conn, src)
            except sqlite3.DatabaseError as e:
                log.warning("Move: the data copy could not be read (%s).", e)
                raise MoveError("The data copy in Google Drive is damaged. Nothing on this computer changed.") from None
            finally:
                src.close()
    elif previous and not start_empty:
        raise NoCopy(f"{previous} has not uploaded its data yet. Open Social Analyst on {previous} once, "
                     "or move without data.")
    since = now.isoformat(timespec="seconds")
    mine = home.write(conn, drive, files, since)
    settings.set(conn, "device.away", None)
    state = {"home": {**mine, "last_active": since}, "home_checked_at": since}
    if previous:
        state["moved_from"] = {"device_name": previous, "at": since}
    settings.set(conn, "cloud.state", state)
    log.info("Moved Social Analyst to this computer%s (%d table(s) copied).",
             f" from {previous}" if previous else "", len(counts))
    return {"moved_from": previous, "tables": counts, "reconnect": missing,
            "backup": backup.name if backup else None}
