"""Secrets (API keys, tokens) in the OS keychain. The only module that reads or writes them.

Backends, chosen with ANALYST_SECRETS:
  keyring (default)  macOS Keychain / Windows Credential Manager, service "social-analyst"
  memory             in-process dict, for tests and CI
  env                read-only, ANALYST_SECRET_<NAME> variables, for dev

There is never a silent fallback to a text file. Values are never logged or returned by the API;
status() only gives a short hint.
"""

from __future__ import annotations

import os
import threading

SERVICE = "social-analyst"

NAMES = (
    "anthropic_api_key",
    "openai_api_key",
    "gemini_api_key",
    "telegram_bot_token",
    "google_oauth_client",
    "youtube_refresh_token",
    "instagram_token",
    "meta_app_secret",
    "facebook_page_token",
    "tiktok_client_secret",
    "tiktok_access_token",
    "tiktok_refresh_token",
    "google_cloud_refresh_token",
    "cookie_secret",
)

_memory: dict[str, str] = {}
_memory_lock = threading.Lock()


class SecretsError(RuntimeError):
    pass


def _check(name: str) -> None:
    if name not in NAMES:
        raise KeyError(f"Unknown secret: {name}")


def backend() -> str:
    value = os.environ.get("ANALYST_SECRETS", "keyring")
    if value not in ("keyring", "memory", "env"):
        raise SecretsError(f"ANALYST_SECRETS must be keyring, memory, or env, not {value!r}.")
    return value


def get_secret(name: str) -> str | None:
    _check(name)
    kind = backend()
    if kind == "memory":
        with _memory_lock:
            return _memory.get(name)
    if kind == "env":
        return os.environ.get(f"ANALYST_SECRET_{name.upper()}") or None
    import keyring
    import keyring.errors
    try:
        return keyring.get_password(SERVICE, name)
    except keyring.errors.KeyringError as e:
        raise SecretsError(f"Could not read {name} from the keychain: {type(e).__name__}") from None


def set_secret(name: str, value: str) -> None:
    _check(name)
    if not value:
        raise ValueError("A secret cannot be empty. Use delete_secret() instead.")
    kind = backend()
    if kind == "memory":
        with _memory_lock:
            _memory[name] = value
        return
    if kind == "env":
        raise SecretsError("The env secrets backend is read-only. Set ANALYST_SECRET_<NAME> instead.")
    import keyring
    import keyring.errors
    try:
        keyring.set_password(SERVICE, name, value)
    except keyring.errors.KeyringError as e:
        raise SecretsError(f"Could not save {name} in the keychain: {type(e).__name__}") from None


def delete_secret(name: str) -> None:
    """Delete a secret. Deleting one that is not set is not an error."""
    _check(name)
    kind = backend()
    if kind == "memory":
        with _memory_lock:
            _memory.pop(name, None)
        return
    if kind == "env":
        raise SecretsError("The env secrets backend is read-only.")
    import keyring
    import keyring.errors
    try:
        keyring.delete_password(SERVICE, name)
    except keyring.errors.PasswordDeleteError:
        pass  # not set
    except keyring.errors.KeyringError as e:
        raise SecretsError(f"Could not delete {name} from the keychain: {type(e).__name__}") from None


def hint(value: str | None) -> str | None:
    """The last 4 characters, only for values long enough that this reveals little."""
    if not value:
        return None
    return f"…{value[-4:]}" if len(value) >= 12 else "…"


def status() -> dict[str, dict]:
    """{name: {"set": bool, "hint": "…ab12"}} for every known secret. Never the values."""
    out = {}
    for name in NAMES:
        value = get_secret(name)
        out[name] = {"set": bool(value), "hint": hint(value)}
    return out


def clear_memory() -> None:
    """Tests only: empty the memory backend."""
    with _memory_lock:
        _memory.clear()
