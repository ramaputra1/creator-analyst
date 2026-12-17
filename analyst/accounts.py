"""Connection status per platform, in the `accounts` table (BLUEPRINT section 5.3)."""

from __future__ import annotations

import sqlite3

from analyst import db

PLATFORMS = ("youtube", "instagram", "facebook", "tiktok", "telegram")
STATUSES = ("not_connected", "connected", "needs_login", "error")
FIELDS = ("account_id", "display_name", "can_write", "token_expires_at", "last_ok_at", "last_error")


def get(conn: sqlite3.Connection, platform: str) -> dict:
    row = conn.execute("SELECT * FROM accounts WHERE platform=?", (platform,)).fetchone()
    if row:
        return dict(row)
    return {"platform": platform, "status": "not_connected", "can_write": 0, "account_id": None,
            "display_name": None, "token_expires_at": None, "last_ok_at": None, "last_error": None,
            "updated_at": None}


def update(conn: sqlite3.Connection, platform: str, status: str | None = None, **fields) -> dict:
    """Change the status and/or fields. Unlike db.upsert, a None field here does clear the value."""
    if platform not in PLATFORMS:
        raise ValueError(f"Unknown platform: {platform}")
    if status is not None and status not in STATUSES:
        raise ValueError(f"Unknown status: {status}")
    unknown = set(fields) - set(FIELDS)
    if unknown:
        raise ValueError(f"Unknown account field(s): {', '.join(sorted(unknown))}")
    row = get(conn, platform) | fields | {"updated_at": db.now()}
    if status is not None:
        row["status"] = status
    cols = ["platform", "status", *FIELDS, "updated_at"]
    conn.execute(
        f"INSERT INTO accounts ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)}) "
        f"ON CONFLICT(platform) DO UPDATE SET {', '.join(f'{c}=excluded.{c}' for c in cols[1:])}",
        [row[c] for c in cols])
    conn.commit()
    return get(conn, platform)


def connected_ok(conn: sqlite3.Connection, platform: str, **fields) -> dict:
    return update(conn, platform, "connected", last_ok_at=db.now(), last_error=None, **fields)


def failed(conn: sqlite3.Connection, platform: str, message: str, needs_login: bool = False) -> dict:
    return update(conn, platform, "needs_login" if needs_login else "error", last_error=message[:500])


def disconnect(conn: sqlite3.Connection, platform: str) -> dict:
    return update(conn, platform, "not_connected", account_id=None, display_name=None, can_write=0,
                  token_expires_at=None, last_error=None)
