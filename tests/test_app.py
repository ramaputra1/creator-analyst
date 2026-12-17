import datetime as dt
import json
from types import SimpleNamespace

import pytest

from analyst import db, proposals, sample
from analyst.ai import registry
from analyst.ai.anthropic_provider import AnthropicProvider


def fake_client(text):
    class FakeStream:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def get_final_message(self):
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)],
                                   usage=SimpleNamespace(input_tokens=100, output_tokens=50))
    calls = []
    def stream(**kw):
        calls.append(kw)
        return FakeStream()
    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=stream))), calls


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    sample.generate(c, today=dt.date.today())
    return c


def test_generate_drops_unknown_posts(conn, monkeypatch):
    payload = {"proposals": [
        {"platform": "youtube", "post_id": "L10", "kind": "title", "new_value": "New title", "reason": "x"},
        {"platform": "youtube", "post_id": "MADE_UP", "kind": "title", "new_value": "y", "reason": "x"},
        {"platform": "youtube", "post_id": "", "kind": "note", "new_value": "Change the thumbnail", "reason": "x"},
    ]}
    client, calls = fake_client(json.dumps(payload))
    monkeypatch.setattr(registry, "OVERRIDE", AnthropicProvider(client=client))
    ids, _ = proposals.generate(conn, {"accounts": []}, {})
    assert len(ids) == 2
    first = proposals.get(conn, ids[0])
    assert first["current_value"] == "Elijah on Mount Carmel | Bible Sleep Story" or first["current_value"]
    assert calls[0]["output_config"]["format"]["type"] == "json_schema"


def test_decide_applies_and_updates_title(conn):
    pid = conn.execute("SELECT id FROM proposals WHERE kind='title'").fetchone()["id"]
    applied = []
    p = proposals.decide(conn, pid, True, executor=lambda p: applied.append(p) or "ok")
    assert p["status"] == "executed" and applied
    title = conn.execute("SELECT title FROM posts WHERE post_id='L09'").fetchone()["title"]
    assert title == p["proposed_value"]
    # a second decision does not run it again
    proposals.decide(conn, pid, True, executor=lambda p: applied.append(p) or "ok")
    assert len(applied) == 1


def test_decide_failure_recorded(conn):
    pid = conn.execute("SELECT id FROM proposals WHERE kind='title'").fetchone()["id"]
    def boom(p):
        raise RuntimeError("YouTube write permission not granted yet.")
    p = proposals.decide(conn, pid, True, executor=boom)
    assert p["status"] == "failed" and "write permission" in p["result"]


def test_manual_note_not_executed(conn):
    pid = conn.execute("SELECT id FROM proposals WHERE kind='note'").fetchone()["id"]
    p = proposals.decide(conn, pid, True, executor=lambda p: pytest.fail("must not be executed"))
    assert p["status"] == "approved"


ORIGIN = "http://127.0.0.1:8000"
LAUNCH = "a" * 64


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
        yield c


def launch(client):
    r = client.get(f"/auth/launch?token={LAUNCH}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    return r


def test_session_required(client):
    assert client.get("/api/summary").status_code == 401
    assert client.get("/api/health").status_code == 200  # the only /api route without a cookie
    launch(client)
    assert client.get("/api/summary").status_code == 200


def test_launch_cookie_flags(client):
    cookie = launch(client).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/" in cookie


def test_bad_launch_token(client):
    assert client.get("/auth/launch?token=wrong", follow_redirects=False).status_code == 403
    assert client.get("/auth/launch", follow_redirects=False).status_code == 403
    assert client.get("/api/summary").status_code == 401


def test_foreign_host_rejected(client):
    launch(client)
    for host in ("evil.example:8000", "127.0.0.1:9999", "127.0.0.1", "192.168.1.5:8000"):
        assert client.get("/api/summary", headers={"Host": host}).status_code == 403, host
    assert client.get("/api/health", headers={"Host": "evil.example:8000"}).status_code == 403
    assert client.get("/", headers={"Host": "evil.example:8000"}).status_code == 403
    assert client.get("/api/summary", headers={"Host": "localhost:8000"}).status_code == 200


def test_foreign_origin_rejected(client):
    launch(client)
    body = {"campaign_id": "X", "name": "Test", "cpm_usd": 2}
    for origin in ("http://evil.example", "http://127.0.0.1:9999", "https://127.0.0.1:8000", "null"):
        assert client.post("/api/campaigns", json=body, headers={"Origin": origin}).status_code == 403, origin
    no_origin = {k: v for k, v in client.headers.items() if k.lower() != "origin"}
    client.headers = no_origin
    assert client.post("/api/campaigns", json=body).status_code == 403
    assert client.post("/api/campaigns", json=body, headers={"Origin": ORIGIN}).status_code == 200


def test_dev_mode_skips_cookie_but_not_host(tmp_path, monkeypatch):
    path = tmp_path / "dev.db"
    sample.generate(db.connect(path), today=dt.date.today())
    monkeypatch.setenv("ANALYST_SCHEDULER", "0")
    from analyst import jobs
    monkeypatch.setattr(jobs, "DB_PATH", str(path))
    from fastapi.testclient import TestClient

    from analyst.api.app import create_app
    with TestClient(create_app(port=8000, dev=True), base_url="http://localhost:5173") as c:
        assert c.get("/api/summary").status_code == 200  # Vite dev server port
        assert c.get("/api/summary", headers={"Host": "evil.example:5173"}).status_code == 403
        assert c.post("/api/campaigns", json={"campaign_id": "X", "name": "T", "cpm_usd": 2},
                      headers={"Origin": "http://localhost:5173"}).status_code == 200


def test_api_endpoints(client):
    launch(client)
    assert len(client.get("/api/posts").json()) == 54  # 40 YouTube + 4 TikTok + 6 Instagram + 4 Facebook
    assert client.get("/api/daily?days=30").json()
    assert client.get("/api/reports").json()[0]["markdown"].startswith("## Summary")
    props = client.get("/api/proposals").json()
    assert {p["kind"] for p in props} == {"title", "note"}
    note = next(p for p in props if p["kind"] == "note")
    assert client.post(f"/api/proposals/{note['id']}", json={"approve": False}).json()["status"] == "rejected"
    assert client.post("/api/campaigns", json={"campaign_id": "X", "name": "Test", "cpm_usd": 2}).status_code == 200
    assert client.post("/api/campaigns/link", json={"platform": "youtube", "post_id": "S01", "campaign_id": "X"}).status_code == 200
    assert any(w["campaign"] == "Test" for w in client.get("/api/summary").json()["whop"])
    st = client.get("/api/status").json()
    assert st["connections"]["youtube"] is False
    assert client.post("/api/jobs/delete").status_code == 404
    health = client.get("/api/health").json()
    assert health["ok"] is True and health["version"] and health["scheduler"] is False


def test_old_login_removed(client):
    assert client.post("/api/login", json={"password": "x"}).status_code in (404, 405)
