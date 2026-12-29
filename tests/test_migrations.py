import sqlite3

import pytest

from analyst import db, sample

NEW_TABLES = {"settings", "accounts", "ai_usage", "action_log", "proposal_outcomes", "comments", "imports"}


def tables(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def columns(conn, table):
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def make_old_db(path):
    """A DB as the starter kit created it: no user_version, posts without description/tags."""
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE posts (platform TEXT NOT NULL, post_id TEXT NOT NULL, account TEXT NOT NULL, title TEXT,
            published_at TEXT, duration_sec INTEGER, format TEXT, url TEXT, campaign_id TEXT,
            PRIMARY KEY (platform, post_id));
        CREATE TABLE proposals (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
            platform TEXT NOT NULL, post_id TEXT, kind TEXT NOT NULL, current_value TEXT,
            proposed_value TEXT NOT NULL, reason TEXT, status TEXT NOT NULL DEFAULT 'pending',
            decided_at TEXT, result TEXT);
        INSERT INTO posts (platform, post_id, account, title, campaign_id) VALUES ('youtube', 'v1', 'A', 'Old', 'C1');
        INSERT INTO proposals (created_at, platform, post_id, kind, proposed_value) VALUES ('2026-01-01', 'youtube', 'v1', 'title', 'New');
    """)
    old.commit()
    old.close()


def test_fresh_db_is_latest(tmp_path):
    conn = db.connect(tmp_path / "new.db")
    assert db.schema_version(conn) == len(db.MIGRATIONS) == 5
    assert NEW_TABLES <= tables(conn)
    assert "cost_usd" in columns(conn, "chat_messages")
    assert "target_id" in columns(conn, "proposals")
    assert {"description", "tags", "thumbnail_url", "deleted"} <= columns(conn, "posts")
    assert {"privacy", "publish_at", "live_views", "live_likes", "live_comments", "live_at"} <= columns(conn, "posts")
    assert {"executed_at", "reverted_at", "approved_via"} <= columns(conn, "proposals")


def test_migrates_old_db_and_keeps_data(tmp_path):
    path = tmp_path / "old.db"
    make_old_db(path)
    conn = db.connect(path)
    assert db.schema_version(conn) == 5
    row = conn.execute("SELECT title, campaign_id, description, deleted FROM posts").fetchone()
    assert (row["title"], row["campaign_id"], row["description"], row["deleted"]) == ("Old", "C1", None, 0)
    assert conn.execute("SELECT status FROM proposals").fetchone()["status"] == "pending"
    assert NEW_TABLES | {"post_snapshots", "job_runs"} <= tables(conn)


def test_migrates_sample_db_from_version_1(tmp_path, monkeypatch):
    """A DB already at version 1 (current tables, sample data) gets migrations 2 to 5."""
    path = tmp_path / "v1.db"
    monkeypatch.setattr(db, "MIGRATIONS", db.MIGRATIONS[:1])
    sample.generate(db.connect(path))
    monkeypatch.undo()
    conn = db.connect(path)
    assert db.schema_version(conn) == 5
    assert conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0] == 54
    assert {"reach", "impressions", "ctr"} <= columns(conn, "post_snapshots")


def test_connect_twice_is_a_no_op(tmp_path):
    db.connect(tmp_path / "t.db").close()
    conn = db.connect(tmp_path / "t.db")
    assert db.migrate(conn) == 5


def test_failed_migration_rolls_back(tmp_path, monkeypatch):
    path = tmp_path / "t.db"
    monkeypatch.setattr(db, "MIGRATIONS", db.MIGRATIONS[:1])
    db.connect(path).close()

    def broken(conn):
        conn.execute("CREATE TABLE half_done (x INTEGER)")
        raise RuntimeError("boom")

    monkeypatch.setattr(db, "MIGRATIONS", [db.MIGRATIONS[0], broken])
    with pytest.raises(RuntimeError, match="boom"):
        db.connect(path)
    conn = sqlite3.connect(path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
    assert "half_done" not in tables(conn)
