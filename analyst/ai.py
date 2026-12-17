"""Single entry point for every Claude call."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

import anthropic

from analyst import secrets

MODEL = os.environ.get("ANALYST_MODEL", "claude-opus-5-5")
PRICE_IN, PRICE_OUT = 4.0, 20.0  # US$ per 1 million tokens (Claude Opus 5.5)


@dataclass
class Result:
    text: str
    cost_usd: float
    truncated: bool


def available() -> bool:
    # The key in the keychain, or credentials the SDK finds by itself (env or the `ant auth login` profile).
    return bool(secrets.get_secret("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY")
                or os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("ANTHROPIC_PROFILE"))


def _client() -> anthropic.Anthropic:
    key = secrets.get_secret("anthropic_api_key")
    return anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()


def call(system: str, messages: list[dict], *, effort: str = "high", max_tokens: int = 32000,
         schema: dict | None = None, client: anthropic.Anthropic | None = None) -> Result:
    client = client or _client()
    output_config: dict = {"effort": effort}
    if schema:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=messages,
        output_config=output_config,
        cache_control={"type": "ephemeral"},  # repeated conversations get cheaper
        # If the main model refuses, the API automatically retries with a fallback model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    ) as stream:
        message = stream.get_final_message()

    if message.stop_reason == "refusal":
        raise RuntimeError("Claude refused this request.")
    text = "".join(b.text for b in message.content if b.type == "text").strip()
    u = message.usage
    cost = u.input_tokens / 1e6 * PRICE_IN + u.output_tokens / 1e6 * PRICE_OUT
    return Result(text=text, cost_usd=round(cost, 4), truncated=message.stop_reason == "max_tokens")


def call_json(system: str, messages: list[dict], schema: dict, **kwargs) -> tuple[dict, float]:
    res = call(system, messages, schema=schema, **kwargs)
    if res.truncated:
        raise RuntimeError("Claude's answer was cut off.")
    return json.loads(res.text), res.cost_usd
