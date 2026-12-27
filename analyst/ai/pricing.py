"""Built-in prices, US$ per 1 million tokens (BLUEPRINT section 8.3, as of December 15, 2026).

`ai.custom_prices` in settings overrides or adds models: {"model": {"input": 1.0, "output": 2.0, "cached": 0.1}}.
"""

from __future__ import annotations

import datetime as dt

from analyst.ai.base import AIUsage

PRICES: dict[str, dict[str, float]] = {
    "claude-opus-5-5": {"input": 4.00, "output": 20.00, "cached": 0.20},
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00, "cached": 0.10},
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50},
    "gpt-6.2-sol": {"input": 2.00, "output": 10.00},
    "gpt-6-luna": {"input": 0.10, "output": 0.50},
    "gemini-3.8-flash": {"input": 0.75, "output": 3.75},
}
# Scheduled price changes: (model, first day, prices).
CHANGES: list[tuple[str, dt.date, dict[str, float]]] = [
    ("gemini-3.8-flash", dt.date(2027, 1, 1), {"input": 1.50, "output": 7.50}),
]
FREE_PROVIDERS = {"ollama", "claude_code"}  # claude_code: paid by Rama's Claude plan, not per token


def price(provider: str, model: str, custom: dict | None = None, today: dt.date | None = None) -> dict | None:
    """Prices for a model, or None when unknown ("price not set")."""
    if custom and model in custom:
        return custom[model]
    if provider in FREE_PROVIDERS:
        return {"input": 0.0, "output": 0.0}
    today = today or dt.date.today()
    found = PRICES.get(model)
    for name, start, new in CHANGES:
        if name == model and today >= start:
            found = new
    return found


def cost(provider: str, model: str, usage: AIUsage, custom: dict | None = None,
         today: dt.date | None = None) -> float:
    """Cost of one call. Unknown models cost 0 (the UI shows "price not set")."""
    p = price(provider, model, custom, today)
    if not p:
        return 0.0
    cached = min(usage.cached_tokens, usage.input_tokens)
    total = ((usage.input_tokens - cached) * p["input"] + cached * p.get("cached", p["input"])
             + usage.output_tokens * p["output"]) / 1e6
    return round(total, 6)
