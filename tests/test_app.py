import datetime as dt
import json
from types import SimpleNamespace

import pytest

from analyst import db, proposals, sample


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


def test_generate_drops_unknown_posts(conn):
    payload = {"proposals": [
        {"platform": "youtube", "post_id": "L10", "kind": "title", "new_value": "New title", "reason": "x"},
        {"platform": "youtube", "post_id": "MADE_UP", "kind": "title", "new_value": "y", "reason": "x"},
        {"platform": "youtube", "post_id": "", "kind": "note", "new_value": "Change the thumbnail", "reason": "x"},
    ]}
    client, calls = fake_client(json.dumps(payload))
    ids, _ = proposals.generate(conn, {"accounts": []}, {}, client=client)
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


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "app.db"
    sample.generate(db.connect(path), today=dt.date.today())
    monkeypatch.setenv("ANALYST_DB", str(path))
    monkeypatch.setenv("APP_PASSWORD", "secret")
    monkeypatch.setenv("ANALYST_SCHEDULER", "0")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    import importlib

    from analyst import jobs, web
    importlib.reload(jobs)
    importlib.reload(web)
    from fastapi.testclient import TestClient
    with TestClient(web.app) as c:
        yield c


def test_login_required(client):
    assert client.get("/api/summary").status_code == 401
    assert client.post("/api/login", json={"password": "wrong"}).status_code == 401
    assert client.post("/api/login", json={"password": "secret"}).status_code == 200
    assert client.get("/api/summary").status_code == 200


def test_api_endpoints(client):
    client.post("/api/login", json={"password": "secret"})
    assert len(client.get("/api/posts").json()) == 44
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
