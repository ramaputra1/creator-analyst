import datetime as dt
import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from analyst import accounts, db, sample, secrets, settings
from analyst.collectors import youtube
from analyst.oauth import google

ORIGIN = "http://127.0.0.1:8000"
CLIENT = json.dumps({"installed": {"client_id": "id.apps.googleusercontent.com", "client_secret": "cs",
                                   "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                                   "token_uri": "https://oauth2.googleapis.com/token"}})


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "app.db"
    sample.generate(db.connect(path), today=dt.date.today())
    monkeypatch.setenv("ANALYST_SCHEDULER", "0")
    from analyst import jobs
    monkeypatch.setattr(jobs, "DB_PATH", str(path))
    from fastapi.testclient import TestClient

    from analyst.api.app import create_app
    with TestClient(create_app(port=8000, launch_token="t" * 64), base_url=ORIGIN, headers={"Origin": ORIGIN}) as c:
        c.get(f"/auth/launch?token={'t' * 64}", follow_redirects=False)
        c.db = path
        yield c


# ---- settings ------------------------------------------------------------
def test_settings_get_and_put(client):
    s = client.get("/api/settings").json()
    assert s["general.language"] == "English" and s["schedule.weekly"]["day"] == "mon"
    r = client.put("/api/settings", json={"schedule.collect": "05:45", "targets": {"yt_watch_hours_12m": 3000,
                                                                                   "yt_subscribers": 800}})
    assert r.status_code == 200 and r.json()["schedule.collect"] == "05:45"
    assert client.get("/api/summary").json()["accounts"]  # summary uses the new targets without error


def test_settings_put_is_all_or_nothing(client):
    r = client.put("/api/settings", json={"schedule.collect": "05:45", "schedule.alerts": "99:99"})
    assert r.status_code == 400 and "schedule.alerts" in r.json()["detail"]
    assert client.get("/api/settings").json()["schedule.collect"] == "06:00"
    assert client.put("/api/settings", json={"nope": 1}).status_code == 400


def test_settings_pause_goes_through_schedule(client):
    client.put("/api/settings", json={"schedule.paused": True})
    assert client.get("/api/status").json()["paused"] is True


# ---- secrets -------------------------------------------------------------
def test_secret_status_hides_values_and_cookie_key(client):
    assert client.put("/api/secrets/anthropic_api_key", json={"value": "sk-ant-test-0123456789wxyz"}).json() == {
        "name": "anthropic_api_key", "set": True, "hint": "…wxyz"}
    status = client.get("/api/secrets").json()
    assert status["anthropic_api_key"] == {"set": True, "hint": "…wxyz"}
    assert "cookie_secret" not in status
    assert "sk-ant-test" not in json.dumps(status)
    assert client.delete("/api/secrets/anthropic_api_key").json()["set"] is False
    assert secrets.get_secret("anthropic_api_key") is None


def test_login_tokens_cannot_be_typed_in(client):
    for name in ("youtube_refresh_token", "cookie_secret", "tiktok_access_token"):
        assert client.put(f"/api/secrets/{name}", json={"value": "x"}).status_code == 404
    assert client.delete("/api/secrets/cookie_secret").status_code == 404


def test_google_client_json_validated(client):
    assert client.put("/api/secrets/google_oauth_client", json={"value": "not json"}).status_code == 400
    assert client.put("/api/secrets/google_oauth_client", json={"value": '{"web": {}}'}).status_code == 400
    assert client.put("/api/secrets/google_oauth_client", json={"value": CLIENT}).status_code == 200


def test_secrets_need_session_and_origin(client):
    client.cookies.clear()
    assert client.get("/api/secrets").status_code == 401
    assert client.put("/api/secrets/openai_api_key", json={"value": "x"},
                      headers={"Origin": "http://evil.example"}).status_code == 403


# ---- connections ---------------------------------------------------------
def test_connections_overview(client):
    c = client.get("/api/connections").json()
    assert set(c) == {"youtube", "telegram", "instagram", "facebook", "tiktok", "ai"}
    assert c["youtube"]["status"] == "not_connected" and c["youtube"]["client_json_set"] is False
    assert c["telegram"]["token_set"] is False and c["telegram"]["paired"] is False


def test_stale_youtube_status_is_reset(client):
    accounts.connected_ok(db.connect(client.db), "youtube", display_name="Old channel")
    assert client.get("/api/connections").json()["youtube"]["status"] == "not_connected"


def test_telegram_pairing_needs_token(client, monkeypatch):
    assert client.post("/api/connections/telegram/pair").status_code == 400

    async def no_network(self):
        return None
    from analyst import telegram_bot
    monkeypatch.setattr(telegram_bot.Bot, "run", no_network)
    client.put("/api/secrets/telegram_bot_token", json={"value": "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij"})
    r = client.post("/api/connections/telegram/pair").json()
    assert len(r["code"]) == 6 and r["code"].isdigit() and r["valid_seconds"] == 600
    assert client.get("/api/connections").json()["telegram"]["pairing_active"] is True


# ---- YouTube login -------------------------------------------------------
def test_youtube_start_needs_client_json(client):
    r = client.post("/api/connections/youtube/start", json={"write": False})
    assert r.status_code == 400 and "client JSON" in r.json()["detail"]


def start_login(client, monkeypatch, write):
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)
    client.put("/api/secrets/google_oauth_client", json={"value": CLIENT})
    r = client.post("/api/connections/youtube/start", json={"write": write}).json()
    assert opened == [r["auth_url"]]
    return parse_qs(urlsplit(r["auth_url"]).query)


def test_youtube_start_builds_pkce_url(client, monkeypatch):
    q = start_login(client, monkeypatch, write=False)
    assert q["redirect_uri"] == ["http://127.0.0.1:8000/oauth/google/callback"]
    assert q["access_type"] == ["offline"] and q["prompt"] == ["consent"]
    assert q["code_challenge_method"] == ["S256"] and q["code_challenge"][0]
    assert youtube.WRITE_SCOPE not in q["scope"][0] and "youtube.readonly" in q["scope"][0]
    assert youtube.WRITE_SCOPE in start_login(client, monkeypatch, write=True)["scope"][0]


def test_youtube_callback_saves_token_and_status(client, monkeypatch):
    state = start_login(client, monkeypatch, write=True)["state"][0]
    pending = google._pending[state]
    monkeypatch.setattr(pending.flow, "fetch_token", lambda code: None)
    creds = SimpleNamespace(refresh_token="1//refresh", scopes=None,
                            granted_scopes=[*youtube.SCOPES, youtube.WRITE_SCOPE])
    monkeypatch.setattr(type(pending.flow), "credentials", property(lambda self: creds))
    monkeypatch.setattr(youtube, "channel_identity", lambda c: ("UC123", "My Channel"))
    monkeypatch.setattr(youtube, "ensure_reporting_jobs", lambda c: ["job-1"])

    r = client.get(f"/oauth/google/callback?state={state}&code=abc")
    assert r.status_code == 200 and "My Channel" in r.text
    assert secrets.get_secret("youtube_refresh_token") == "1//refresh"
    yt = client.get("/api/connections").json()["youtube"]
    assert (yt["status"], yt["display_name"], yt["can_write"], yt["reporting_jobs"]) == ("connected", "My Channel", 1, 1)
    # The same state cannot be used twice.
    assert client.get(f"/oauth/google/callback?state={state}&code=abc").status_code == 400


def test_youtube_callback_rejects_unknown_state_and_errors(client, monkeypatch):
    assert client.get("/oauth/google/callback?state=forged&code=abc").status_code == 400
    state = start_login(client, monkeypatch, write=False)["state"][0]
    r = client.get(f"/oauth/google/callback?state={state}&error=access_denied")
    assert r.status_code == 400 and "access_denied" in r.text
    assert secrets.get_secret("youtube_refresh_token") is None


def test_youtube_callback_escapes_html(client):
    r = client.get("/oauth/google/callback?state=<script>x</script>")
    assert "<script>" not in r.text


def test_disconnect_youtube(client):
    secrets.set_secret("youtube_refresh_token", "1//x")
    secrets.set_secret("google_oauth_client", CLIENT)
    accounts.connected_ok(db.connect(client.db), "youtube", display_name="Ch")
    assert client.delete("/api/secrets/youtube_refresh_token").status_code == 200
    assert client.get("/api/connections").json()["youtube"]["status"] == "not_connected"


# ---- system --------------------------------------------------------------
def test_backup_and_open_folder(client, monkeypatch):
    launched = []
    monkeypatch.setattr("subprocess.Popen", lambda args: launched.append(args))
    assert client.post("/api/system/backup").json() == {"status": "started"}
    r = client.post("/api/system/open-folder", json={"which": "logs"}).json()
    assert r["path"].endswith("logs") and launched and launched[0][-1] == r["path"]
    assert client.post("/api/system/open-folder", json={"which": "/etc"}).status_code == 422


def test_open_link_only_opens_known_sites(client, monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)
    for url in ("https://console.cloud.google.com/auth/clients/create", "https://www.youtube.com/watch?v=x",
                "https://developers.facebook.com/tools/explorer/", "https://t.me/BotFather"):
        assert client.post("/api/system/open-link", json={"url": url}).json() == {"opened": True}
    assert opened == ["https://console.cloud.google.com/auth/clients/create", "https://www.youtube.com/watch?v=x",
                      "https://developers.facebook.com/tools/explorer/", "https://t.me/BotFather"]
    for url in ("http://console.cloud.google.com/", "https://evil.example/", "https://google.com.evil.example/",
                "https://notgoogle.com/", "https://user:pw@www.youtube.com/", "file:///etc/passwd",
                "javascript:alert(1)", "https://[::1/"):
        assert client.post("/api/system/open-link", json={"url": url}).status_code == 400, url
    assert len(opened) == 4


def test_open_link_allows_the_cloud_web_page(client, monkeypatch):
    monkeypatch.setattr("webbrowser.open", lambda url: True)
    monkeypatch.setenv("ANALYST_CLOUD_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setenv("ANALYST_CLOUD_WEB_URL", "https://someone.github.io/creator-analyst/")
    assert client.post("/api/system/open-link", json={"url": "https://someone.github.io/creator-analyst/"}).status_code == 200
    assert client.post("/api/system/open-link", json={"url": "https://other.github.io/"}).status_code == 400


def test_status_reports_timezone_and_version(client):
    settings.set(db.connect(client.db), "general.timezone", "Asia/Jakarta")
    st = client.get("/api/status").json()
    assert st["timezone"] == "Asia/Jakarta" and st["version"] and st["paused"] is False
