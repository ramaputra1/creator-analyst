import datetime as dt

import pytest

from analyst import accounts, db, jobs, metrics, notify, settings


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "a.db")
    yield c
    c.close()


def test_default_is_not_connected(conn):
    assert accounts.get(conn, "instagram")["status"] == "not_connected"


def test_status_lifecycle(conn):
    ok = accounts.connected_ok(conn, "youtube", account_id="UC1", display_name="Ch", can_write=1)
    assert (ok["status"], ok["display_name"], ok["last_error"]) == ("connected", "Ch", None) and ok["last_ok_at"]
    bad = accounts.failed(conn, "youtube", "Token revoked", needs_login=True)
    assert bad["status"] == "needs_login" and bad["last_error"] == "Token revoked"
    assert bad["display_name"] == "Ch"  # other fields are kept
    assert accounts.failed(conn, "youtube", "x" * 900)["status"] == "error"
    assert len(accounts.get(conn, "youtube")["last_error"]) == 500
    gone = accounts.disconnect(conn, "youtube")
    assert (gone["status"], gone["display_name"], gone["can_write"]) == ("not_connected", None, 0)


def test_update_rejects_unknown_values(conn):
    with pytest.raises(ValueError):
        accounts.update(conn, "myspace", "connected")
    with pytest.raises(ValueError):
        accounts.update(conn, "youtube", "great")
    with pytest.raises(ValueError):
        accounts.update(conn, "youtube", access_token="x")  # tokens never go in the database


def test_ai_cost_month_counts_this_month_only(conn):
    for created, cost in (("2026-12-01T08:00:00+00:00", 0.25), ("2026-12-15T08:00:00+00:00", 0.5),
                          ("2026-11-30T08:00:00+00:00", 9.0), ("2026-12-10T08:00:00+00:00", None)):
        conn.execute("INSERT INTO ai_usage (created_at, provider, model, purpose, cost_usd) "
                     "VALUES (?, 'anthropic', 'claude-opus-5-5', 'chat', ?)", (created, cost))
    assert metrics.ai_cost_month(conn, dt.date(2026, 12, 16)) == 0.75
    assert metrics.ai_cost_month(conn, dt.date(2027, 1, 2)) == 0


def test_notify_sends_to_the_paired_chat(tmp_path, monkeypatch):
    path = tmp_path / "n.db"
    monkeypatch.setattr(jobs, "DB_PATH", str(path))
    c = db.connect(path)
    assert notify._chat_id() is None
    settings.set(c, "telegram.chat_id", "424242")
    assert notify._chat_id() == "424242"
