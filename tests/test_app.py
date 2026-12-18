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


def test_proposal_endpoints(client):
    """M6 routes: edit, revert, asset upload and download, comments, outcomes. No YouTube call is made."""
    import base64
    import struct
    launch(client)
    props = client.get("/api/proposals").json()
    title = next(p for p in props if p["kind"] == "title" and p["status"] == "pending")
    assert title["executable"] and not title["revertible"]
    sample_change = next(p for p in props if p["status"] == "executed")
    assert sample_change["revertible"]

    r = client.patch(f"/api/proposals/{title['id']}", json={"proposed_value": "A clear new title"})
    assert r.status_code == 200 and r.json()["proposed_value"] == "A clear new title"
    r = client.patch(f"/api/proposals/{title['id']}", json={"proposed_value": "<b>bad</b>"})
    assert r.status_code == 400 and "<" in r.json()["detail"]
    assert client.patch("/api/proposals/9999", json={"proposed_value": "x"}).status_code == 404

    r = client.post(f"/api/proposals/{title['id']}/revert")
    assert r.status_code == 400 and "can be reverted" in r.json()["detail"]

    # an image only goes to a thumbnail proposal
    png = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 1280, 720) + b"\x08\x02\x00\x00\x00"
    body = {"data_base64": base64.b64encode(png).decode()}
    assert client.post(f"/api/proposals/{title['id']}/asset", json=body).status_code == 400
    assert client.get(f"/api/proposals/{title['id']}/asset").status_code == 404

    assert client.get("/api/comments").json() == {"new": [], "counts": {}}
    out = client.get("/api/outcomes").json()
    assert [o["post_id"] for o in out["outcomes"]] == ["L03"] and "not proof" in out["note"]


def test_thumbnail_asset_roundtrip(client, tmp_path):
    import base64
    import struct

    from analyst import jobs
    launch(client)
    c = db.connect(jobs.DB_PATH)
    pid = c.execute("INSERT INTO proposals (created_at, platform, post_id, kind, proposed_value, reason) "
                    "VALUES (?, 'youtube', 'L09', 'thumbnail', 'Warm light, big face', 'x')",
                    (dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),)).lastrowid
    c.commit()
    png = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 1280, 720) + b"\x08\x02\x00\x00\x00"
    r = client.post(f"/api/proposals/{pid}/asset", json={"data_base64": base64.b64encode(png).decode()})
    assert r.status_code == 200 and r.json()["asset_path"].endswith(".png")
    got = client.get(f"/api/proposals/{pid}/asset")
    assert got.status_code == 200 and got.content == png
