import datetime as dt
import sqlite3

import pytest

from analyst import accounts, db, jobs, schedule, settings

UTC = dt.UTC


@pytest.fixture
def conn(tmp_path, monkeypatch):
    path = tmp_path / "s.db"
    monkeypatch.setattr(jobs, "DB_PATH", str(path))
    return db.connect(path)


def cfg(**over):
    return settings.DEFAULTS | over


def test_triggers_follow_settings():
    trig = schedule.triggers(cfg(**{"schedule.collect": "04:15", "schedule.weekly": {"day": "fri", "time": "18:30"}}),
                             "Asia/Jakarta")
    assert set(trig) == {"backup", "refresh_tokens", "outcomes", "collect", "alerts", "report"}
    start = dt.datetime(2026, 12, 14, 0, 0, tzinfo=UTC)  # Monday
    refresh = trig["refresh_tokens"].get_next_fire_time(None, start)
    assert (refresh.hour, refresh.minute) == (5, 30)
    nxt = trig["collect"].get_next_fire_time(None, start)
    assert (nxt.hour, nxt.minute, str(nxt.tzinfo)) == (4, 15, "Asia/Jakarta")
    report = trig["report"].get_next_fire_time(None, start)
    assert report.strftime("%a %H:%M") == "Fri 18:30"


def test_timezone_auto_and_named(monkeypatch):
    assert schedule.timezone_name(cfg(**{"general.timezone": "Asia/Jakarta"})) == "Asia/Jakarta"
    import tzlocal
    monkeypatch.setattr(tzlocal, "get_localzone_name", lambda: "Europe/Amsterdam")
    assert schedule.timezone_name(cfg()) == "Europe/Amsterdam"


def test_timezone_setting_validated(conn):
    settings.set(conn, "general.timezone", "America/New_York")
    with pytest.raises(ValueError, match="Unknown time zone"):
        settings.set(conn, "general.timezone", "Mars/Olympus")


def test_last_fire_time():
    trig = schedule.triggers(cfg(), "UTC")["report"]  # Monday 07:00
    now = dt.datetime(2026, 12, 16, 12, 0, tzinfo=UTC)  # Wednesday
    assert schedule.last_fire_time(trig, now) == dt.datetime(2026, 12, 14, 7, 0, tzinfo=UTC)


NOW = dt.datetime(2026, 12, 16, 12, 0, tzinfo=UTC)  # Wednesday; report last fired Monday 07:00 UTC


@pytest.mark.parametrize(("last", "ai_ready", "expected"), [
    ({}, True, ["collect", "report"]),
    ({}, False, ["collect"]),
    ({"collect": NOW - dt.timedelta(hours=2), "report": NOW - dt.timedelta(days=1)}, True, []),
    ({"collect": NOW - dt.timedelta(hours=21), "report": NOW - dt.timedelta(days=1)}, True, ["collect"]),
    ({"collect": NOW - dt.timedelta(hours=1), "report": NOW - dt.timedelta(days=3)}, True, ["report"]),
])
def test_due_jobs(last, ai_ready, expected):
    assert schedule.due_jobs(last, NOW, cfg(), "UTC", ai_ready) == expected


def test_nothing_due_while_paused():
    assert schedule.due_jobs({}, NOW, cfg(**{"schedule.paused": True}), "UTC", True) == []


def test_catch_up_runs_due_jobs(conn, monkeypatch):
    ran = []
    monkeypatch.setitem(jobs.FUNCTIONS, "collect", lambda: ran.append("collect"))
    monkeypatch.setitem(jobs.FUNCTIONS, "report", lambda: ran.append("report"))
    conn.execute("INSERT INTO job_runs (job, started_at, finished_at, ok) VALUES ('collect', ?, ?, 1)",
                 ((NOW - dt.timedelta(hours=1)).isoformat(), (NOW - dt.timedelta(hours=1)).isoformat()))
    conn.commit()
    s = schedule.Schedule()
    s.tz = "UTC"
    monkeypatch.setattr(schedule.registry, "available", lambda conn: True)
    assert s.catch_up(NOW) == ["report"] and ran == ["report"]


def test_set_paused_persists_and_pauses(conn):
    class FakeSchedule:
        def __init__(self):
            self.calls = []

        def pause(self, paused):
            self.calls.append(paused)
    fake = FakeSchedule()
    schedule.ACTIVE = fake
    schedule.set_paused(True)
    assert settings.get(conn, "schedule.paused") is True and fake.calls == [True]


def test_last_success(conn):
    conn.executemany("INSERT INTO job_runs (job, started_at, finished_at, ok) VALUES (?, ?, ?, ?)", [
        ("collect", "2026-12-15T06:00:00+00:00", "2026-12-15T06:01:00+00:00", 1),
        ("collect", "2026-12-16T06:00:00+00:00", "2026-12-16T06:01:00+00:00", 0),
        ("report", "2026-12-14T07:00:00+00:00", None, None),
    ])
    assert jobs.last_success(conn) == {"collect": dt.datetime(2026, 12, 15, 6, 1, tzinfo=UTC)}


def test_backup_keeps_newest_14(conn, tmp_path):
    folder = tmp_path / "backups"
    folder.mkdir()
    for day in range(1, 17):
        (folder / f"analyst-2026-11-{day:02d}.db").write_text("old")
    target = db.backup(conn, folder, "2026-12-16")
    files = sorted(p.name for p in folder.glob("analyst-*.db"))
    assert len(files) == 14 and files[-1] == "analyst-2026-12-16.db" and "analyst-2026-11-03.db" not in files
    assert sqlite3.connect(target).execute("PRAGMA user_version").fetchone()[0] == len(db.MIGRATIONS)


def test_backup_job_writes_to_data_folder(conn, tmp_path):
    assert jobs.backup().startswith("Backup saved")
    assert list((tmp_path / "data" / "backups").glob("analyst-*.db"))


def test_collect_failure_sets_account_status(conn, monkeypatch):
    from google.auth.exceptions import RefreshError

    from analyst.collectors import youtube

    class Broken:
        def __init__(self, *a, **k):
            raise RefreshError("invalid_grant: Token has been expired or revoked.")

    monkeypatch.setattr(youtube, "connected", lambda: True)
    monkeypatch.setattr(youtube, "YouTubeCollector", Broken)
    assert "failed" in jobs.collect()
    row = accounts.get(conn, "youtube")
    assert row["status"] == "needs_login" and "expired or revoked" in row["last_error"]
