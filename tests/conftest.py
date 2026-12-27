import pytest

from analyst import mcp_link, schedule, secrets, telegram_bot
from analyst.ai import claude_code_provider, registry
from analyst.ai.base import AIResult, AIUsage
from analyst.cloud import sync as cloud_sync
from analyst.oauth import google_cloud


def _no_drive():
    raise AssertionError("a test reached the real Google Drive; pass a fake Drive or patch sync.new_drive")


def _no_claude(*args, **kwargs):
    raise AssertionError("a test started the real Claude Code; use the fake in tests/test_claude_code.py")


class FakeProvider:
    """Answers AI calls from a queue; never touches the network (AGENTS.md rule 8)."""

    name = "fake"

    def __init__(self, *answers: str, usage: AIUsage | None = None, truncated: bool = False):
        self.answers = list(answers) or ["OK"]
        self.usage = usage or AIUsage(input_tokens=1000, output_tokens=500)
        self.truncated = truncated
        self.calls: list[dict] = []

    def complete(self, **kw) -> AIResult:
        self.calls.append(kw)
        text = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return AIResult(text=text, usage=self.usage, provider=self.name, model=kw["model"], truncated=self.truncated)

    def list_models(self) -> list[str]:
        return ["fake-model"]

    def test(self) -> str:
        return "Fake answered."


@pytest.fixture
def fake_ai(monkeypatch):
    """Route every registry call to a FakeProvider. Set answers with fake_ai.answers = [...]."""
    fake = FakeProvider()
    monkeypatch.setattr(registry, "OVERRIDE", fake)
    return fake


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """No test touches the real keychain, the repo's data folder, or credentials from the shell."""
    monkeypatch.setenv("ANALYST_SECRETS", "memory")
    monkeypatch.setenv("ANALYST_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ANALYST_CONFIG", str(tmp_path / "no-config.yaml"))
    for name in ("ANALYST_DB", "ANALYST_DEV", "ANALYST_LAUNCH_TOKEN", "ANALYST_PARENT_PID",
                 "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "OPENAI_API_KEY",
                 "GEMINI_API_KEY", "GOOGLE_API_KEY", "ANALYST_CLOUD_CLIENT_ID", "ANALYST_CLOUD_CLIENT_SECRET",
                 "ANALYST_CLOUD_WEB_URL"):
        monkeypatch.delenv(name, raising=False)
    secrets.clear_memory()
    monkeypatch.setattr(telegram_bot, "_pairing", None)
    monkeypatch.setattr(schedule, "ACTIVE", None)
    monkeypatch.setattr(registry, "OVERRIDE", None)
    # A cloud_client.json from a local sidecar build must not turn cloud history on in tests.
    monkeypatch.setattr(google_cloud, "CLIENT_FILE", tmp_path / "no-cloud-client.json")
    google_cloud.forget_access_token()
    monkeypatch.setattr(cloud_sync, "new_drive", _no_drive)  # tests pass a fake Drive (rule 8)
    # Claude Code may be installed on the test computer: never find it, never start it.
    monkeypatch.setattr(claude_code_provider, "_candidates", list)
    monkeypatch.setattr(claude_code_provider, "RUN", _no_claude)
    monkeypatch.setattr(mcp_link, "RUN", _no_claude)
    yield
    secrets.clear_memory()
