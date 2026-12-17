"""OpenAI through the official `openai` SDK (Responses API, strict JSON schema output)."""

from __future__ import annotations

import os

import openai

from analyst import secrets
from analyst.ai.base import AIError, AIResult, AIUsage

MODELS = ["gpt-6.2-sol", "gpt-6-luna"]
# Our effort names -> OpenAI reasoning effort (openai.types.shared.ReasoningEffort).
EFFORT = {"low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh", "max": "max"}


def configured() -> bool:
    return bool(secrets.get_secret("openai_api_key") or os.environ.get("OPENAI_API_KEY"))


class OpenAIProvider:
    name = "openai"

    def __init__(self, client: openai.OpenAI | None = None):
        self._client = client

    @property
    def client(self) -> openai.OpenAI:
        if self._client is None:
            key = secrets.get_secret("openai_api_key")
            self._client = openai.OpenAI(api_key=key) if key else openai.OpenAI()
        return self._client

    def complete(self, *, system: str, messages: list[dict], model: str, effort: str,
                 max_tokens: int, json_schema: dict | None = None) -> AIResult:
        kwargs: dict = {}
        if json_schema:
            kwargs["text"] = {"format": {"type": "json_schema", "name": "answer", "schema": json_schema,
                                         "strict": True}}
        response = self.client.responses.create(
            model=model,
            instructions=system,
            input=[{"role": m["role"], "content": m["content"]} for m in messages],
            max_output_tokens=max_tokens,
            reasoning={"effort": EFFORT.get(effort, "medium")},
            store=False,  # nothing about Rama's channel is kept on OpenAI's side
            **kwargs,
        )
        for item in response.output or []:
            for part in getattr(item, "content", None) or []:
                if getattr(part, "type", None) == "refusal":
                    raise AIError(f"OpenAI refused this request: {part.refusal}")
        if response.status == "failed":
            raise AIError(f"OpenAI could not answer: {getattr(response.error, 'message', 'unknown error')}")
        reason = getattr(response.incomplete_details, "reason", None)
        if response.status == "incomplete" and reason == "content_filter":
            raise AIError("OpenAI stopped the answer with its content filter.")
        u = response.usage
        cached = getattr(getattr(u, "input_tokens_details", None), "cached_tokens", 0) or 0
        usage = AIUsage(input_tokens=u.input_tokens if u else 0, output_tokens=u.output_tokens if u else 0,
                        cached_tokens=cached)
        return AIResult(text=(response.output_text or "").strip(), usage=usage, provider=self.name,
                        model=response.model or model, truncated=response.status == "incomplete")

    def list_models(self) -> list[str]:
        try:
            found = sorted(m.id for m in self.client.models.list() if m.id.startswith(("gpt-", "o")))
        except openai.OpenAIError:
            return MODELS
        return found or MODELS

    def test(self) -> str:
        res = self.complete(system="Reply with the single word OK.", messages=[{"role": "user", "content": "Test"}],
                            model=MODELS[-1], effort="low", max_tokens=200)
        return f"OpenAI answered with {res.model}."
