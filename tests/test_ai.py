import datetime as dt
import json
from types import SimpleNamespace

import httpx
import pytest

from analyst import db, notify, settings
from analyst.ai import pricing, registry
from analyst.ai.base import AIError, AIUsage, BudgetExceeded
from analyst.ai.gemini_provider import GeminiProvider
from analyst.ai.ollama_provider import OllamaProvider
from analyst.ai.openai_provider import OpenAIProvider

TODAY = dt.date(2026, 12, 17)
SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "string"}, "maxItems": 2}},
          "required": ["items"], "additionalProperties": False}
MSG = [{"role": "user", "content": "Hi"}]


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "ai.db")
    yield c
    c.close()


# ---- pricing ---------------------------------------------------------------
def test_cost_from_built_in_prices():
    u = AIUsage(input_tokens=1_000_000, output_tokens=100_000, cached_tokens=400_000)
    # 600k uncached x $4 + 400k cached x $0.20 + 100k output x $20
    assert pricing.cost("anthropic", "claude-opus-5-5", u) == pytest.approx(2.4 + 0.08 + 2.0)


def test_cost_unknown_free_custom_and_scheduled_change():
    u = AIUsage(1_000_000, 1_000_000)
    assert pricing.cost("openai", "gpt-unknown", u) == 0 and pricing.price("openai", "gpt-unknown") is None
    assert pricing.cost("ollama", "llama9", u) == 0
    assert pricing.cost("openai", "gpt-x", u, custom={"gpt-x": {"input": 1, "output": 2}}) == 3
    assert pricing.cost("gemini", "gemini-3.8-flash", u, today=dt.date(2026, 12, 31)) == 4.5
    assert pricing.cost("gemini", "gemini-3.8-flash", u, today=dt.date(2027, 1, 1)) == 9.0


# ---- schema check ----------------------------------------------------------
@pytest.mark.parametrize(("value", "ok"), [
    ({"items": ["a"]}, True),
    ({"items": ["a", "b", "c"]}, False),
    ({"items": [1]}, False),
    ({}, False),
    ({"items": [], "extra": 1}, False),
    ([], False),
])
def test_schema_errors(value, ok):
    assert (registry.schema_errors(value, SCHEMA) == []) is ok


def test_enum_and_bool_is_not_a_number():
    assert registry.schema_errors("x", {"type": "string", "enum": ["a"]})
    assert registry.schema_errors(True, {"type": "integer"})


# ---- registry --------------------------------------------------------------
def test_complete_records_usage_and_uses_purpose_settings(conn, fake_ai):
    settings.set(conn, "ai.model_chat", "claude-haiku-5-5")
    settings.set(conn, "ai.effort", "xhigh")
    res = registry.complete(conn, "chat", "sys", MSG, today=TODAY)
    last = fake_ai.calls[-1]
    assert (last["model"], last["effort"], last["max_tokens"]) == ("claude-haiku-5-5", "medium", 8000)
    assert res.cost_usd == pytest.approx(0.00035)
    registry.complete(conn, "report", "sys", MSG, today=TODAY)
    assert fake_ai.calls[-1]["model"] == "claude-opus-5-5" and fake_ai.calls[-1]["effort"] == "xhigh"
    rows = conn.execute("SELECT purpose, model, input_tokens, output_tokens FROM ai_usage ORDER BY id").fetchall()
    assert [tuple(r) for r in rows] == [("chat", "claude-haiku-5-5", 1000, 500), ("report", "claude-opus-5-5", 1000, 500)]
    assert registry.month_cost(conn, TODAY) == pytest.approx(0.00035 + 0.014, abs=1e-4)


def test_unknown_purpose_and_missing_key(conn):
    with pytest.raises(ValueError):
        registry.complete(conn, "poetry", "sys", MSG)
    settings.set(conn, "ai.provider", "openai")
    with pytest.raises(AIError, match="No OpenAI API key"):
        registry.complete(conn, "chat", "sys", MSG)
    settings.set(conn, "ai.provider", "ollama")
    assert registry.available(conn)  # Ollama needs no key


def test_budget_stops_calls_and_notifies_once(conn, fake_ai, monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "send", lambda text, *a, **k: sent.append(text) or True)
    # A report is estimated at about 6,000 output tokens = US$0.12 on claude-opus-5-5.
    settings.set(conn, "ai.monthly_budget_usd", 0.2)
    conn.execute("INSERT INTO ai_usage (created_at, provider, model, purpose, cost_usd) "
                 "VALUES ('2026-12-01T00:00:00+00:00', 'anthropic', 'claude-opus-5-5', 'report', 0.1)")
    conn.commit()
    assert registry.complete(conn, "chat", "sys", MSG, today=TODAY).text  # a small chat still fits
    fake_ai.calls.clear()
    for _ in range(2):
        with pytest.raises(BudgetExceeded, match="December 2026"):
            registry.complete(conn, "report", "sys", MSG, today=TODAY)
    assert fake_ai.calls == [] and len(sent) == 1
    assert conn.execute("SELECT COUNT(*) FROM alert_log").fetchone()[0] == 1
    # Next month starts from zero.
    registry.complete(conn, "report", "sys", MSG, today=dt.date(2027, 1, 2))
    assert len(fake_ai.calls) == 1


def test_json_is_validated_and_fixed_once(conn, fake_ai):
    fake_ai.answers = ['{"items": [1]}', '{"items": ["a"]}']
    res = registry.complete(conn, "proposals", "sys", MSG, json_schema=SCHEMA, today=TODAY)
    assert res.data == {"items": ["a"]}
    retry = fake_ai.calls[1]["messages"]
    assert retry[-2] == {"role": "assistant", "content": '{"items": [1]}'}
    assert "$.items[0] should be string" in retry[-1]["content"]
    assert res.cost_usd == pytest.approx(0.028)  # both calls
    assert conn.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0] == 2


def test_json_that_stays_wrong_or_is_cut_off_fails(conn, fake_ai):
    fake_ai.answers = ["not json"]
    with pytest.raises(AIError, match="expected format"):
        registry.complete(conn, "proposals", "sys", MSG, json_schema=SCHEMA)
    fake_ai.answers, fake_ai.truncated = ['{"items": ['], True
    with pytest.raises(AIError, match="cut off"):
        registry.complete(conn, "proposals", "sys", MSG, json_schema=SCHEMA)


# ---- OpenAI ----------------------------------------------------------------
def openai_client(response):
    calls = []
    def create(**kw):
        calls.append(kw)
        return response
    return SimpleNamespace(responses=SimpleNamespace(create=create)), calls


def openai_response(text="{}", status="completed", reason=None, parts=None):
    usage = SimpleNamespace(input_tokens=200, output_tokens=50, input_tokens_details=SimpleNamespace(cached_tokens=80))
    return SimpleNamespace(output=[SimpleNamespace(type="message", content=parts or [])], output_text=text,
                           status=status, incomplete_details=SimpleNamespace(reason=reason) if reason else None,
                           error=None, usage=usage, model="gpt-6.2-sol")


def test_openai_request_shape():
    client, calls = openai_client(openai_response('{"items": []}'))
    res = OpenAIProvider(client).complete(system="sys", messages=MSG, model="gpt-6.2-sol", effort="high",
                                          max_tokens=900, json_schema=SCHEMA)
    kw = calls[0]
    assert kw["instructions"] == "sys" and kw["input"] == MSG and kw["max_output_tokens"] == 900
    assert kw["reasoning"] == {"effort": "high"} and kw["store"] is False
    assert kw["text"]["format"] == {"type": "json_schema", "name": "answer", "schema": SCHEMA, "strict": True}
    assert (res.text, res.usage.cached_tokens, res.truncated, res.provider) == ('{"items": []}', 80, False, "openai")


def test_openai_refusal_and_truncation():
    refusal = SimpleNamespace(type="refusal", refusal="I can't help with that.")
    client, _ = openai_client(openai_response(parts=[refusal]))
    with pytest.raises(AIError, match="refused"):
        OpenAIProvider(client).complete(system="s", messages=MSG, model="m", effort="low", max_tokens=10)
    client, _ = openai_client(openai_response("partial", status="incomplete", reason="max_output_tokens"))
    assert OpenAIProvider(client).complete(system="s", messages=MSG, model="m", effort="low", max_tokens=10).truncated


# ---- Gemini ----------------------------------------------------------------
def gemini_client(finish="STOP", text="ok"):
    calls = []
    usage = SimpleNamespace(prompt_token_count=300, candidates_token_count=40, thoughts_token_count=60,
                            cached_content_token_count=None)
    response = SimpleNamespace(text=text, usage_metadata=usage, prompt_feedback=None,
                               candidates=[SimpleNamespace(finish_reason=SimpleNamespace(value=finish))])
    def generate_content(**kw):
        calls.append(kw)
        return response
    return SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)), calls


def test_gemini_request_shape():
    client, calls = gemini_client()
    msgs = [*MSG, {"role": "assistant", "content": "Hello"}, {"role": "user", "content": "More"}]
    res = GeminiProvider(client).complete(system="sys", messages=msgs, model="gemini-3.8-flash", effort="max",
                                          max_tokens=700, json_schema=SCHEMA)
    kw = calls[0]
    assert [c.role for c in kw["contents"]] == ["user", "model", "user"]
    cfg = kw["config"]
    assert cfg.system_instruction == "sys" and cfg.max_output_tokens == 700
    assert cfg.response_mime_type == "application/json" and cfg.response_json_schema == SCHEMA
    assert cfg.thinking_config.thinking_level.value == "XHIGH"
    assert (res.usage.input_tokens, res.usage.output_tokens, res.truncated) == (300, 100, False)


def test_gemini_blocked_and_truncated():
    client, _ = gemini_client(finish="SAFETY")
    with pytest.raises(AIError, match="SAFETY"):
        GeminiProvider(client).complete(system="s", messages=MSG, model="m", effort="low", max_tokens=10)
    client, _ = gemini_client(finish="MAX_TOKENS")
    assert GeminiProvider(client).complete(system="s", messages=MSG, model="m", effort="low", max_tokens=10).truncated


# ---- Ollama ----------------------------------------------------------------
def ollama(handler):
    return OllamaProvider("http://127.0.0.1:11434/", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_ollama_request_shape():
    seen = {}
    def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen9:14b"}, {"name": "llama9:8b"}]})
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"model": "qwen9:14b", "message": {"role": "assistant", "content": " hi "},
                                         "done_reason": "length", "prompt_eval_count": 12, "eval_count": 3})
    p = ollama(handler)
    res = p.complete(system="sys", messages=MSG, model="qwen9:14b", effort="high", max_tokens=99, json_schema=SCHEMA)
    assert seen["messages"][0] == {"role": "system", "content": "sys"} and seen["stream"] is False
    assert seen["format"] == SCHEMA and seen["options"] == {"num_predict": 99}
    assert (res.text, res.truncated, res.usage.input_tokens) == ("hi", True, 12)
    assert p.list_models() == ["llama9:8b", "qwen9:14b"]
    assert pricing.cost("ollama", res.model, res.usage) == 0


def test_ollama_errors_are_readable():
    def down(request):
        raise httpx.ConnectError("refused")
    with pytest.raises(AIError, match="not running"):
        ollama(down).complete(system="s", messages=MSG, model="x", effort="low", max_tokens=5)
    with pytest.raises(AIError, match="ollama pull x"):
        ollama(lambda r: httpx.Response(404, json={})).complete(system="s", messages=MSG, model="x", effort="low",
                                                               max_tokens=5)
    assert ollama(down).list_models() == []


# ---- API -------------------------------------------------------------------
ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from analyst import jobs, sample
    from analyst.api.app import create_app
    path = tmp_path / "app.db"
    sample.generate(db.connect(path), today=dt.date.today())
    monkeypatch.setattr(jobs, "DB_PATH", str(path))
    monkeypatch.setenv("ANALYST_SCHEDULER", "0")
    with TestClient(create_app(port=8000, launch_token="t" * 64), base_url=ORIGIN, headers={"Origin": ORIGIN}) as c:
        c.get(f"/auth/launch?token={'t' * 64}", follow_redirects=False)
        yield c


def test_chat_needs_a_configured_provider(client):
    r = client.post("/api/chat", json={"message": "How is the channel?"})
    assert r.status_code == 503 and "Claude API key" in r.json()["detail"]


def test_chat_returns_cost_per_answer(client, fake_ai):
    fake_ai.answers = ["Views are up."]
    r = client.post("/api/chat", json={"message": "How is the channel?"}).json()
    assert r["answer"] == "Views are up." and r["message"]["cost_usd"] == pytest.approx(0.014)
    assert client.get("/api/chat").json()[-1]["cost_usd"] == pytest.approx(0.014)
    usage = client.get("/api/ai/usage").json()
    assert usage["total_usd"] == pytest.approx(0.014) and usage["items"][0]["purpose"] == "chat"
    assert usage["budget_usd"] == 5.0
    assert client.get("/api/status").json()["ai_cost_month"] == pytest.approx(0.014)


def test_chat_over_budget_shows_the_reason(client, fake_ai):
    client.put("/api/settings", json={"ai.monthly_budget_usd": 0})
    r = client.post("/api/chat", json={"message": "Hi"})
    assert r.status_code == 502 and "budget" in r.json()["detail"]


def test_ai_endpoints(client, fake_ai):
    p = client.get("/api/ai/providers").json()
    assert p["active"] == "anthropic" and [x["name"] for x in p["providers"]] == list(registry.PROVIDERS)
    models = client.get("/api/ai/models?provider=openai").json()
    assert models[0] == {"id": "gpt-6.2-sol", "price": pricing.PRICES["gpt-6.2-sol"]}
    assert client.get("/api/ai/models?provider=skynet").status_code == 404
    assert client.post("/api/ai/test").json()["ok"] is True
    assert client.get("/api/ai/usage?month=2026-13").status_code == 400


def test_ai_test_without_key(client):
    r = client.post("/api/ai/test")
    assert r.status_code == 400 and "Settings > AI" in r.json()["detail"]
