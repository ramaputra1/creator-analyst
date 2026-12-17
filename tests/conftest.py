import pytest

from analyst import secrets


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """No test touches the real keychain, the repo's data folder, or credentials from the shell."""
    monkeypatch.setenv("ANALYST_SECRETS", "memory")
    monkeypatch.setenv("ANALYST_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ANALYST_CONFIG", str(tmp_path / "no-config.yaml"))
    for name in ("ANALYST_DB", "ANALYST_DEV", "ANALYST_LAUNCH_TOKEN", "ANALYST_PARENT_PID", "TELEGRAM_CHAT_ID",
                 "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    secrets.clear_memory()
    yield
    secrets.clear_memory()
