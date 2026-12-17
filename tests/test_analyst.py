import datetime as dt
from types import SimpleNamespace

from analyst import alerts, db, metrics, notify, report, sample
from analyst.ai import registry
from analyst.ai.anthropic_provider import AnthropicProvider
from analyst.collectors.youtube import parse_iso_duration

TODAY = dt.date(2026, 12, 15)
CONFIG = {"targets": {"yt_watch_hours_12m": 4000, "yt_subscribers": 1000},
          "alerts": {"min_daily_views": 50}}


def make_db(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    sample.generate(conn, today=TODAY)
    return conn


def test_parse_duration():
    assert parse_iso_duration("PT1H2M3S") == 3723
    assert parse_iso_duration("PT45S") == 45
    assert parse_iso_duration("P1DT1M") == 86460
    assert parse_iso_duration("") == 0


def test_upsert_keeps_existing_values(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    key = {"platform": "youtube", "account": "A", "date": "2026-12-01"}
    db.upsert(conn, "account_daily", {**key, "views": 10, "followers": 5})
    db.upsert(conn, "account_daily", {**key, "views": 12, "followers": None})
    row = conn.execute("SELECT views, followers FROM account_daily").fetchone()
    assert (row["views"], row["followers"]) == (12, 5)


def test_post_upsert_keeps_campaign(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    base = {"platform": "tiktok", "post_id": "x", "account": "a", "title": "old"}
    db.upsert_post(conn, base)
    conn.execute("UPDATE posts SET campaign_id='C1'")
    db.upsert_post(conn, {**base, "title": "new"})
    row = conn.execute("SELECT title, campaign_id FROM posts").fetchone()
    assert (row["title"], row["campaign_id"]) == ("new", "C1")


def test_summary_numbers(tmp_path):
    conn = make_db(tmp_path)
    s = metrics.build_summary(conn, CONFIG, today=TODAY)
    yt = next(a for a in s["accounts"] if a["platform"] == "youtube")
    assert yt["data_until"] == "2026-12-13"
    assert yt["this_week"]["days"] == 7
    assert 0 < yt["monetization_progress"]["hours_pct"]
    assert yt["top_posts_7d"][0]["views_7d"] >= yt["top_posts_7d"][-1]["views_7d"]
    assert len(yt["latest_long_video_retention"]) == 5
    assert s["whop_total_estimate_usd"] > 0


def test_whop_payout_cap(tmp_path):
    conn = make_db(tmp_path)
    conn.execute("UPDATE campaigns SET max_payout_usd=1")
    for w in metrics.whop_estimates(conn, TODAY):
        assert w["estimated_payout_usd"] <= 1


def test_alert_spike(tmp_path):
    conn = make_db(tmp_path)
    msgs = alerts.check(conn, CONFIG, today=TODAY)
    assert any("Spike" in m for m in msgs)


def test_telegram_chunks():
    text = "\n\n".join("x" * 1500 for _ in range(6))
    parts = notify.chunks(text)
    assert all(len(p) <= notify.LIMIT for p in parts)
    assert "".join(parts).count("x") == 9000


def test_report_uses_text_blocks(tmp_path, monkeypatch):
    conn = make_db(tmp_path)
    summary = metrics.build_summary(conn, CONFIG, today=TODAY)
    calls = {}

    class FakeStream:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def get_final_message(self):
            return SimpleNamespace(
                stop_reason="end_turn",
                content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text="## Summary\nOK")],
                usage=SimpleNamespace(input_tokens=1000, output_tokens=500),
            )

    def stream(**kwargs):
        calls.update(kwargs)
        return FakeStream()

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=stream)))
    monkeypatch.setattr(registry, "OVERRIDE", AnthropicProvider(client=client))
    res = report.write_report(conn, summary, {})
    assert res.text == "## Summary\nOK"
    assert res.cost_usd == 0.014  # 1000 input x $4 + 500 output x $20 per 1M tokens
    assert calls["model"] == "claude-opus-5-5"
    assert calls["output_config"] == {"effort": "high"}
    assert calls["betas"] == ["server-side-fallback-2026-07-01"]
    usage = conn.execute("SELECT provider, model, purpose, input_tokens, cost_usd FROM ai_usage").fetchone()
    assert tuple(usage) == ("anthropic", "claude-opus-5-5", "report", 1000, 0.014)
    assert "UC_SAMPLE" in calls["messages"][0]["content"]
