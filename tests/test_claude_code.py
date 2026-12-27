"""The Claude plan provider: Rama's own Claude Code runs `claude -p` (BLUEPRINT section 26.1).

No test starts the real Claude Code: `FakeClaude` stands in for `subprocess.run` (AGENTS.md rule 8).
"""

import json
import os
import subprocess
from pathlib import Path

import pytest

from analyst import db, settings
from analyst.ai import claude_code_provider as cc
from analyst.ai import registry
from analyst.ai.base import AIError

FIND = cc._candidates  # the real search; conftest hides it from every other test
SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"],
          "additionalProperties": False}


def answer(result: str = "OK", **extra) -> dict:
    """The shape of `claude -p --output-format json` (checked against Claude Code 2.1.318)."""
    out = {"type": "result", "subtype": "success", "is_error": False, "result": result, "num_turns": 1,
           "stop_reason": "end_turn", "total_cost_usd": 0.0123,
           "usage": {"input_tokens": 10, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 500,
                     "output_tokens": 50},
           "modelUsage": {"claude-sonnet-5-5": {"inputTokens": 10, "outputTokens": 50}}}
    out.update(extra)
    return out


class FakeClaude:
    def __init__(self, *outputs, returncode: int = 0, stderr: str = "", error: Exception | None = None):
        self.outputs = list(outputs) or [answer()]
        self.returncode, self.stderr, self.error = returncode, stderr, error
        self.calls: list[dict] = []

    def __call__(self, cmd, **kw):
        system_file = Path(cmd[cmd.index("--system-prompt-file") + 1])
        self.calls.append({"cmd": cmd, "system": system_file.read_text(encoding="utf-8"),
                           "system_file": system_file, **kw})
        if self.error:
            raise self.error
        out = self.outputs.pop(0) if len(self.outputs) > 1 else self.outputs[0]
        stdout = out if isinstance(out, str) else json.dumps(out)
        return subprocess.CompletedProcess(cmd, self.returncode, stdout=stdout, stderr=self.stderr)


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "cc.db")
    settings.set(c, "ai.provider", "claude_code")
    settings.set(c, "ai.model_report", "default")
    settings.set(c, "ai.model_chat", "default")
    yield c
    c.close()


@pytest.fixture
def claude(monkeypatch, tmp_path):
    """A Claude Code program that exists, and a fake run in place of it."""
    binary = tmp_path / "bin" / "claude"
    binary.parent.mkdir()
    binary.write_text("#!/bin/sh\nexit 1\n")
    binary.chmod(0o755)
    monkeypatch.setattr(cc, "_candidates", lambda: [binary])
    fake = FakeClaude()
    monkeypatch.setattr(cc, "RUN", fake)
    fake.binary = binary
    return fake


def _flag(cmd: list[str], name: str) -> str:
    return cmd[cmd.index(name) + 1]


def test_runs_claude_code_without_tools_settings_or_mcp(claude, conn):
    res = registry.complete(conn, "report", "You are the analyst.", [{"role": "user", "content": "DATA"}])
    assert res.text == "OK" and res.provider == "claude_code" and res.model == "claude-sonnet-5-5"
    call = claude.calls[0]
    cmd = call["cmd"]
    assert cmd[0] == str(claude.binary) and cmd[1] == "-p" and _flag(cmd, "--output-format") == "json"
    assert _flag(cmd, "--tools") == ""  # no tools: no files, commands, or web
    for flag in ("--restricted", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"):
        assert flag in cmd
    assert _flag(cmd, "--max-turns") == "3" and _flag(cmd, "--effort") == "high"
    assert "--model" not in cmd  # "default" = the plan's own default model
    assert "--bare" not in cmd  # bare mode does not use the plan's sign-in
    assert call["input"] == "DATA" and call["system"] == "You are the analyst."
    assert call["timeout"] == cc.TIMEOUT and Path(call["cwd"]) == cc.work_dir()
    assert not call["system_file"].exists()  # removed after the call
    assert list(cc.work_dir().iterdir()) == []  # nothing for Claude Code to find there


def test_environment_is_an_allowlist(monkeypatch, claude, conn):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANALYST_LAUNCH_TOKEN", "OPENAI_API_KEY",
                 "ANALYST_CLOUD_CLIENT_SECRET", "SOMETHING_ELSE"):
        monkeypatch.setenv(name, "x-secret-value")
    registry.complete(conn, "chat", "S", [{"role": "user", "content": "Q"}])
    env = claude.calls[0]["env"]
    assert "x-secret-value" not in env.values()
    assert set(env) <= set(cc.ENV_KEEP) | set(cc.ENV_SET)
    assert env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1" and env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
    assert env["PATH"].split(os.pathsep)[0] == str(claude.binary.parent)


def test_json_answers_use_the_structured_output(claude, conn):
    claude.outputs = [answer(result="not used", structured_output={"answer": "fine"}, num_turns=2)]
    res = registry.complete(conn, "proposals", "S", [{"role": "user", "content": "Q"}], json_schema=SCHEMA)
    assert res.data == {"answer": "fine"}
    assert json.loads(_flag(claude.calls[0]["cmd"], "--json-schema")) == SCHEMA


def test_a_wrong_json_answer_is_fixed_once(claude, conn):
    claude.outputs = [answer(result="{}", structured_output={}), answer(structured_output={"answer": "ok"})]
    res = registry.complete(conn, "proposals", "S", [{"role": "user", "content": "Q"}], json_schema=SCHEMA)
    assert res.data == {"answer": "ok"} and len(claude.calls) == 2
    assert "<conversation>" in claude.calls[1]["input"]  # the retry carries the first answer


def test_usage_is_recorded_without_cost_and_ignores_the_budget(claude, conn):
    settings.set(conn, "ai.monthly_budget_usd", 0)
    res = registry.complete(conn, "report", "S", [{"role": "user", "content": "Q"}])
    assert res.cost_usd == 0
    row = dict(conn.execute("SELECT * FROM ai_usage").fetchone())
    assert row["provider"] == "claude_code" and row["model"] == "claude-sonnet-5-5"
    assert (row["input_tokens"], row["cached_tokens"], row["output_tokens"], row["cost_usd"]) == (1510, 500, 50, 0)


def test_model_choice_and_conversation(claude, conn):
    settings.set(conn, "ai.model_chat", "opus")
    msgs = [{"role": "user", "content": "First question"}, {"role": "assistant", "content": "First answer"},
            {"role": "user", "content": "And now?"}]
    registry.complete(conn, "chat", "S", msgs)
    call = claude.calls[0]
    assert _flag(call["cmd"], "--model") == "opus" and _flag(call["cmd"], "--effort") == "medium"
    assert call["input"].startswith("<conversation>\n<user>\nFirst question\n</user>")
    assert "<assistant>\nFirst answer\n</assistant>" in call["input"] and call["input"].endswith("And now?")


@pytest.mark.parametrize(("output", "returncode", "stderr", "message"), [
    (answer(is_error=True, result="Not logged in · Please run /login"), 1, "", cc.NOT_SIGNED_IN),
    (answer(is_error=True, result="Claude usage limit reached. Resets 5pm."), 1, "",
     "Claude Code error: Claude usage limit reached. Resets 5pm."),
    ("", 1, "boom", "Claude Code error: boom"),
    ("[1, 2]", 0, "", "Claude Code error: exit code 0"),
    (answer(result="x" * 500, is_error=True), 1, "", "Claude Code error: " + "x" * 297 + "..."),
])
def test_errors_become_clear_messages(claude, conn, output, returncode, stderr, message):
    claude.outputs, claude.returncode, claude.stderr = [output], returncode, stderr
    with pytest.raises(AIError) as e:
        registry.complete(conn, "chat", "S", [{"role": "user", "content": "Q"}])
    assert str(e.value) == message


@pytest.mark.parametrize(("error", "message"), [
    (subprocess.TimeoutExpired("claude", 900), "Claude Code did not answer within 15 minutes."),
    (PermissionError("not allowed"), "Claude Code could not start: not allowed"),
])
def test_start_problems(claude, conn, error, message):
    claude.error = error
    with pytest.raises(AIError, match=message):
        registry.complete(conn, "chat", "S", [{"role": "user", "content": "Q"}])
    assert not claude.calls[0]["system_file"].exists()


def test_a_cut_off_json_answer_is_an_error(claude, conn):
    claude.outputs = [answer(subtype="error_max_turns", result="")]
    with pytest.raises(AIError, match="cut off"):
        registry.complete(conn, "proposals", "S", [{"role": "user", "content": "Q"}], json_schema=SCHEMA)


def test_not_installed(conn):
    assert not registry.available(conn)
    assert registry.not_ready_message(conn) == cc.INSTALL
    with pytest.raises(AIError, match="was not found"):
        registry.complete(conn, "chat", "S", [{"role": "user", "content": "Q"}])
    assert cc.ClaudeCodeProvider().list_models() == ["default", "opus", "sonnet", "haiku"]


def test_no_claude_key_points_to_the_plan(conn):
    settings.set(conn, "ai.provider", "anthropic")
    assert "Claude plan" in registry.not_ready_message(conn)


@pytest.mark.skipif(os.name == "nt", reason="the Mac and Linux locations")
def test_finds_claude_code_outside_the_short_app_path(monkeypatch, tmp_path):
    monkeypatch.setattr(cc, "_candidates", FIND)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))  # a Mac app started from Finder has a short PATH
    local = tmp_path / ".local" / "bin" / "claude"
    local.parent.mkdir(parents=True)
    local.write_text("#!/bin/sh\n")
    local.chmod(0o644)
    assert cc.find_binary() != local  # not executable
    local.chmod(0o755)
    assert cc.find_binary() == local
    assert cc.configured()


# ---- the API: provider list, test, and the Claude Code connection (BLUEPRINT section 26.4) ----------
ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def client(tmp_path, monkeypatch):
    import datetime as dt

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


class FakeCli:
    def __init__(self, add_code: int = 0):
        self.add_code = add_code
        self.calls: list[dict] = []

    def __call__(self, args, **kw):
        self.calls.append({"args": args, **kw})
        code = self.add_code if args[2] == "add" else 1  # remove fails: nothing was added before
        return subprocess.CompletedProcess(args, code, stdout="", stderr="" if code == 0 else "No server found")


def test_choose_the_claude_plan_and_test_it(client, claude):
    providers = client.get("/api/ai/providers").json()["providers"]
    plan = next(p for p in providers if p["name"] == "claude_code")
    assert plan == {"name": "claude_code", "label": "Claude plan", "configured": True, "secret": None,
                    "default_models": ["default", "default"]}
    assert client.put("/api/settings", json={"ai.provider": "claude_code", "ai.model_chat": "default"}).status_code == 200
    assert [m["id"] for m in client.get("/api/ai/models?provider=claude_code").json()] == cc.MODELS
    r = client.post("/api/ai/test").json()
    assert r["message"] == "Claude plan answered with claude-sonnet-5-5 (no API cost: it uses your Claude plan)."


def test_claude_code_link_without_claude_code(client):
    link = client.get("/api/ai/claude-code").json()
    assert link["found"] is False and link["name"] == "social-analyst"
    cmd = link["command"]
    assert cmd.startswith("claude mcp add --scope user --env ANALYST_DATA_DIR=")
    assert " --transport stdio social-analyst -- " in cmd and cmd.endswith(" mcp")
    r = client.post("/api/ai/claude-code/connect")
    assert r.status_code == 502 and r.json()["detail"] == cc.INSTALL


def test_connect_claude_code(client, claude, monkeypatch):
    from analyst import mcp_link, paths
    fake = FakeCli()
    monkeypatch.setattr(mcp_link, "RUN", fake)
    r = client.post("/api/ai/claude-code/connect")
    assert r.status_code == 200 and r.json()["ok"] is True
    remove, add = (c["args"] for c in fake.calls)
    assert remove == [str(claude.binary), "mcp", "remove", "--scope", "user", "social-analyst"]
    assert add[:9] == [str(claude.binary), "mcp", "add", "--scope", "user", "--env",
                       f"ANALYST_DATA_DIR={paths.data_dir().resolve()}", "--transport", "stdio"]
    assert add[9:11] == ["social-analyst", "--"] and add[-1] == "mcp" and "-m" in add  # dev: python -m analyst
    assert "x-secret" not in json.dumps(fake.calls[1]["env"])

    monkeypatch.setattr(mcp_link, "RUN", FakeCli(add_code=1))
    r = client.post("/api/ai/claude-code/connect")
    assert r.status_code == 502 and r.json()["detail"] == "Claude Code could not add the connection: No server found"


def test_the_server_command_follows_the_database(monkeypatch, tmp_path):
    import sys

    from analyst import mcp_link
    monkeypatch.setenv("ANALYST_DB", str(tmp_path / "other.db"))
    assert mcp_link.server_command() == [sys.executable, "-m", "analyst", "--db", str((tmp_path / "other.db").resolve()),
                                         "mcp"]
    monkeypatch.delenv("ANALYST_DB")
    monkeypatch.setattr(sys, "frozen", True, raising=False)  # the installed app: the engine binary itself
    assert mcp_link.server_command() == [sys.executable, "mcp"]
