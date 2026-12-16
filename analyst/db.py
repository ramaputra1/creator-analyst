"""SQLite database that stores daily analytics snapshots for every platform."""

from __future__ import annotations

import sqlite3
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "analyst.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
    platform      TEXT NOT NULL,
    post_id       TEXT NOT NULL,
    account       TEXT NOT NULL,
    title         TEXT,
    published_at  TEXT,              -- ISO 8601 UTC
    duration_sec  INTEGER,
    format        TEXT,              -- long | short | clip
    url           TEXT,
    campaign_id   TEXT,              -- set when this clip is part of a Whop campaign
    PRIMARY KEY (platform, post_id)
);

-- Cumulative (lifetime) snapshot per post, one row per collection date.
-- The difference between dates = daily growth.
CREATE TABLE IF NOT EXISTS post_snapshots (
    platform        TEXT NOT NULL,
    post_id         TEXT NOT NULL,
    date            TEXT NOT NULL,   -- YYYY-MM-DD
    views           INTEGER,
    engaged_views   INTEGER,
    watch_minutes   REAL,
    avg_view_sec    REAL,
    avg_view_pct    REAL,
    likes           INTEGER,
    comments        INTEGER,
    shares          INTEGER,
    saves           INTEGER,
    subs_gained     INTEGER,
    PRIMARY KEY (platform, post_id, date)
);

-- Daily (not cumulative) numbers per account.
CREATE TABLE IF NOT EXISTS account_daily (
    platform        TEXT NOT NULL,
    account         TEXT NOT NULL,
    date            TEXT NOT NULL,
    views           INTEGER,
    engaged_views   INTEGER,
    watch_minutes   REAL,
    subs_gained     INTEGER,
    subs_lost       INTEGER,
    followers       INTEGER,         -- total followers/subscribers at that time (when available)
    PRIMARY KEY (platform, account, date)
);

-- Last 28 days breakdown: traffic sources, viewer countries.
CREATE TABLE IF NOT EXISTS breakdowns (
    platform        TEXT NOT NULL,
    account         TEXT NOT NULL,
    date            TEXT NOT NULL,   -- collection date
    kind            TEXT NOT NULL,   -- traffic_source | country
    key             TEXT NOT NULL,
    views           INTEGER,
    watch_minutes   REAL,
    PRIMARY KEY (platform, account, date, kind, key)
);

-- Retention curve (YouTube audienceWatchRatio) per video.
CREATE TABLE IF NOT EXISTS retention (
    platform        TEXT NOT NULL,
    post_id         TEXT NOT NULL,
    date            TEXT NOT NULL,
    elapsed_ratio   REAL NOT NULL,   -- 0.01 .. 1.0 of the video duration
    watch_ratio     REAL,            -- share of viewers still watching
    PRIMARY KEY (platform, post_id, date, elapsed_ratio)
);

-- Whop Content Rewards campaigns, entered manually by Rama.
CREATE TABLE IF NOT EXISTS campaigns (
    campaign_id     TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    platforms       TEXT,            -- e.g. "tiktok,instagram"
    cpm_usd         REAL NOT NULL,   -- payout per 1,000 views
    max_payout_usd  REAL,            -- payout cap per clip, if any
    window_days     INTEGER DEFAULT 30,
    ends_on         TEXT,
    notes           TEXT
);

-- Weekly reports written by the AI.
CREATE TABLE IF NOT EXISTS reports (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at      TEXT NOT NULL,
    period_end      TEXT,
    markdown        TEXT NOT NULL,
    cost_usd        REAL
);

-- Change proposals from the AI. Only executed after Rama presses Approve.
CREATE TABLE IF NOT EXISTS proposals (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at      TEXT NOT NULL,
    platform        TEXT NOT NULL,
    post_id         TEXT,
    kind            TEXT NOT NULL,   -- title | description | tags | note
    current_value   TEXT,
    proposed_value  TEXT NOT NULL,
    reason          TEXT,
    status          TEXT NOT NULL DEFAULT 'pending',  -- pending | approved | rejected | executed | failed
    decided_at      TEXT,
    result          TEXT
);

-- Conversations with the AI analyst (from the web UI or Telegram).
CREATE TABLE IF NOT EXISTS chat_messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at      TEXT NOT NULL,
    source          TEXT NOT NULL,   -- web | telegram
    role            TEXT NOT NULL,   -- user | assistant
    content         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alert_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at      TEXT NOT NULL,
    message         TEXT NOT NULL
);

-- Scheduled job history (collect, report, etc.)
CREATE TABLE IF NOT EXISTS job_runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job             TEXT NOT NULL,
    started_at      TEXT NOT NULL,
    finished_at     TEXT,
    ok              INTEGER,
    detail          TEXT
);
"""

# Columns added after the first version.
MIGRATIONS = [
    ("posts", "description", "TEXT"),
    ("posts", "tags", "TEXT"),
]


def connect(path: Path | str = DEFAULT_DB) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False: FastAPI opens and uses a connection on different threads (one connection per request).
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # web, bot, and scheduler read at the same time
    conn.executescript(SCHEMA)
    for table, col, typ in MIGRATIONS:
        cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        if col not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    return conn


def now() -> str:
    import datetime as dt
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _pk(conn: sqlite3.Connection, table: str) -> list[str]:
    cols = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return [c["name"] for c in sorted(cols, key=lambda c: c["pk"]) if c["pk"]]


def upsert(conn: sqlite3.Connection, table: str, row: dict) -> None:
    """Insert or update. A None value never overwrites an existing value."""
    pk = _pk(conn, table)
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    updates = ", ".join(f"{c}=COALESCE(excluded.{c}, {c})" for c in row if c not in pk)
    sql = f"INSERT INTO {table} ({cols}) VALUES ({marks})"
    sql += f" ON CONFLICT({', '.join(pk)}) DO UPDATE SET {updates}" if updates else " ON CONFLICT DO NOTHING"
    conn.execute(sql, list(row.values()))


def upsert_post(conn: sqlite3.Connection, row: dict) -> None:
    """Save post metadata without overwriting a manually entered campaign_id."""
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    updates = ", ".join(f"{c}=excluded.{c}" for c in row if c not in ("platform", "post_id", "campaign_id"))
    conn.execute(
        f"INSERT INTO posts ({cols}) VALUES ({marks}) "
        f"ON CONFLICT(platform, post_id) DO UPDATE SET {updates}",
        list(row.values()),
    )


def upsert_many(conn: sqlite3.Connection, table: str, rows: list[dict]) -> None:
    for row in rows:
        upsert(conn, table, row)
