import pytest

from analyst import secrets


def test_memory_backend_roundtrip():
    assert secrets.get_secret("telegram_bot_token") is None
    secrets.set_secret("telegram_bot_token", "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    assert secrets.get_secret("telegram_bot_token") == "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    secrets.delete_secret("telegram_bot_token")
    secrets.delete_secret("telegram_bot_token")  # deleting twice is fine
    assert secrets.get_secret("telegram_bot_token") is None


def test_status_never_returns_values():
    secrets.set_secret("anthropic_api_key", "sk-ant-test-0123456789abcd")
    secrets.set_secret("openai_api_key", "short")
    st = secrets.status()
    assert set(st) == set(secrets.NAMES)
    assert st["anthropic_api_key"] == {"set": True, "hint": "…abcd"}
    assert st["openai_api_key"] == {"set": True, "hint": "…"}
    assert st["gemini_api_key"] == {"set": False, "hint": None}
    assert "sk-ant" not in repr(st)


def test_unknown_name_rejected():
    with pytest.raises(KeyError):
        secrets.get_secret("password")
    with pytest.raises(KeyError):
        secrets.set_secret("password", "x")


def test_empty_value_rejected():
    with pytest.raises(ValueError):
        secrets.set_secret("openai_api_key", "")


def test_env_backend_is_read_only(monkeypatch):
    monkeypatch.setenv("ANALYST_SECRETS", "env")
    monkeypatch.setenv("ANALYST_SECRET_TELEGRAM_BOT_TOKEN", "from-env")
    assert secrets.get_secret("telegram_bot_token") == "from-env"
    assert secrets.get_secret("openai_api_key") is None
    with pytest.raises(secrets.SecretsError):
        secrets.set_secret("openai_api_key", "x")


def test_unknown_backend(monkeypatch):
    monkeypatch.setenv("ANALYST_SECRETS", "file")
    with pytest.raises(secrets.SecretsError):
        secrets.get_secret("openai_api_key")


def test_keyring_backend_uses_service(monkeypatch):
    import keyring

    store = {}
    monkeypatch.setenv("ANALYST_SECRETS", "keyring")
    monkeypatch.setattr(keyring, "get_password", lambda s, n: store.get((s, n)))
    monkeypatch.setattr(keyring, "set_password", lambda s, n, v: store.__setitem__((s, n), v))
    secrets.set_secret("youtube_refresh_token", "1//abc")
    assert store == {("social-analyst", "youtube_refresh_token"): "1//abc"}
    assert secrets.get_secret("youtube_refresh_token") == "1//abc"


def test_consumers_read_from_secrets():
    from analyst import notify, telegram_bot
    from analyst.ai import registry
    from analyst.collectors import youtube

    assert not registry.configured("anthropic") and not notify.configured() and telegram_bot.from_secrets() is None
    assert not youtube.connected()
    secrets.set_secret("anthropic_api_key", "sk-ant-test-0123456789abcd")
    secrets.set_secret("telegram_bot_token", "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    secrets.set_secret("google_oauth_client", '{"installed": {"client_id": "id", "client_secret": "cs"}}')
    secrets.set_secret("youtube_refresh_token", "1//abc")
    assert not registry.configured("openai") and not registry.configured("gemini")
    secrets.set_secret("openai_api_key", "sk-test-openai-0123456789")
    secrets.set_secret("gemini_api_key", "test-gemini-0123456789")
    assert registry.configured("openai") and registry.configured("gemini")
    assert registry.configured("anthropic") and telegram_bot.from_secrets() is not None
    assert youtube.connected()
    creds = youtube.stored_credentials()
    assert (creds.client_id, creds.client_secret, creds.refresh_token) == ("id", "cs", "1//abc")
