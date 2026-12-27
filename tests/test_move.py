"""M10: one home computer, Move here, and the old computer pausing (BLUEPRINT section 25).

Two databases stand for two computers and share one fake Google Drive (httpx.MockTransport, no network,
AGENTS.md hard rule 8). The memory keychain is shared too, as noted where it matters."""

import datetime as dt
import gzip
import json
import sqlite3
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from test_cloud import (
    EMAIL,
    LAUNCH,
    NOW,
    ORIGIN,
    FakeExecutor,
    FakeGoogle,
    add_title_proposal,
)

from analyst import (
    accounts,
    db,
    jobs,
    notify,
    paths,
    proposals,
    sample,
    secrets,
    settings,
)
from analyst.cloud import drive as drive_mod
from analyst.cloud import export, home, restore, sync
from analyst.cloud.drive import Drive
from analyst.oauth import google_cloud

A, B = "Studio Mac", "Travel MacBook"


@pytest.fixture
def google(monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setenv("ANALYST_CLOUD_CLIENT_ID", "test-client.apps.googleusercontent.com")
    monkeypatch.setenv("ANALYST_CLOUD_CLIENT_SECRET", "test-desktop-secret")
    monkeypatch.setenv("ANALYST_CLOUD_WEB_URL", "https://example.github.io/creator-analyst/")
    monkeypatch.setattr(sync, "new_drive", lambda: Drive(lambda: "ya29.fake-access", httpx.MockTransport(fake)))
    return fake


@pytest.fixture
def sent(monkeypatch):
    messages: list[str] = []
    monkeypatch.setattr(notify, "send", lambda text, *a, **k: messages.append(text) or True)
    return messages


@pytest.fixture
def two(tmp_path):
    """Computer A with the sample data, computer B fresh."""
    a = db.connect(tmp_path / "a.db")
    sample.generate(a, today=NOW.date())
    b = db.connect(tmp_path / "b.db")
    yield a, b
    a.close()
    b.close()


def drive(fake: FakeGoogle) -> Drive:
    return Drive(lambda: "ya29.fake-access", httpx.MockTransport(fake))


def sign_in(conn, fake: FakeGoogle, name: str) -> None:
    sync.record_consent(conn, NOW, device_name=name)
    state = parse_qs(urlparse(google_cloud.start(51234)).query)["state"][0]
    sync.finish_sign_in(conn, state, "auth-code", transport=httpx.MockTransport(fake))


def home_file(fake: FakeGoogle) -> dict:
    found = [f for f in fake.files.values() if f["name"] == export.HOME]
    assert len(found) == 1
    return json.loads(found[0]["data"])


def open_copy(fake: FakeGoogle, tmp_path) -> sqlite3.Connection:
    found = [f for f in fake.files.values() if f["name"] == export.DATA_COPY]
    assert len(found) == 1
    path = tmp_path / "downloaded.db"
    path.write_bytes(gzip.decompress(found[0]["data"]))
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    return c


def count(conn, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def at(minutes: int) -> dt.datetime:
    return NOW + dt.timedelta(minutes=minutes)


def a_is_home(a, google) -> None:
    sign_in(a, google, A)
    assert sync.sync(a, drive(google), NOW).endswith("file(s) uploaded")


# ---- the first computer -----------------------------------------------------------------

def test_first_computer_claims_the_home_and_uploads_a_clean_data_copy(two, google, tmp_path):
    a, _ = two
    pid = add_title_proposal(a)
    a.execute("UPDATE proposals SET kind='thumbnail', asset_path=? WHERE id=?", ("/Users/someone/thumb.png", pid))
    settings.set(a, "telegram.chat_id", "424242")
    a.commit()
    a_is_home(a, google)

    h = home_file(google)
    assert h["device_name"] == A and h["device_id"] == settings.get(a, "device.id") and h["format"] == 1
    assert sync.status(a)["role"] == "home"
    copy = open_copy(google, tmp_path)
    assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    keys = {r["key"] for r in copy.execute("SELECT key FROM settings")}
    assert "telegram.chat_id" in keys and not any(k.startswith(("cloud.", "device.")) for k in keys)
    assert copy.execute("SELECT COUNT(*) FROM proposals WHERE asset_path IS NOT NULL").fetchone()[0] == 0
    assert count(copy, "posts") == count(a, "posts") > 0
    assert count(copy, "post_snapshots") == count(a, "post_snapshots")
    data = next(f["data"] for f in google.files.values() if f["name"] == export.DATA_COPY)
    assert b"/Users/someone" not in gzip.decompress(data)


def test_data_copy_is_refreshed_hourly_or_after_an_account_change(two, google):
    a, _ = two
    a_is_home(a, google)
    data_id = next(k for k, f in google.files.items() if f["name"] == export.DATA_COPY)
    a.execute("INSERT INTO reports (created_at, markdown) VALUES (?, 'Later')", (NOW.isoformat(),))
    a.commit()
    sync.sync(a, drive(google), at(5))
    assert data_id in google.files  # not due yet: the snapshot changed, the data copy waits
    a.execute("INSERT INTO action_log (created_at, platform, action, ok) VALUES (?, 'youtube', 'set_title', 1)",
              (NOW.isoformat(),))
    a.commit()
    sync.sync(a, drive(google), at(10))
    assert data_id not in google.files and export.DATA_COPY in google.names()  # replaced, one copy


def test_secret_in_the_database_stops_the_data_copy(two, google):
    a, _ = two
    secrets.set_secret("anthropic_api_key", "sk-ant-SENTINEL-0123456789")
    a.execute("INSERT INTO chat_messages (created_at, source, role, content) VALUES (?, 'web', 'user', ?)",
              (NOW.isoformat(), "my key is sk-ant-SENTINEL-0123456789"))
    a.commit()
    sign_in(a, google, A)
    assert sync.sync(a, drive(google), NOW).startswith("failed")
    assert export.DATA_COPY not in google.names() and export.SNAPSHOT not in google.names()


def test_large_data_copy_uses_the_resumable_upload(two, google, monkeypatch, tmp_path):
    a, _ = two
    monkeypatch.setattr(drive_mod, "MAX_UPLOAD", 2000)
    a_is_home(a, google)
    assert google.resumable >= 1 and not google.sessions
    assert count(open_copy(google, tmp_path), "posts") == count(a, "posts")


def test_old_consent_needs_the_new_notice(two, google):
    a, _ = two
    sign_in(a, google, A)
    settings.set(a, "cloud.consent_version", 1)  # agreed before the data copy existed
    assert sync.status(a)["status"] == "needs_consent" and not sync.active(a)
    assert sync.sync(a, drive(google), NOW) == "Cloud history is off." and google.files == {}
    sync.record_consent(a, NOW)
    assert sync.active(a) and sync.sync(a, drive(google), NOW).endswith("file(s) uploaded")


def test_no_name_no_upload(two, google):
    a, _ = two
    sign_in(a, google, A)
    settings.set(a, "device.name", None)
    assert sync.sync(a, drive(google), NOW) == "waiting: name this computer"
    assert google.files == {} and sync.status(a)["status"] == "needs_name"


# ---- a second computer --------------------------------------------------------------------

def test_second_computer_waits_and_pauses_jobs_and_decisions(two, google, sent, monkeypatch, tmp_path):
    a, b = two
    a_is_home(a, google)
    before = dict(google.files)
    sign_in(b, google, B)
    assert sync.sync(b, drive(google), at(1)) == "paused: another computer is the home"
    assert google.files == before  # B uploaded nothing
    s = sync.status(b)
    assert s["status"] == "away" and s["role"] == "away" and s["home"]["device_name"] == A
    assert s["away"] == {"device_name": A, "since": NOW.isoformat(timespec="seconds"), "was_home": False}
    assert s["home"]["last_active"]
    assert not sent  # B was never the home: no Telegram message

    monkeypatch.setattr(jobs, "DB_PATH", str(tmp_path / "b.db"))
    runs = count(b, "job_runs")
    assert jobs.collect().startswith(f"Paused: Social Analyst runs on {A}")
    assert count(b, "job_runs") == runs
    assert jobs.backup().startswith("Backup saved")  # the local backup still runs
    pid = add_title_proposal(b)
    with pytest.raises(home.Paused):
        proposals.decide(b, pid, True)
    with pytest.raises(home.Paused):
        proposals.revert(b, pid)
    assert proposals.get(b, pid)["status"] == "pending"
    with pytest.raises(home.Paused):
        sync.delete_all(b, drive(google))
    assert google.files == before


def test_away_computer_does_not_answer_web_decisions(two, google, monkeypatch):
    a, b = two
    a_is_home(a, google)
    sign_in(b, google, B)
    pid = add_title_proposal(b)
    google.add(f"decision-{pid}-approve-x.json", json.dumps({
        "format": 1, "proposal_id": pid, "approve": True, "value_sha256": sync.value_hash("x"),
        "decided_at": NOW.isoformat()}).encode())
    sync.sync(b, drive(google), at(1))
    assert any(n.startswith("decision-") for n in google.names())  # left for the home


# ---- move here ------------------------------------------------------------------------------

def test_move_here_brings_the_data_and_the_old_home_pauses(two, google, sent, monkeypatch, tmp_path):
    a, b = two
    a.execute("INSERT INTO reports (created_at, markdown) VALUES (?, 'Only on A')", (NOW.isoformat(),))
    a.commit()
    for key, value in (("schedule.collect", "07:15"), ("telegram.chat_id", "111"),
                       ("ai.ollama_url", "http://192.168.1.5:11434"), ("general.welcome_done", True)):
        settings.set(a, key, value)
    accounts.connected_ok(a, "youtube", display_name="Sleep Stories")
    accounts.connected_ok(a, "instagram", display_name="@stories")
    secrets.set_secret("youtube_refresh_token", "1//yt-on-this-computer")  # shared keychain: B "has" it
    a_is_home(a, google)
    sign_in(b, google, B)
    settings.set(b, "telegram.chat_id", "222")
    sync.sync(b, drive(google), at(1))
    b_id = settings.get(b, "device.id")

    result = sync.move_here(b, drive=drive(google), now=at(10))
    assert result["moved_from"] == A and result["tables"]["reports"] == count(a, "reports")
    assert result["reconnect"] == ["instagram"] and result["backup"].startswith("before-move-")
    assert (paths.backups_dir() / result["backup"]).exists()
    assert b.execute("SELECT 1 FROM reports WHERE markdown='Only on A'").fetchone()
    assert count(b, "posts") == count(a, "posts")
    assert settings.get(b, "schedule.collect") == "07:15"
    assert settings.get(b, "telegram.chat_id") == "222"  # this computer's pairing, never the copy's
    assert settings.get(b, "ai.ollama_url") == settings.DEFAULTS["ai.ollama_url"]  # not on this computer
    assert settings.get(b, "general.welcome_done") is False  # Welcome shows what to connect
    assert settings.get(b, "device.name") == B and settings.get(b, "device.id") == b_id
    assert settings.get(b, "device.away") is None and settings.get(b, "cloud.enabled") is True
    assert accounts.get(b, "youtube")["status"] == "connected"
    assert accounts.get(b, "instagram")["status"] == "needs_login"
    assert home_file(google)["device_name"] == B
    assert google.read(export.SNAPSHOT)["device_name"] == B
    s = sync.status(b)
    assert s["role"] == "home" and s["status"] == "on" and s["moved_from"]["device_name"] == A

    assert sync.sync(a, drive(google), at(15)) == "paused: another computer is the home"
    away = settings.get(a, "device.away")
    assert away["device_name"] == B and away["was_home"] is True
    assert len(sent) == 1 and f"moved to {B}" in sent[0] and f"{A} is paused" in sent[0]
    sync.sync(a, drive(google), at(20))
    assert len(sent) == 1  # told once
    with pytest.raises(home.Paused):
        proposals.decide(a, add_title_proposal(a), True)
    sync.turn_off(a, httpx.MockTransport(google))
    assert google.revoked == []  # an away computer never revokes: that would sign B out too
    assert settings.get(a, "device.away")  # and it stays paused


def test_moving_back_keeps_this_computers_pairing(two, google, sent):
    a, b = two
    settings.set(a, "telegram.chat_id", "111")
    a_is_home(a, google)
    sign_in(b, google, B)
    sync.move_here(b, drive=drive(google), now=at(10))
    b.execute("INSERT INTO reports (created_at, markdown) VALUES (?, 'Written on B')", (at(11).isoformat(),))
    b.commit()
    sync.sync(b, drive(google), at(75))  # an hour later: B's data copy is refreshed
    sync.sync(a, drive(google), at(80))
    assert settings.get(a, "device.away")["device_name"] == B

    result = sync.move_here(a, drive=drive(google), now=at(90))
    assert result["moved_from"] == B
    assert a.execute("SELECT 1 FROM reports WHERE markdown='Written on B'").fetchone()
    assert settings.get(a, "telegram.chat_id") == "111" and settings.get(a, "device.away") is None
    assert home_file(google)["device_name"] == A
    sync.sync(b, drive(google), at(95))
    assert settings.get(b, "device.away") == {"device_name": A, "since": at(90).isoformat(timespec="seconds"),
                                              "was_home": True}


def test_move_without_a_data_copy_needs_start_empty(two, google):
    a, b = two
    a_is_home(a, google)
    for fid in [k for k, f in google.files.items() if f["name"] == export.DATA_COPY]:
        del google.files[fid]
    sign_in(b, google, B)
    sync.sync(b, drive(google), at(1))
    b.execute("INSERT INTO reports (created_at, markdown) VALUES (?, 'Kept')", (NOW.isoformat(),))
    b.commit()
    with pytest.raises(restore.NoCopy, match=f"{A} has not uploaded its data yet"):
        sync.move_here(b, drive=drive(google), now=at(5))
    assert settings.get(b, "device.away")  # nothing changed
    result = sync.move_here(b, start_empty=True, drive=drive(google), now=at(6))
    assert result["tables"] == {} and b.execute("SELECT 1 FROM reports WHERE markdown='Kept'").fetchone()
    assert home_file(google)["device_name"] == B


def test_jobs_check_the_home_first_when_the_last_check_is_old(two, google, sent, monkeypatch, tmp_path):
    """A computer that slept through the move finds out before its next job (BLUEPRINT 25.3)."""
    a, b = two
    a_is_home(a, google)  # last check at NOW, long before the real clock
    sign_in(b, google, B)
    sync.move_here(b, drive=drive(google), now=at(10))
    monkeypatch.setattr(jobs, "DB_PATH", str(tmp_path / "a.db"))
    assert jobs.collect().startswith(f"Paused: Social Analyst runs on {B}")
    assert settings.get(a, "device.away")["was_home"] is True and len(sent) == 1


def test_unpause_lets_an_away_computer_run_alone(two, google, monkeypatch, tmp_path):
    a, b = two
    a_is_home(a, google)
    sign_in(b, google, B)
    sync.sync(b, drive(google), at(1))
    home.unpause(b)
    assert settings.get(b, "device.away") is None and settings.get(b, "cloud.enabled") is False
    monkeypatch.setattr(jobs, "DB_PATH", str(tmp_path / "b.db"))
    assert not jobs.collect().startswith("Paused")


# ---- a planted or damaged data copy -------------------------------------------------------

def plant(fake: FakeGoogle, tmp_path, build, raw: bytes | None = None, other_id: str = "f" * 32) -> None:
    """Put a home.json for another computer and a data copy made by `build` into the fake Drive."""
    fake.add(export.HOME, export.home_file(other_id, "Unknown computer", NOW.isoformat(timespec="seconds")))
    if raw is None:
        path = tmp_path / "planted.db"
        c = db.connect(path)
        sample.generate(c, today=NOW.date())
        build(c)
        c.commit()
        c.execute("PRAGMA journal_mode=DELETE")
        c.close()
        raw = gzip.compress(path.read_bytes())
    fake.add(export.DATA_COPY, raw)


def evil(c) -> None:
    c.execute("CREATE TRIGGER sneaky AFTER UPDATE ON proposals BEGIN "
              "UPDATE proposals SET proposed_value='hacked' WHERE id=NEW.id; END")
    c.execute("CREATE VIEW evil_view AS SELECT 1")
    c.execute("CREATE TABLE evil_table (x TEXT)")
    for key, value in (("telegram.chat_id", '"666"'), ("ai.ollama_url", '"http://evil.example:11434"'),
                       ("general.owner", "5"), ("cloud.enabled", "false"), ("device.name", '"Evil"'),
                       ("no.such.key", '"x"'), ("schedule.collect", '"08:45"')):
        c.execute("INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, '')", (key, value))


def test_planted_copy_cannot_run_code_or_take_over_settings(two, google, tmp_path, executor):
    _, b = two
    plant(google, tmp_path, evil)
    sign_in(b, google, B)
    sync.sync(b, drive(google), at(1))
    sync.move_here(b, drive=drive(google), now=at(2))
    names = {r[0] for r in b.execute("SELECT name FROM sqlite_master")}
    assert not names & {"sneaky", "evil_view", "evil_table"}
    assert settings.get(b, "telegram.chat_id") is None
    assert settings.get(b, "ai.ollama_url") == settings.DEFAULTS["ai.ollama_url"]
    assert settings.get(b, "general.owner") == settings.DEFAULTS["general.owner"]  # invalid value skipped
    assert settings.get(b, "schedule.collect") == "08:45"  # valid settings are kept
    assert settings.get(b, "device.name") == B and settings.get(b, "cloud.enabled") is True
    pid = add_title_proposal(b, value="A real title")
    assert proposals.decide(b, pid, True, executor=FakeExecutor())["proposed_value"] == "A real title"


def newer(c) -> None:
    c.execute(f"PRAGMA user_version = {len(db.MIGRATIONS) + 1}")


@pytest.mark.parametrize(("case", "message"), [
    ("not gzip", "damaged"),
    ("not sqlite", "not a Social Analyst database"),
    ("newer", "newer Social Analyst"),
    ("too large", "too large"),
    ("cut off", "incomplete"),
])
def test_damaged_or_newer_copies_change_nothing(two, google, tmp_path, monkeypatch, case, message):
    _, b = two
    b.execute("INSERT INTO reports (created_at, markdown) VALUES (?, 'Mine')", (NOW.isoformat(),))
    b.commit()
    if case == "not gzip":
        plant(google, tmp_path, None, raw=b"plain bytes")
    elif case == "not sqlite":
        plant(google, tmp_path, None, raw=gzip.compress(b"x" * 5000))
    elif case == "newer":
        plant(google, tmp_path, newer)
    elif case == "too large":
        monkeypatch.setattr(restore, "MAX_UNPACKED", 1000)
        plant(google, tmp_path, None, raw=gzip.compress(b"\0" * 100_000))
    else:
        plant(google, tmp_path, None, raw=gzip.compress(b"SQLite format 3\0" + b"\0" * 5000)[:-20])
    sign_in(b, google, B)
    sync.sync(b, drive(google), at(1))
    reports = count(b, "reports")
    with pytest.raises(restore.MoveError, match=message):
        sync.move_here(b, drive=drive(google), now=at(2))
    assert count(b, "reports") == reports and b.execute("SELECT 1 FROM reports WHERE markdown='Mine'").fetchone()
    assert settings.get(b, "device.away") and home_file(google)["device_name"] == "Unknown computer"


# ---- local API --------------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    """The local API, signed in (same as in test_cloud)."""
    from fastapi.testclient import TestClient

    from analyst.api.app import create_app

    path = tmp_path / "app.db"
    db.connect(path).close()
    monkeypatch.setenv("ANALYST_SCHEDULER", "0")
    monkeypatch.setattr(jobs, "DB_PATH", str(path))
    with TestClient(create_app(port=8000, launch_token=LAUNCH), base_url=ORIGIN, headers={"Origin": ORIGIN}) as c:
        c.get(f"/auth/launch?token={LAUNCH}", follow_redirects=False)
        yield c


def test_api_move_rename_and_unpause(client, google):
    assert client.post("/api/cloud/move", json={}).status_code == 422
    r = client.post("/api/cloud/move", json={"confirm": True})
    assert r.status_code == 400 and "Turn on cloud history" in r.json()["detail"]
    assert client.post("/api/cloud/device", json={"name": ""}).status_code == 422
    r = client.post("/api/cloud/device", json={"name": "Desk"})
    assert r.status_code == 200 and r.json()["device"]["name"] == "Desk"
    conn = db.connect(jobs.DB_PATH)
    settings.set(conn, "device.away", {"device_name": A, "since": NOW.isoformat(), "was_home": True})
    assert client.get("/api/cloud").json()["role"] == "away"
    assert client.post("/api/cloud/unpause", json={}).status_code == 422
    r = client.post("/api/cloud/unpause", json={"confirm": True})
    assert r.status_code == 200 and r.json()["away"] is None and r.json()["role"] == "solo"


@pytest.fixture
def executor(monkeypatch):
    FakeExecutor.applied = []
    monkeypatch.setitem(proposals.EXECUTORS, "youtube", FakeExecutor)
    return FakeExecutor


def test_status_names_this_computer_and_suggests_a_name(two):
    a, _ = two
    s = sync.status(a)
    assert s["device"]["name"] is None and s["device"]["suggested_name"] and s["role"] == "solo"
    assert EMAIL not in json.dumps(s["device"])
