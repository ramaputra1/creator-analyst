import datetime as dt
import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from analyst import accounts, db, imports, jobs, secrets, settings
from analyst.collectors import base, facebook, instagram, tiktok
from analyst.collectors.base import HTTP, APIError, AuthError
from analyst.oauth import tiktok as tiktok_login

TODAY = dt.date(2026, 12, 17)
NOW = dt.datetime(2026, 12, 17, 6, 0, tzinfo=dt.UTC)


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(base, "SLEEP", lambda s: None)


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "p.db")
    yield c
    c.close()


def transport(routes, calls=None):
    """routes: (method, path) -> response JSON, a callable(request) -> httpx.Response, or a status int."""
    def handler(request: httpx.Request):
        if calls is not None:
            calls.append(request)
        for (method, path), answer in routes.items():
            if request.method == method and request.url.path.endswith(path):
                if callable(answer):
                    return answer(request)
                if isinstance(answer, int):
                    return httpx.Response(answer, json={"error": {"code": answer, "message": "x"}})
                return httpx.Response(200, json=answer)
        return httpx.Response(404, json={"error": {"code": 803, "message": f"no route {request.url.path}"}})
    return httpx.MockTransport(handler)


# ---- base ------------------------------------------------------------------
def test_http_retries_429_and_5xx_then_gives_up():
    hits = []
    def flaky(request):
        hits.append(1)
        return httpx.Response(503 if len(hits) < 3 else 200, json={"ok": True})
    assert HTTP("https://x.test", transport({("GET", "/a"): flaky})).get("a") == {"ok": True}
    assert len(hits) == 3
    hits.clear()
    with pytest.raises(APIError):
        HTTP("https://x.test", transport({("GET", "/a"): lambda r: hits.append(1) or httpx.Response(429)})).get("a")
    assert len(hits) == 4  # first try + 3 retries


def test_probe_drops_unsupported_metrics_and_remembers(conn):
    seen = []
    def fetch(metrics):
        seen.append(list(metrics))
        if "bad" in metrics:
            raise APIError("unsupported", 400, 100)
        return {m: 1 for m in metrics}
    notes = []
    out = base.probe(conn, "ig_reel", ["views", "bad", "likes"], fetch, lambda e: e.code == 100, notes)
    assert out == {"views": 1, "likes": 1} and notes == ["metric bad not supported, skipped"]
    assert settings.get(conn, "cache.meta_metrics") == {"ig_reel": ["views", "likes"]}
    seen.clear()
    base.probe(conn, "ig_reel", ["views", "bad", "likes"], fetch, lambda e: e.code == 100, [])
    assert seen == [["views", "likes"]]  # the cache skips the bad metric next time


# ---- Instagram -------------------------------------------------------------
def ig_routes(reel_insights=None):
    return {
        ("GET", "/me"): {"id": "1789", "username": "rama.clips", "followers_count": 1200, "media_count": 2},
        ("GET", "/me/media"): {"data": [
            {"id": "m1", "caption": "Reel one\nmore", "media_type": "VIDEO", "media_product_type": "REELS",
             "permalink": "https://instagram.com/reel/m1", "timestamp": "2026-12-10T10:00:00+0000",
             "like_count": 5, "comments_count": 1},
            {"id": "m2", "caption": "Old photo", "media_type": "IMAGE", "timestamp": "2025-01-01T10:00:00+0000"},
        ]},
        ("GET", "/m1/insights"): reel_insights or {"data": [
            {"name": "views", "values": [{"value": 900}]}, {"name": "reach", "values": [{"value": 700}]},
            {"name": "saved", "values": [{"value": 4}]},
            {"name": "ig_reels_avg_watch_time", "values": [{"value": 6500}]},
            {"name": "ig_reels_video_view_total_time", "values": [{"value": 600000}]}]},
        ("GET", "/1789/insights"): lambda r: httpx.Response(200, json=(
            {"data": [{"name": "views", "total_value": {"value": 50}}]} if r.url.params["metric"] == "views" else
            {"data": [{"name": r.url.params["metric"], "values": [
                {"value": 30, "end_time": "2026-12-16T08:00:00+0000"}]}]})),
    }


def test_instagram_collect(conn):
    calls = []
    res = instagram.InstagramCollector("tok", transport(ig_routes(), calls)).collect(conn, TODAY)
    assert (res.posts, res.snapshots) == (2, 1)  # the old photo gets no insights
    post = conn.execute("SELECT * FROM posts WHERE post_id='m1'").fetchone()
    assert (post["title"], post["format"], post["account"]) == ("Reel one", "short", "1789")
    snap = conn.execute("SELECT * FROM post_snapshots WHERE post_id='m1'").fetchone()
    assert (snap["views"], snap["reach"], snap["saves"], snap["likes"]) == (900, 700, 4, 5)
    assert (snap["avg_view_sec"], snap["watch_minutes"]) == (6.5, 10)
    day = conn.execute("SELECT * FROM account_daily WHERE date='2026-12-15'").fetchone()
    assert (day["reach"], day["subs_gained"]) == (30, 30)
    assert conn.execute("SELECT followers FROM account_daily WHERE date=?", (TODAY.isoformat(),)).fetchone()[0] == 1200
    assert all(c.url.params["access_token"] == "tok" for c in calls)


def test_instagram_keeps_campaign_and_probes_metrics(conn):
    conn.execute("INSERT INTO posts (platform, post_id, account, title, campaign_id) "
                 "VALUES ('instagram', 'm2', '1789', 'Old photo', 'C1')")
    def insights(request):
        metrics = request.url.params["metric"].split(",")
        if "reels_skip_rate" in metrics or "total_interactions" in metrics:
            return httpx.Response(400, json={"error": {"code": 100, "message": "metric not supported"}})
        return httpx.Response(200, json={"data": [{"name": m, "values": [{"value": 1}]} for m in metrics]})
    routes = ig_routes(insights) | {("GET", "/m2/insights"): insights}
    res = instagram.InstagramCollector("tok", transport(routes)).collect(conn, TODAY)
    assert res.snapshots == 2  # the Whop clip gets insights even though it is old
    assert conn.execute("SELECT campaign_id FROM posts WHERE post_id='m2'").fetchone()[0] == "C1"
    assert any("reels_skip_rate not supported" in n for n in res.notes)
    assert "reels_skip_rate" not in settings.get(conn, "cache.meta_metrics")["ig_reel"]


def test_instagram_expired_token_is_auth_error(conn):
    routes = {("GET", "/me"): lambda r: httpx.Response(400, json={"error": {"code": 190, "message": "expired"}})}
    with pytest.raises(AuthError, match="expired"):
        instagram.InstagramCollector("tok", transport(routes)).collect(conn, TODAY)


def test_instagram_refresh_only_when_due(conn):
    secrets.set_secret("instagram_token", "old")
    accounts.update(conn, "instagram", token_expires_at=(NOW + dt.timedelta(days=30)).isoformat())
    assert instagram.refresh_token(conn, NOW) == "not due"
    accounts.update(conn, "instagram", token_expires_at=(NOW + dt.timedelta(days=10)).isoformat())
    t = transport({("GET", "/refresh_access_token"): {"access_token": "new", "token_type": "bearer",
                                                      "expires_in": 5184000}})
    assert instagram.refresh_token(conn, NOW, t).startswith("refreshed")
    assert secrets.get_secret("instagram_token") == "new"
    assert accounts.get(conn, "instagram")["token_expires_at"].startswith("2027-02-15")


# ---- Facebook --------------------------------------------------------------
def test_facebook_exchange_lists_pages():
    calls = []
    t = transport({("GET", "/oauth/access_token"): {"access_token": "long", "expires_in": 5183944},
                   ("GET", "/me/accounts"): {"data": [{"id": "55501", "name": "Rama Page", "access_token": "ptok"}]}},
                  calls)
    pages = facebook.exchange("12345", "app-secret", "short-token-xxxxxxxxxxxx", t)
    assert pages == [{"id": "55501", "name": "Rama Page", "access_token": "ptok"}]
    q = calls[0].url.params
    assert (q["grant_type"], q["client_id"], q["fb_exchange_token"]) == ("fb_exchange_token", "12345",
                                                                         "short-token-xxxxxxxxxxxx")
    assert "access_token" not in q and calls[1].url.params["access_token"] == "long"


def test_facebook_collect(conn):
    settings.set(conn, "facebook.page_id", "55501")
    routes = {
        ("GET", "/55501"): {"id": "55501", "name": "Rama Page", "followers_count": 300},
        ("GET", "/55501/videos"): {"data": [
            {"id": "v1", "description": "A reel", "created_time": "2026-12-12T10:00:00+0000", "length": 30.5,
             "permalink_url": "/reel/v1"},
            {"id": "v2", "title": "Long one", "created_time": "2026-12-11T10:00:00+0000", "length": 600}]},
        ("GET", "/v1/video_insights"): {"data": [{"name": "blue_reels_play_count", "values": [{"value": 4000}]},
                                                 {"name": "post_video_avg_time_watched", "values": [{"value": 9000}]}]},
        ("GET", "/v2/video_insights"): {"data": [{"name": "total_video_views", "values": [{"value": 120}]}]},
        ("GET", "/55501/insights"): {"data": [{"name": "page_media_view", "values": [
            {"value": 800, "end_time": "2026-12-16T08:00:00+0000"}]}]},
    }
    res = facebook.FacebookCollector("ptok", transport=transport(routes)).collect(conn, TODAY)
    assert (res.posts, res.snapshots) == (2, 2)
    v1 = conn.execute("SELECT format, url, duration_sec FROM posts WHERE post_id='v1'").fetchone()
    assert tuple(v1) == ("short", "https://www.facebook.com/reel/v1", 30)
    views = dict(conn.execute("SELECT post_id, views FROM post_snapshots").fetchall())
    assert views == {"v1": 4000, "v2": 120}
    assert conn.execute("SELECT views FROM account_daily WHERE date='2026-12-15'").fetchone()[0] == 800


# ---- TikTok ----------------------------------------------------------------
def tiktok_routes(views=1000):
    return {
        ("POST", "/oauth/token/"): {"access_token": "act", "expires_in": 7200, "open_id": "oid",
                                    "refresh_token": "rt2", "refresh_expires_in": 15552000, "token_type": "Bearer"},
        ("GET", "/user/info/"): {"data": {"user": {"open_id": "oid", "display_name": "Rama", "follower_count": 50}},
                                 "error": {"code": "ok", "message": ""}},
        ("POST", "/video/list/"): {"data": {"videos": [
            {"id": 7301, "title": "", "video_description": "Clip one #fyp", "create_time": 1765900000,
             "duration": 21, "share_url": "https://www.tiktok.com/@r/video/7301", "view_count": views,
             "like_count": 10, "comment_count": 2, "share_count": 1}], "cursor": 0, "has_more": False},
            "error": {"code": "ok", "message": ""}},
    }


def connect_tiktok(conn):
    settings.set(conn, "tiktok.client_key", "awkey123")
    secrets.set_secret("tiktok_client_secret", "csecret")
    secrets.set_secret("tiktok_refresh_token", "rt1")


def test_tiktok_collect_refreshes_and_counts_growth(conn):
    connect_tiktok(conn)
    calls = []
    res = tiktok.TikTokCollector(transport(tiktok_routes(), calls)).collect(conn, TODAY - dt.timedelta(days=1), NOW)
    assert res.posts == 1
    form = parse_qs(calls[0].content.decode())
    assert form["grant_type"] == ["refresh_token"] and form["refresh_token"] == ["rt1"]
    assert secrets.get_secret("tiktok_refresh_token") == "rt2"  # the rotated refresh token is kept
    assert calls[1].headers["Authorization"] == "Bearer act"
    tiktok.TikTokCollector(transport(tiktok_routes(views=1600))).collect(conn, TODAY, NOW)
    post = conn.execute("SELECT title, format FROM posts WHERE post_id='7301'").fetchone()
    assert tuple(post) == ("Clip one #fyp", "short")
    today = conn.execute("SELECT views, followers FROM account_daily WHERE date=?", (TODAY.isoformat(),)).fetchone()
    assert tuple(today) == (600, 50)


def test_tiktok_invalid_token_is_auth_error(conn):
    connect_tiktok(conn)
    routes = tiktok_routes() | {("GET", "/user/info/"): lambda r: httpx.Response(
        401, json={"error": {"code": "access_token_invalid", "message": "invalid"}})}
    with pytest.raises(AuthError):
        tiktok.TikTokCollector(transport(routes)).collect(conn, TODAY, NOW)


def test_tiktok_login_uses_hex_pkce(conn):
    connect_tiktok(conn)
    url = tiktok_login.start(conn, 8123)
    q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    assert q["redirect_uri"] == "http://127.0.0.1:8123/oauth/tiktok/callback"
    assert q["code_challenge_method"] == "S256" and len(q["code_challenge"]) == 64
    verifier = tiktok_login._pending[q["state"]].verifier
    assert q["code_challenge"] == tiktok_login.code_challenge(verifier)
    int(q["code_challenge"], 16)  # hex, as TikTok's desktop docs require
    calls = []
    name = tiktok_login.finish(conn, q["state"], "the-code", transport=transport(tiktok_routes(), calls), now=NOW)
    assert name == "Rama"
    form = parse_qs(calls[0].content.decode())
    assert form["code_verifier"] == [verifier] and form["grant_type"] == ["authorization_code"]
    assert accounts.get(conn, "tiktok")["status"] == "connected"
    with pytest.raises(tiktok_login.LoginError, match="expired"):
        tiktok_login.finish(conn, q["state"], "the-code")


# ---- CSV import ------------------------------------------------------------
CSV = ("﻿Video link,Video title,Post time,Video views,Likes,Comments,Shares,Add to Favorites\n"
       "https://www.tiktok.com/@r/video/7301,Clip one,2026-12-01 10:00:00,\"1,234\",1.2K,5,2,3\n"
       "https://www.tiktok.com/@r/video/7302,Clip two,12/02/2026,900,10,0,0,1\n"
       "not a link,Broken,,,,,,\n")


def test_csv_guess_and_numbers():
    headers, _ = imports.read_csv(CSV)
    m = imports.guess_mapping(headers)
    assert (m["url"], m["title"], m["published_at"], m["views"], m["saves"]) == (
        "Video link", "Video title", "Post time", "Video views", "Add to Favorites")
    assert m["post_id"] is None
    assert [imports.number(v) for v in ("1,234", "1.2K", "3M", "", "-")] == [1234, 1200, 3000000, None, None]


def test_csv_preview_and_commit(conn):
    p = imports.preview(conn, "tiktok.csv", CSV, TODAY)
    assert p["total"] == 3 and p["sample"][0]["views"] == 1234 and p["sample"][2]["error"]
    out = imports.commit(conn, p["id"], p["mapping"], TODAY)
    assert out == {"saved": 2, "skipped": 1}
    snap = conn.execute("SELECT views, likes, saves, date FROM post_snapshots WHERE post_id='7301'").fetchone()
    assert tuple(snap) == (1234, 1200, 3, TODAY.isoformat())
    assert conn.execute("SELECT status, rows FROM imports").fetchone()[:] == ("saved", 2)
    with pytest.raises(imports.ImportErrorMessage, match="expired"):
        imports.commit(conn, p["id"], p["mapping"], TODAY)


def test_csv_commit_needs_views_and_id(conn):
    p = imports.preview(conn, "t.csv", CSV, TODAY)
    with pytest.raises(imports.ImportErrorMessage, match="views"):
        imports.commit(conn, p["id"], p["mapping"] | {"views": None}, TODAY)


# ---- jobs ------------------------------------------------------------------
def test_collect_marks_failures_without_stopping_others(tmp_path, monkeypatch):
    path = tmp_path / "j.db"
    monkeypatch.setattr(jobs, "DB_PATH", str(path))

    class Ok:
        platform = "instagram"
        def is_configured(self):
            return True
        def collect(self, conn, today):
            return base.CollectResult("instagram", 3, 3)

    class Expired(Ok):
        platform = "tiktok"
        def collect(self, conn, today):
            raise AuthError("TikTok login expired")

    monkeypatch.setattr(jobs, "_other_collectors", lambda: [Ok(), Expired()])
    detail = jobs.collect(TODAY)
    assert "Instagram: 3 posts" in detail and "TikTok: login expired" in detail
    c = db.connect(path)
    assert accounts.get(c, "instagram")["status"] == "connected"
    assert accounts.get(c, "tiktok")["status"] == "needs_login"


def test_refresh_tokens_job(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "DB_PATH", str(tmp_path / "r.db"))
    assert jobs.refresh_tokens(NOW) == "Instagram: not connected; TikTok: not connected"


# ---- API -------------------------------------------------------------------
ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from analyst.api.app import create_app
    path = tmp_path / "app.db"
    db.connect(path).close()
    monkeypatch.setattr(jobs, "DB_PATH", str(path))
    monkeypatch.setenv("ANALYST_SCHEDULER", "0")
    with TestClient(create_app(port=8000, launch_token="t" * 64), base_url=ORIGIN, headers={"Origin": ORIGIN}) as c:
        c.get(f"/auth/launch?token={'t' * 64}", follow_redirects=False)
        c.db = path
        yield c


def test_connections_show_new_platforms(client):
    c = client.get("/api/connections").json()
    assert c["instagram"]["token_set"] is False and c["facebook"]["app_secret_set"] is False
    assert c["tiktok"]["client_key"] is None


def test_facebook_endpoints(client, monkeypatch):
    body = {"app_id": "12345", "short_token": "s" * 30}
    assert client.post("/api/connections/facebook/exchange", json=body).status_code == 400  # no app secret
    client.put("/api/secrets/meta_app_secret", json={"value": "app-secret"})
    monkeypatch.setattr(facebook, "exchange", lambda *a: [{"id": "55501", "name": "Rama Page", "access_token": "ptok"}])
    pages = client.post("/api/connections/facebook/exchange", json=body).json()
    assert pages == [{"id": "55501", "name": "Rama Page"}]  # the Page token never leaves the engine
    assert client.post("/api/connections/facebook/page", json={"page_id": "55501"}).json()["ok"]
    assert secrets.get_secret("facebook_page_token") == "ptok"
    fb = client.get("/api/connections").json()["facebook"]
    assert (fb["status"], fb["display_name"], fb["page_id"]) == ("connected", "Rama Page", "55501")
    assert client.post("/api/connections/facebook/page", json={"page_id": "55501"}).status_code == 400
    client.delete("/api/secrets/facebook_page_token")
    assert client.get("/api/connections").json()["facebook"]["status"] == "not_connected"


def test_instagram_test_sets_expiry(client, monkeypatch):
    client.put("/api/secrets/instagram_token", json={"value": "IGtoken"})
    monkeypatch.setattr(instagram.InstagramCollector, "test_connection", lambda self: "@rama.clips")
    assert client.post("/api/connections/instagram/test").json()["message"] == "Connected to @rama.clips."
    ig = client.get("/api/connections").json()["instagram"]
    assert ig["status"] == "connected" and ig["token_expires_at"]


def test_tiktok_start_and_callback_errors(client, monkeypatch):
    assert client.post("/api/connections/tiktok/start").status_code == 400
    client.put("/api/connections/tiktok/client-key", json={"client_key": "awkey123"})
    client.put("/api/secrets/tiktok_client_secret", json={"value": "csecret"})
    monkeypatch.setattr("webbrowser.open", lambda url: True)
    url = client.post("/api/connections/tiktok/start").json()["auth_url"]
    assert url.startswith(tiktok_login.AUTHORIZE_URL) and "client_key=awkey123" in url
    r = client.get("/oauth/tiktok/callback?state=forged&code=x")
    assert r.status_code == 400 and "expired" in r.text


def test_csv_import_endpoints(client):
    assert client.post("/api/imports/tiktok-csv", json={"filename": "a.xlsx", "content": "x"}).status_code == 400
    p = client.post("/api/imports/tiktok-csv", json={"filename": "tiktok.csv", "content": CSV}).json()
    assert p["total"] == 3 and p["mapping"]["views"] == "Video views"
    assert client.post(f"/api/imports/{p['id']}/commit", json={"mapping": p["mapping"]}).json()["saved"] == 2
    posts = client.get("/api/posts").json()
    assert {x["post_id"] for x in posts if x["platform"] == "tiktok"} == {"7301", "7302"}


def test_new_settings_validate(conn):
    with pytest.raises(ValueError):
        settings.set(conn, "facebook.page_id", "not-a-number")
    settings.set(conn, "cache.meta_metrics", {"ig_reel": ["views"]})
    assert json.dumps(settings.get(conn, "cache.meta_metrics"))


def test_building_collectors_does_no_network_setup(monkeypatch):
    """A broken TLS setup (for example deleted certificate files) fails inside collect(), per platform,
    instead of stopping the whole collect job while the collectors are built."""
    import httpx

    def broken(*a, **kw):
        raise FileNotFoundError(2, "No such file or directory")
    monkeypatch.setattr(httpx, "Client", broken)
    for collector in jobs._other_collectors():
        assert collector.is_configured() in (True, False)
    with pytest.raises(FileNotFoundError):
        base.HTTP("https://example.invalid").client  # noqa: B018 - the property makes the client


def test_tls_failure_on_one_platform_is_recorded_not_raised(tmp_path, monkeypatch):
    path = tmp_path / "tls.db"
    monkeypatch.setattr(jobs, "DB_PATH", str(path))
    secrets.set_secret("instagram_token", "IGQ" + "x" * 40)

    def broken(*a, **kw):
        raise FileNotFoundError(2, "No such file or directory")
    monkeypatch.setattr(httpx, "Client", broken)
    detail = jobs.collect(TODAY)
    # every connected platform failed, so the job itself is marked failed, with each reason listed
    assert detail == "failed: Instagram: failed ([Errno 2] No such file or directory)"
    assert accounts.get(db.connect(path), "instagram")["status"] == "error"
