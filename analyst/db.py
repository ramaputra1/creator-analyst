"""SQLite database that stores daily analytics snapshots for every platform."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from analyst import paths

# Migration 1 = the schema before versioning. Tables use IF NOT EXISTS so an old DB (user_version 0)
# that already has them is brought up to date instead of failing.
_SCHEMA_1 = """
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

# Migration 2: BLUEPRINT sections 5.2 and 5.3.
_COLUMNS_2 = [
    ("posts", "thumbnail_url", "TEXT"),
    ("posts", "deleted", "INTEGER DEFAULT 0"),
    ("post_snapshots", "reach", "INTEGER"),
    ("post_snapshots", "impressions", "INTEGER"),
    ("post_snapshots", "ctr", "REAL"),
    ("post_snapshots", "completion_rate", "REAL"),
    ("post_snapshots", "skip_rate", "REAL"),
    ("post_snapshots", "reposts", "INTEGER"),
    ("account_daily", "reach", "INTEGER"),
    ("account_daily", "profile_views", "INTEGER"),
    ("proposals", "asset_path", "TEXT"),
    ("proposals", "approved_via", "TEXT"),        # web | telegram
    ("proposals", "executed_at", "TEXT"),
    ("proposals", "reverted_at", "TEXT"),
    ("proposals", "metric_focus", "TEXT"),
    ("proposals", "expected_effect", "TEXT"),
    ("campaigns", "status", "TEXT DEFAULT 'active'"),
    ("campaigns", "started_on", "TEXT"),
    ("reports", "provider", "TEXT"),
    ("reports", "model", "TEXT"),
]

_SCHEMA_2 = """
CREATE TABLE settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,          -- JSON
    updated_at TEXT NOT NULL
);

CREATE TABLE accounts (
    platform         TEXT PRIMARY KEY, -- youtube | instagram | facebook | tiktok | telegram
    account_id       TEXT,
    display_name     TEXT,
    status           TEXT NOT NULL DEFAULT 'not_connected',  -- not_connected | connected | needs_login | error
    can_write        INTEGER NOT NULL DEFAULT 0,
    token_expires_at TEXT,
    last_ok_at       TEXT,
    last_error       TEXT,
    updated_at       TEXT
);

CREATE TABLE ai_usage (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at    TEXT NOT NULL,
    provider      TEXT NOT NULL,
    model         TEXT NOT NULL,
    purpose       TEXT NOT NULL,       -- report | proposals | chat | comment | test
    input_tokens  INTEGER,
    output_tokens INTEGER,
    cached_tokens INTEGER,
    cost_usd      REAL
);

CREATE TABLE action_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at   TEXT NOT NULL,
    proposal_id  INTEGER REFERENCES proposals(id),
    platform     TEXT NOT NULL,
    post_id      TEXT,
    action       TEXT NOT NULL,        -- set_title | set_description | set_tags | set_thumbnail
                                       -- | reply_comment | add_to_playlist | revert
    before_value TEXT,
    after_value  TEXT,
    approved_via TEXT,                 -- web | telegram
    ok           INTEGER NOT NULL,
    error        TEXT
);

CREATE TABLE proposal_outcomes (
    proposal_id  INTEGER PRIMARY KEY REFERENCES proposals(id),
    applied_at   TEXT NOT NULL,
    baseline     TEXT NOT NULL,        -- JSON, see BLUEPRINT section 9.4
    check_7      TEXT,                 -- JSON
    check_14     TEXT,                 -- JSON
    verdict      TEXT,                 -- helped | neutral | hurt | insufficient_data
    verdict_note TEXT,
    updated_at   TEXT
);

CREATE TABLE comments (
    platform     TEXT NOT NULL,
    comment_id   TEXT NOT NULL,
    post_id      TEXT NOT NULL,
    author       TEXT,
    text         TEXT,
    published_at TEXT,
    like_count   INTEGER,
    reply_status TEXT DEFAULT 'new',   -- new | draft | replied | ignored
    PRIMARY KEY (platform, comment_id)
);

CREATE TABLE imports (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    platform   TEXT NOT NULL,
    filename   TEXT NOT NULL,
    rows       INTEGER,
    status     TEXT NOT NULL,          -- preview | saved | cancelled
    mapping    TEXT                    -- JSON: CSV column to field
);

CREATE INDEX IF NOT EXISTS idx_snap_post ON post_snapshots(platform, post_id, date);
CREATE INDEX IF NOT EXISTS idx_daily_date ON account_daily(date);
"""


def _statements(script: str) -> list[str]:
    """Split a DDL script into statements. The scripts above contain no ';' inside strings or comments."""
    lines = [line.split("--", 1)[0] for line in script.splitlines()]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}


def _add_columns(conn: sqlite3.Connection, columns: list[tuple[str, str, str]]) -> None:
    for table, col, typ in columns:
        if col not in _columns(conn, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")


def _migration_1(conn: sqlite3.Connection) -> None:
    for stmt in _statements(_SCHEMA_1):
        conn.execute(stmt)
    # Columns added by the old ad hoc migrations, before versioning existed.
    _add_columns(conn, [("posts", "description", "TEXT"), ("posts", "tags", "TEXT")])


def _migration_2(conn: sqlite3.Connection) -> None:
    _add_columns(conn, _COLUMNS_2)
    for stmt in _statements(_SCHEMA_2):
        conn.execute(stmt)


def _migration_3(conn: sqlite3.Connection) -> None:
    # M4: cost of each AI answer, shown on the Ask page.
    _add_columns(conn, [("chat_messages", "cost_usd", "REAL")])


def _migration_4(conn: sqlite3.Connection) -> None:
    # M6: what a proposal acts on besides the post: a comment id (comment_reply) or a playlist id (playlist).
    _add_columns(conn, [("proposals", "target_id", "TEXT")])


def _migration_5(conn: sqlite3.Connection) -> None:
    # M13: a video's privacy and scheduled publish time, and the platform's live counters
    # (YouTube's view, like, and comment counts arrive at once; analytics lag 2-3 days).
    _add_columns(conn, [("posts", "privacy", "TEXT"), ("posts", "publish_at", "TEXT"),
                        ("posts", "live_views", "INTEGER"), ("posts", "live_likes", "INTEGER"),
                        ("posts", "live_comments", "INTEGER"), ("posts", "live_at", "TEXT")])


# Numbered migrations: MIGRATIONS[0] is version 1. Never change or delete one after a release;
# add a new one instead.
MIGRATIONS = [_migration_1, _migration_2, _migration_3, _migration_4, _migration_5]


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def migrate(conn: sqlite3.Connection) -> int:
    """Run every migration numbered higher than user_version in one transaction. Returns the new version."""
    if schema_version(conn) >= len(MIGRATIONS):
        return schema_version(conn)
    conn.execute("BEGIN IMMEDIATE")  # write lock, so two processes never migrate at the same time
    try:
        current = schema_version(conn)  # read again under the lock
        for number, migration in enumerate(MIGRATIONS[current:], start=current + 1):
            migration(conn)
            conn.execute(f"PRAGMA user_version = {number}")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return schema_version(conn)


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    path = Path(path) if path else paths.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False: FastAPI opens and uses a connection on different threads (one connection per request).
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # web, bot, and scheduler read at the same time
    migrate(conn)
    return conn


def backup(conn: sqlite3.Connection, folder: Path, today: str, keep: int = 14) -> Path:
    """Copy the live DB to folder/analyst-<today>.db with the SQLite backup API, keep the newest `keep`."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"analyst-{today}.db"
    dest = sqlite3.connect(target)
    try:
        conn.backup(dest)
    finally:
        dest.close()
    for old in sorted(folder.glob("analyst-*.db"))[:-keep]:
        old.unlink()
    return target


def now() -> str:
    import datetime as dt
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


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
