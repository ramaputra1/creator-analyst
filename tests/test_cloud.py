"""M9: cloud history in the user's Google Drive app folder (BLUEPRINT section 24).

A fake Google (token endpoint + Drive v3) runs inside httpx.MockTransport: no test calls the network
(AGENTS.md hard rule 8)."""

import base64
import datetime as dt
import gzip
import hashlib
import json
from typing import ClassVar
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from analyst import db, notify, proposals, sample, secrets, settings
from analyst.actions.base import ApplyResult
from analyst.actions.youtube import YouTubeExecutor
from analyst.cloud import export, sync
from analyst.cloud.drive import Drive
from analyst.oauth import google_cloud

NOW = dt.datetime(2026, 12, 23, 9, 0, tzinfo=dt.UTC)
EMAIL = "someone@example.com"
DEVICE = "Test Mac"


class FakeGoogle:
    """The token endpoint, the revoke endpoint, and the Drive v3 calls the app uses."""

    def __init__(self):
        self.files: dict[str, dict] = {}  # id -> {name, data, modified}
        self.calls: list[tuple[str, str]] = []
        self.full = False
        self.token_error: str | None = None
        self.granted = google_cloud.SCOPE
        self.revoked: list[str] = []
        self.token_requests: list[dict] = []
        self.sessions: dict[str, dict] = {}  # resumable upload sessions
        self.resumable = 0
        self._n = 0
        self._clock = 0

    def add(self, name: str, data: bytes) -> str:
        self._n += 1
        self._clock += 1
        fid = f"f{self._n}"
        when = dt.datetime(2026, 12, 23, 9, 0, tzinfo=dt.UTC) + dt.timedelta(seconds=self._clock)
        self.files[fid] = {"name": name, "data": data, "modified": when.strftime("%Y-%m-%dT%H:%M:%SZ")}
        return fid

    def names(self) -> list[str]:
        return sorted(f["name"] for f in self.files.values())

    def read(self, name: str) -> dict:
        found = [f for f in self.files.values() if f["name"] == name]
        assert len(found) == 1, f"{name}: {len(found)} copies"
        return json.loads(gzip.decompress(found[0]["data"]))

    def _meta(self, fid: str) -> dict:
        f = self.files[fid]
        return {"id": fid, "name": f["name"], "size": str(len(f["data"])), "modifiedTime": f["modified"]}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        self.calls.append((request.method, url.path))
        if url.host == "oauth2.googleapis.com":
            form = parse_qs(request.content.decode())
            if url.path == "/revoke":
                self.revoked.append(form["token"][0])
                return httpx.Response(200)
            self.token_requests.append({k: v[0] for k, v in form.items()})
            if self.token_error:
                return httpx.Response(400, json={"error": self.token_error})
            body = {"access_token": "ya29.fake-access", "expires_in": 3599, "scope": self.granted,
                    "token_type": "Bearer"}
            if form["grant_type"][0] == "authorization_code":
                body["refresh_token"] = "1//fake-refresh-token"
            return httpx.Response(200, json=body)

        assert request.headers["Authorization"].startswith("Bearer "), "Drive calls need the access token"
        path = url.path
        if path == "/drive/v3/about":
            assert url.params["fields"]
            return httpx.Response(200, json={"user": {"emailAddress": EMAIL, "displayName": "Someone"}})
        if path == "/drive/v3/files" and request.method == "GET":
            assert url.params["spaces"] == "appDataFolder"
            return httpx.Response(200, json={"files": [self._meta(fid) for fid in self.files]})
        if path == "/upload/drive/v3/files" and self.full:
            return httpx.Response(403, json={"error": {"code": 403, "message": "quota", "errors": [
                {"domain": "usageLimits", "reason": "storageQuotaExceeded", "message": "quota"}]}})
        if path == "/upload/drive/v3/files" and request.method == "POST" and url.params["uploadType"] == "resumable":
            meta = json.loads(request.content)
            assert meta["parents"] == ["appDataFolder"]
            assert int(request.headers["X-Upload-Content-Length"]) > 0
            sid = f"s{len(self.sessions) + self.resumable}"
            self.sessions[sid] = meta
            self.resumable += 1
            return httpx.Response(200, headers={
                "Location": f"https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&upload_id={sid}"})
        if path == "/upload/drive/v3/files" and request.method == "PUT":
            meta = self.sessions.pop(url.params["upload_id"])
            return httpx.Response(200, json=self._meta(self.add(meta["name"], request.content)))
        if path == "/upload/drive/v3/files" and request.method == "POST":
            assert url.params["uploadType"] == "multipart"
            boundary = request.headers["Content-Type"].split("boundary=")[1]
            parts = request.content.split(f"--{boundary}".encode())
            meta = json.loads(parts[1].split(b"\r\n\r\n", 1)[1].rstrip(b"\r\n"))
            data = parts[2].split(b"\r\n\r\n", 1)[1][:-2]  # strip the CRLF before the closing boundary
            assert meta["parents"] == ["appDataFolder"]
            return httpx.Response(200, json=self._meta(self.add(meta["name"], data)))
        if path.startswith("/drive/v3/files/"):
            fid = path.rsplit("/", 1)[1]
            if fid not in self.files:
                return httpx.Response(404, json={"error": {"code": 404, "message": "File not found"}})
            if request.method == "DELETE":
                del self.files[fid]
                return httpx.Response(204)
            assert url.params["alt"] == "media"
            return httpx.Response(200, content=self.files[fid]["data"])
        raise AssertionError(f"unexpected call {request.method} {url}")


@pytest.fixture
def google(monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setenv("ANALYST_CLOUD_CLIENT_ID", "test-client.apps.googleusercontent.com")
    monkeypatch.setenv("ANALYST_CLOUD_CLIENT_SECRET", "test-desktop-secret")
    monkeypatch.setenv("ANALYST_CLOUD_WEB_URL", "https://example.github.io/creator-analyst/")
    monkeypatch.setattr(sync, "new_drive", lambda: Drive(lambda: "ya29.fake-access", httpx.MockTransport(fake)))
    return fake


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    sample.generate(c, today=NOW.date())
    return c


def drive(fake: FakeGoogle) -> Drive:
    return Drive(lambda: "ya29.fake-access", httpx.MockTransport(fake))


def turn_on(conn, fake: FakeGoogle):
    """Consent + sign-in through the real login code, against the fake Google."""
    sync.record_consent(conn, NOW, device_name=DEVICE)
    url = google_cloud.start(51234)
    state = parse_qs(urlparse(url).query)["state"][0]
    return sync.finish_sign_in(conn, state, "auth-code", transport=httpx.MockTransport(fake))


class FakeExecutor:
    """Stands in for YouTube: records what it was asked to apply."""

    platform = "youtube"
    supported = YouTubeExecutor.supported
    revertible = YouTubeExecutor.revertible
    applied: ClassVar[list[int]] = []

    def current_value(self, post_id, kind):
        return None

    def apply(self, p):
        FakeExecutor.applied.append(p["id"])
        return ApplyResult(True, p["current_value"], p["proposed_value"], "Changed.")

    def revert(self, action):
        return ApplyResult(True, action["after_value"], action["before_value"], "Reverted.")


@pytest.fixture
def executor(monkeypatch):
    FakeExecutor.applied = []
    monkeypatch.setitem(proposals.EXECUTORS, "youtube", FakeExecutor)
    return FakeExecutor


def add_title_proposal(conn, value="Calm Bible Story for Deep Sleep", post_id="L09") -> int:
    cur = conn.execute(
        "INSERT INTO proposals (created_at, platform, post_id, kind, current_value, proposed_value, reason) "
        "VALUES (?, 'youtube', ?, 'title', 'Old title', ?, 'test')", (NOW.isoformat(), post_id, value))
    conn.commit()
    return cur.lastrowid


def decision(fake, pid, approve=True, value="Calm Bible Story for Deep Sleep", at=NOW, **extra):
    body = {"format": 1, "proposal_id": pid, "approve": approve,
            "value_sha256": hashlib.sha256(value.encode()).hexdigest(),
            "decided_at": at.isoformat().replace("+00:00", "Z"), **extra}
    return fake.add(f"decision-{pid}-abc123.json", json.dumps(body).encode())


# ---- client and sign-in ------------------------------------------------------------

def test_no_client_means_not_available(conn, tmp_path, monkeypatch):
    assert google_cloud.client() is None
    assert sync.status(conn)["available"] is False
    with pytest.raises(google_cloud.LoginError, match="not available"):
        google_cloud.start(51234)
    # a client file written by the sidecar build is read too
    path = tmp_path / "cloud_client.json"
    path.write_text(json.dumps({"client_id": "abc.apps.googleusercontent.com", "client_secret": "s",
                                "web_url": "https://example.github.io/x/"}))
    monkeypatch.setattr(google_cloud, "CLIENT_FILE", path)
    assert google_cloud.client() == google_cloud.Client("abc.apps.googleusercontent.com", "s",
                                                        "https://example.github.io/x/")


def test_start_url_asks_only_for_the_app_folder_with_pkce(google):
    url = urlparse(google_cloud.start(51234))
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert f"{url.scheme}://{url.netloc}{url.path}" == google_cloud.AUTH_URL
    assert q["scope"] == "https://www.googleapis.com/auth/drive.appdata"
    assert q["redirect_uri"] == "http://127.0.0.1:51234/oauth/google-cloud/callback"
    assert q["code_challenge_method"] == "S256" and q["access_type"] == "offline"
    verifier = google_cloud._pending[q["state"]].verifier
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert q["code_challenge"] == expected and 43 <= len(verifier) <= 128


def test_sign_in_keeps_refresh_token_in_keychain_and_turns_on(conn, google):
    assert turn_on(conn, google) == EMAIL
    assert secrets.get_secret("google_cloud_refresh_token") == "1//fake-refresh-token"
    exchange = google.token_requests[0]
    assert exchange["grant_type"] == "authorization_code" and exchange["code_verifier"]
    assert exchange["client_secret"] == "test-desktop-secret"
    s = sync.status(conn)
    assert s["enabled"] and s["account"] == EMAIL and s["status"] == "on"
    assert s["web_url"] == "https://example.github.io/creator-analyst/"
    # the token never lands in the settings table
    assert "fake-refresh" not in json.dumps(settings.all(conn)) and "ya29" not in json.dumps(settings.all(conn))


def test_sign_in_refused_without_consent_or_scope(conn, google):
    url = google_cloud.start(51234)
    state = parse_qs(urlparse(url).query)["state"][0]
    with pytest.raises(google_cloud.LoginError, match="notice"):
        sync.finish_sign_in(conn, state, "code", transport=httpx.MockTransport(google))
    sync.record_consent(conn, NOW)
    google.granted = "openid"  # the user unticked the Drive box
    with pytest.raises(google_cloud.LoginError, match="app folder"):
        sync.finish_sign_in(conn, state, "code", transport=httpx.MockTransport(google))
    assert not secrets.get_secret("google_cloud_refresh_token")
    with pytest.raises(google_cloud.LoginError, match="expired or was already used"):
        sync.finish_sign_in(conn, state, "code", transport=httpx.MockTransport(google))


# ---- sync and export ----------------------------------------------------------------

def test_nothing_is_sent_without_consent(conn, google):
    secrets.set_secret("google_cloud_refresh_token", "1//x-refresh")
    settings.set(conn, "cloud.enabled", True)  # but cloud.consent_at is still empty
    assert sync.sync(conn, drive(google), NOW) == "Cloud history is off."
    assert google.calls == []


def test_first_sync_uploads_snapshot_and_history_then_skips_unchanged(conn, google):
    turn_on(conn, google)
    assert sync.sync(conn, drive(google), NOW).endswith("file(s) uploaded")
    assert google.names() == ["data.sqlite.gz", "history-2026.json.gz", "home.json", "snapshot.json.gz"]
    snap = google.read("snapshot.json.gz")
    assert snap["format"] == 1 and snap["account"] == EMAIL and snap["synced_at"] == "2026-12-23T09:00:00+00:00"
    assert snap["device_name"] == DEVICE
    base = {"/summary", "/daily?days=90", "/posts", "/reports", "/proposals", "/outcomes", "/chat"}
    assert base <= set(snap["views"])
    assert all(k in base or (k.startswith("/proposals/") and k.endswith("/history")) for k in snap["views"])
    assert snap["views"]["/proposals"] and all("asset_path" not in p for p in snap["views"]["/proposals"])
    history = google.read("history-2026.json.gz")
    assert set(history["tables"]) == set(export.HISTORY_COLUMNS)
    for table, (_, columns) in export.HISTORY_COLUMNS.items():
        assert all(set(row) == set(columns) for row in history["tables"][table])

    uploads = len([c for c in google.calls if c[1].startswith("/upload/")])
    assert sync.sync(conn, drive(google), NOW + dt.timedelta(minutes=5)) == "0 decision(s) applied, 0 file(s) uploaded"
    assert len([c for c in google.calls if c[1].startswith("/upload/")]) == uploads
    status = sync.status(conn)
    assert status["status"] == "on" and status["used_bytes"] > 0


def test_a_change_uploads_a_new_copy_and_deletes_the_old_one(conn, google):
    turn_on(conn, google)
    sync.sync(conn, drive(google), NOW)
    conn.execute("INSERT INTO reports (created_at, markdown) VALUES (?, 'New report')", (NOW.isoformat(),))
    conn.commit()
    assert sync.sync(conn, drive(google), NOW).endswith("2 file(s) uploaded")  # the data copy waits an hour
    assert google.names() == ["data.sqlite.gz", "history-2026.json.gz", "home.json",
                              "snapshot.json.gz"]  # one copy each, no revisions
    assert google.read("snapshot.json.gz")["views"]["/reports"][0]["markdown"] == "New report"


def test_leftover_copies_are_cleaned_up(conn, google):
    turn_on(conn, google)
    sync.sync(conn, drive(google), NOW)
    old = next(fid for fid, f in google.files.items() if f["name"] == "snapshot.json.gz")
    google.add("snapshot.json.gz", google.files[old]["data"])  # newer duplicate, as after a crash
    sync.sync(conn, drive(google), NOW)
    assert google.names().count("snapshot.json.gz") == 1 and old not in google.files


def test_export_never_contains_a_secret(conn, google):
    turn_on(conn, google)
    for name in secrets.NAMES:
        if name != "google_cloud_refresh_token":
            secrets.set_secret(name, f"SENTINEL-{name}-0123456789")
    sync.sync(conn, drive(google), NOW)
    assert "data.sqlite.gz" in google.names()
    for f in google.files.values():
        raw = gzip.decompress(f["data"]) if f["data"][:2] == b"\x1f\x8b" else f["data"]
        assert b"SENTINEL" not in raw
        assert b"fake-refresh" not in raw
    # a secret that ends up in stored text (here a report) stops every upload
    conn.execute("INSERT INTO reports (created_at, markdown) VALUES (?, ?)",
                 (NOW.isoformat(), "oops SENTINEL-telegram_bot_token-0123456789"))
    conn.commit()
    before = {fid: f["data"] for fid, f in google.files.items()}
    result = sync.sync(conn, drive(google), NOW)
    assert result.startswith("failed") and "nothing was uploaded" in result
    assert {fid: f["data"] for fid, f in google.files.items()} == before
    assert sync.status(conn)["status"] == "error"


# ---- decisions from the web page ------------------------------------------------------

def test_approval_from_the_web_goes_through_decide(conn, google, executor):
    turn_on(conn, google)
    pid = add_title_proposal(conn)
    decision(google, pid)
    assert sync.sync(conn, drive(google), NOW).startswith("1 decision(s) applied")
    p = proposals.get(conn, pid)
    assert p["status"] == "executed" and p["approved_via"] == "cloud" and executor.applied == [pid]
    log = conn.execute("SELECT approved_via FROM action_log WHERE proposal_id=?", (pid,)).fetchone()
    assert log["approved_via"] == "cloud"
    assert not any(n.startswith("decision-") for n in google.names())  # handled files are deleted
    snap = google.read("snapshot.json.gz")
    assert next(x for x in snap["views"]["/proposals"] if x["id"] == pid)["status"] == "executed"


def test_rejection_from_the_web(conn, google, executor):
    turn_on(conn, google)
    pid = add_title_proposal(conn)
    decision(google, pid, approve=False)
    sync.sync(conn, drive(google), NOW)
    assert proposals.get(conn, pid)["status"] == "rejected" and executor.applied == []


@pytest.mark.parametrize(("case", "note"), [
    ("edited", "edited in the app"),
    ("not_pending", "already rejected"),
    ("too_old", "older than 14 days"),
    ("unknown", "no longer in the app"),
])
def test_decisions_that_are_not_applied_leave_a_note(conn, google, executor, case, note):
    turn_on(conn, google)
    pid = add_title_proposal(conn)
    if case == "edited":
        decision(google, pid, value="The value the page showed before an edit")
    elif case == "not_pending":
        proposals.decide(conn, pid, False, now=NOW)
        decision(google, pid)
    elif case == "too_old":
        decision(google, pid, at=NOW - dt.timedelta(days=15))
    else:
        pid = 99999
        decision(google, pid)
    sync.sync(conn, drive(google), NOW)
    assert executor.applied == []
    notes = google.read("snapshot.json.gz")["decision_notes"]
    assert note in notes[str(pid)]["message"]
    assert not any(n.startswith("decision-") for n in google.names())


def test_whop_clip_stays_blocked_when_approved_from_the_web(conn, google, executor):
    turn_on(conn, google)
    conn.execute("UPDATE posts SET campaign_id='C1' WHERE post_id='L09'")
    pid = add_title_proposal(conn)
    decision(google, pid)
    sync.sync(conn, drive(google), NOW)
    p = proposals.get(conn, pid)
    assert p["status"] == "failed" and "Whop campaign" in p["result"] and executor.applied == []


@pytest.mark.parametrize("body", [
    b"not json",
    json.dumps({"format": 1, "proposal_id": "5", "approve": True, "value_sha256": "0" * 64,
                "decided_at": "2026-12-23T09:00:00Z"}).encode(),  # id as a string
    json.dumps({"format": 2, "proposal_id": 5, "approve": True, "value_sha256": "0" * 64,
                "decided_at": "2026-12-23T09:00:00Z"}).encode(),
    json.dumps({"format": 1, "proposal_id": 5, "approve": True, "value_sha256": "0" * 64,
                "decided_at": "2026-12-23T09:00:00Z", "proposed_value": "sneaky edit"}).encode(),
    b"{" + b" " * 5000 + b"}",
])
def test_malformed_decision_files_are_deleted_and_ignored(conn, google, executor, body):
    turn_on(conn, google)
    google.add("decision-5-x.json", body)
    sync.sync(conn, drive(google), NOW)
    assert executor.applied == [] and not any(n.startswith("decision-") for n in google.names())


# ---- Drive full, sign-in expired, turn off, delete -------------------------------------------------

def test_drive_full_pauses_keeps_local_data_and_retries_later(conn, google, monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "send", lambda text, **kw: sent.append(text) or True)
    turn_on(conn, google)
    google.full = True
    assert sync.sync(conn, drive(google), NOW) == "paused: Google Drive is full"
    s = sync.status(conn)
    assert s["status"] == "full" and "Drive is full" in s["last_error"]
    assert conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0] > 0  # nothing local touched
    calls = len(google.calls)
    assert sync.sync(conn, drive(google), NOW + dt.timedelta(hours=1)) == "paused: Google Drive is full"
    assert len(google.calls) == calls  # no Drive call while paused
    sync.sync(conn, drive(google), NOW + dt.timedelta(hours=7))  # still full: one more try
    assert len(google.calls) > calls and len(sent) == 1  # Telegram told only once
    google.full = False
    sync.sync(conn, drive(google), NOW + dt.timedelta(hours=14))
    assert sync.status(conn)["status"] == "on" and "snapshot.json.gz" in google.names()


def test_revoked_sign_in_asks_to_sign_in_again(conn, google):
    turn_on(conn, google)
    google_cloud.forget_access_token()
    google.token_error = "invalid_grant"
    transport = httpx.MockTransport(google)
    real = Drive(lambda: google_cloud.access_token(transport), transport)
    assert sync.sync(conn, real, NOW) == "needs login"
    assert sync.status(conn)["status"] == "needs_login"


def test_turn_off_revokes_and_keeps_the_files(conn, google):
    turn_on(conn, google)
    sync.sync(conn, drive(google), NOW)
    sync.turn_off(conn, httpx.MockTransport(google))
    assert google.revoked == ["1//fake-refresh-token"]
    assert not secrets.get_secret("google_cloud_refresh_token")
    assert sync.status(conn)["status"] == "off" and google.names()
    assert sync.sync(conn, drive(google), NOW) == "Cloud history is off."


def test_delete_cloud_history_removes_every_file_and_the_consent(conn, google):
    turn_on(conn, google)
    sync.sync(conn, drive(google), NOW)
    google.add("decision-1-x.json", b"{}")
    assert sync.delete_all(conn, drive(google), httpx.MockTransport(google)) == 5  # 4 files + 1 decision
    assert google.files == {} and google.revoked
    assert settings.get(conn, "cloud.consent_at") is None and not settings.get(conn, "cloud.enabled")


# ---- local API ----------------------------------------------------------------------

ORIGIN = "http://127.0.0.1:8000"
LAUNCH = "b" * 64


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "app.db"
    sample.generate(db.connect(path), today=dt.date.today())
    monkeypatch.setenv("ANALYST_SCHEDULER", "0")
    from analyst import jobs
    monkeypatch.setattr(jobs, "DB_PATH", str(path))
    from fastapi.testclient import TestClient

    from analyst.api.app import create_app
    with TestClient(create_app(port=8000, launch_token=LAUNCH), base_url=ORIGIN, headers={"Origin": ORIGIN}) as c:
        c.get(f"/auth/launch?token={LAUNCH}", follow_redirects=False)
        yield c


def test_api_start_needs_consent_and_a_client(client, monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)
    assert client.get("/api/cloud").json()["available"] is False
    assert client.post("/api/cloud/start", json={}).status_code == 422
    assert client.post("/api/cloud/start", json={"consent": True}).status_code == 400
    monkeypatch.setenv("ANALYST_CLOUD_CLIENT_ID", "x.apps.googleusercontent.com")
    r = client.post("/api/cloud/start", json={"consent": True})
    assert r.status_code == 400 and "name" in r.json()["detail"]  # this computer needs a name (25.1)
    assert client.post("/api/cloud/start", json={"consent": True, "device_name": "x" * 61}).status_code == 422
    r = client.post("/api/cloud/start", json={"consent": True, "device_name": " Studio Mac "})
    assert r.status_code == 200 and r.json()["auth_url"].startswith(google_cloud.AUTH_URL) and opened
    status = client.get("/api/cloud").json()
    assert status["consent_at"] and status["consent_current"] and status["device"]["name"] == "Studio Mac"
    assert client.post("/api/cloud/sync").status_code == 400  # not signed in yet


def test_cloud_settings_cannot_be_set_through_put_settings(client):
    r = client.put("/api/settings", json={"cloud.enabled": True})
    assert r.status_code == 400 and "Cloud history" in r.json()["detail"]
    r = client.put("/api/settings", json={"cloud.consent_at": "2026-12-23T00:00:00+00:00"})
    assert r.status_code == 400
    for key, value in (("device.name", "Other"), ("device.away", None), ("cloud.consent_version", 2)):
        assert client.put("/api/settings", json={key: value}).status_code == 400, key
    assert client.get("/api/settings").json()["cloud.enabled"] is False


def test_delete_needs_confirmation(client):
    assert client.post("/api/cloud/delete", json={}).status_code == 422
    r = client.post("/api/cloud/delete", json={"confirm": True})
    assert r.status_code == 400 and "Sign in" in r.json()["detail"]
