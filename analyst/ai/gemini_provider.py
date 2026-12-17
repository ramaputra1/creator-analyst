"""Gemini through the official `google-genai` SDK (JSON schema output)."""

from __future__ import annotations

import os

from google import genai
from google.genai import errors, types

from analyst import secrets
from analyst.ai.base import AIError, AIResult, AIUsage

MODELS = ["gemini-3.8-flash"]
# Our effort names -> types.ThinkingLevel. Gemini has no "max"; xhigh is the highest.
EFFORT = {"low": "LOW", "medium": "MEDIUM", "high": "HIGH", "xhigh": "XHIGH", "max": "XHIGH"}
BLOCKED = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "MODEL_ARMOR"}


def _key() -> str | None:
    return secrets.get_secret("gemini_api_key") or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")


def configured() -> bool:
    return bool(_key())


class GeminiProvider:
    name = "gemini"

    def __init__(self, client: genai.Client | None = None):
        self._client = client

    @property
    def client(self) -> genai.Client:
        if self._client is None:
            self._client = genai.Client(api_key=_key())
        return self._client

    def complete(self, *, system: str, messages: list[dict], model: str, effort: str,
                 max_tokens: int, json_schema: dict | None = None) -> AIResult:
        config = types.GenerateContentConfig(
            system_instruction=system,
            max_output_tokens=max_tokens,
            thinking_config=types.ThinkingConfig(thinking_level=EFFORT.get(effort, "MEDIUM")),
        )
        if json_schema:
            config.response_mime_type = "application/json"
            config.response_json_schema = json_schema
        contents = [types.Content(role="model" if m["role"] == "assistant" else "user",
                                  parts=[types.Part.from_text(text=m["content"])]) for m in messages]
        response = self.client.models.generate_content(model=model, contents=contents, config=config)

        feedback = getattr(response, "prompt_feedback", None)
        if feedback and getattr(feedback, "block_reason", None):
            raise AIError(f"Gemini blocked this request ({feedback.block_reason}).")
        candidate = (response.candidates or [None])[0]
        reason = getattr(candidate, "finish_reason", None)
        finish = str(getattr(reason, "value", reason) or "")
        if finish in BLOCKED:
            raise AIError(f"Gemini stopped the answer ({finish}).")
        m = response.usage_metadata
        usage = AIUsage(
            input_tokens=(m.prompt_token_count or 0) if m else 0,
            # Thinking tokens are billed as output.
            output_tokens=((m.candidates_token_count or 0) + (m.thoughts_token_count or 0)) if m else 0,
            cached_tokens=(m.cached_content_token_count or 0) if m else 0,
        )
        return AIResult(text=(response.text or "").strip(), usage=usage, provider=self.name,
                        model=model, truncated=finish == "MAX_TOKENS")

    def list_models(self) -> list[str]:
        try:
            found = sorted(m.name.removeprefix("models/") for m in self.client.models.list()
                           if "gemini" in (m.name or "") and "generateContent" in (m.supported_actions or []))
        except errors.APIError:
            return MODELS
        return found or MODELS

    def test(self) -> str:
        res = self.complete(system="Reply with the single word OK.", messages=[{"role": "user", "content": "Test"}],
                            model=MODELS[0], effort="low", max_tokens=200)
        return f"Gemini answered with {res.model}."
