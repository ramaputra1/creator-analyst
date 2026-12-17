"""Claude through the `anthropic` SDK (moved from analyst/ai.py without changing the request)."""

from __future__ import annotations

import os

import anthropic

from analyst import secrets
from analyst.ai.base import AIError, AIResult, AIUsage

# Models with a server-side fallback when the main model refuses (claude-haiku-5-5 has none).
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5"}
MODELS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]


def configured() -> bool:
    # The key in the keychain, or credentials the SDK finds by itself (env or the `ant auth login` profile).
    return bool(secrets.get_secret("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY")
                or os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("ANTHROPIC_PROFILE"))


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, client: anthropic.Anthropic | None = None):
        self._client = client

    @property
    def client(self) -> anthropic.Anthropic:
        if self._client is None:
            key = secrets.get_secret("anthropic_api_key")
            self._client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        return self._client

    def complete(self, *, system: str, messages: list[dict], model: str, effort: str,
                 max_tokens: int, json_schema: dict | None = None) -> AIResult:
        output_config: dict = {"effort": effort}  # always explicit: the Opus 5.5 default is medium
        if json_schema:
            output_config["format"] = {"type": "json_schema", "schema": json_schema}
        extra: dict = {}
        if model in FALLBACK_MODELS:
            # If the main model refuses, the API automatically retries with a fallback model.
            extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        with self.client.beta.messages.stream(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
            output_config=output_config,
            cache_control={"type": "ephemeral"},  # repeated conversations get cheaper
            **extra,
        ) as stream:
            message = stream.get_final_message()

        if message.stop_reason == "refusal":
            raise AIError("Claude refused this request.")
        text = "".join(b.text for b in message.content if b.type == "text").strip()
        u = message.usage
        cached = getattr(u, "cache_read_input_tokens", 0) or 0
        written = getattr(u, "cache_creation_input_tokens", 0) or 0
        usage = AIUsage(input_tokens=u.input_tokens + cached + written, output_tokens=u.output_tokens,
                        cached_tokens=cached)
        return AIResult(text=text, usage=usage, provider=self.name, model=getattr(message, "model", None) or model,
                        truncated=message.stop_reason == "max_tokens")

    def list_models(self) -> list[str]:
        try:
            found = [m.id for m in self.client.models.list(limit=100)]
        except anthropic.APIError:
            return MODELS
        return found or MODELS

    def test(self) -> str:
        model = MODELS[-1]
        res = self.complete(system="Reply with the single word OK.", messages=[{"role": "user", "content": "Test"}],
                            model=model, effort="low", max_tokens=200)
        return f"Claude answered with {res.model}."
