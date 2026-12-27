"""The only way to call an AI (BLUEPRINT section 8.1): picks the provider, checks the budget,
validates JSON answers, and records every call in `ai_usage`."""

from __future__ import annotations

import datetime as dt
import json
import logging
import sqlite3

from analyst import db, settings
from analyst.ai import pricing
from analyst.ai.base import AIError, AIProvider, AIResult, AIUsage, BudgetExceeded

__all__ = ["AIError", "AIResult", "BudgetExceeded", "complete"]

log = logging.getLogger(__name__)

PROVIDERS = ("anthropic", "claude_code", "openai", "gemini", "ollama")
LABELS = {"anthropic": "Claude", "claude_code": "Claude plan", "openai": "OpenAI", "gemini": "Gemini",
          "ollama": "Ollama"}
# Suggested models when Rama switches provider (report model, chat model).
DEFAULT_MODELS = {
    "anthropic": ("claude-opus-5-5", "claude-opus-5-5"),
    "claude_code": ("default", "default"),  # the plan's own default model
    "openai": ("gpt-6.2-sol", "gpt-6.2-sol"),
    "gemini": ("gemini-3.8-flash", "gemini-3.8-flash"),
    "ollama": ("", ""),
}
SECRET = {"anthropic": "anthropic_api_key", "openai": "openai_api_key", "gemini": "gemini_api_key"}

# purpose -> (settings key of the model, max output tokens, effort; None = ai.effort,
#             expected output tokens for the budget estimate)
PURPOSES: dict[str, tuple[str, int, str | None, int]] = {
    "report": ("ai.model_report", 32000, None, 6000),
    "proposals": ("ai.model_report", 32000, None, 4000),
    "chat": ("ai.model_chat", 8000, "medium", 1000),
    "comment": ("ai.model_chat", 4000, "medium", 500),
    "test": ("ai.model_chat", 200, "low", 10),
}
FIX_JSON = ("Your previous answer was not valid JSON for the required schema ({error}). "
            "Return only the corrected JSON, nothing else.")

# Tests put a FakeProvider here; normal runs leave it None.
OVERRIDE: AIProvider | None = None


def provider_name(conn: sqlite3.Connection) -> str:
    return settings.get(conn, "ai.provider")


def make(name: str, conn: sqlite3.Connection | None = None) -> AIProvider:
    """A provider instance. The SDKs are imported only for the provider in use."""
    if OVERRIDE is not None:
        return OVERRIDE
    if name == "anthropic":
        from analyst.ai.anthropic_provider import AnthropicProvider
        return AnthropicProvider()
    if name == "claude_code":
        from analyst.ai.claude_code_provider import ClaudeCodeProvider
        return ClaudeCodeProvider()
    if name == "openai":
        from analyst.ai.openai_provider import OpenAIProvider
        return OpenAIProvider()
    if name == "gemini":
        from analyst.ai.gemini_provider import GeminiProvider
        return GeminiProvider()
    if name == "ollama":
        from analyst.ai.ollama_provider import OllamaProvider
        url = settings.get(conn, "ai.ollama_url") if conn is not None else settings.DEFAULTS["ai.ollama_url"]
        return OllamaProvider(url)
    raise AIError(f"Unknown AI provider: {name}")


def configured(name: str) -> bool:
    """True when the provider has what it needs to try a call (a key, Claude Code, or nothing for Ollama)."""
    if OVERRIDE is not None:
        return True
    if name == "anthropic":
        from analyst.ai import anthropic_provider
        return anthropic_provider.configured()
    if name == "claude_code":
        from analyst.ai import claude_code_provider
        return claude_code_provider.configured()
    if name == "openai":
        from analyst.ai import openai_provider
        return openai_provider.configured()
    if name == "gemini":
        from analyst.ai import gemini_provider
        return gemini_provider.configured()
    return name == "ollama"


def available(conn: sqlite3.Connection) -> bool:
    return configured(provider_name(conn))


def not_ready_message(conn: sqlite3.Connection) -> str:
    name = provider_name(conn)
    if name == "claude_code":
        from analyst.ai import claude_code_provider
        return claude_code_provider.INSTALL
    msg = f"No {LABELS.get(name, name)} API key is set. Add it in Settings > AI."
    if name == "anthropic":
        msg += " Or choose Claude plan there to use your Claude Pro or Max plan through Claude Code."
    return msg


# ---- cost ------------------------------------------------------------------
def month_cost(conn: sqlite3.Connection, today: dt.date) -> float:
    row = conn.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM ai_usage WHERE substr(created_at, 1, 7) = ?",
                       (today.strftime("%Y-%m"),)).fetchone()
    return round(row[0], 4)


def usage_by_month(conn: sqlite3.Connection, month: str) -> dict:
    rows = conn.execute(
        "SELECT provider, model, purpose, COUNT(*) AS calls, SUM(input_tokens) AS input_tokens, "
        "SUM(output_tokens) AS output_tokens, ROUND(SUM(cost_usd), 4) AS cost_usd FROM ai_usage "
        "WHERE substr(created_at, 1, 7) = ? GROUP BY provider, model, purpose ORDER BY cost_usd DESC",
        (month,)).fetchall()
    items = [dict(r) for r in rows]
    return {"month": month, "total_usd": round(sum(i["cost_usd"] or 0 for i in items), 4), "items": items}


def estimate(provider: str, model: str, system: str, messages: list[dict], expected_output: int,
             custom: dict | None = None, today: dt.date | None = None) -> float:
    """Rough cost of a call before it is made: about 4 characters per input token."""
    chars = len(system) + sum(len(m["content"]) for m in messages)
    return pricing.cost(provider, model, AIUsage(chars // 4, expected_output), custom, today)


def _check_budget(conn, provider: str, model: str, cost_estimate: float, today: dt.date) -> None:
    budget = settings.get(conn, "ai.monthly_budget_usd")
    spent = month_cost(conn, today)
    if spent + cost_estimate <= budget:
        return
    msg = (f"This AI call would go over the {today:%B %Y} budget: US${spent:,.2f} spent of US${budget:,.2f},"
           f" and the call costs about US${cost_estimate:,.2f}. Raise the budget in Settings > AI or wait"
           " until next month.")
    _notify_budget_once(conn, today, msg)
    raise BudgetExceeded(msg)


def _notify_budget_once(conn, today: dt.date, msg: str) -> None:
    tag = f"AI budget reached ({today:%Y-%m})"
    if conn.execute("SELECT 1 FROM alert_log WHERE message LIKE ?", (tag + "%",)).fetchone():
        return
    conn.execute("INSERT INTO alert_log (created_at, message) VALUES (?, ?)", (db.now(), f"{tag}: {msg}"))
    conn.commit()
    from analyst import notify
    notify.send(msg)


def record(conn: sqlite3.Connection, purpose: str, result: AIResult) -> None:
    conn.execute(
        "INSERT INTO ai_usage (created_at, provider, model, purpose, input_tokens, output_tokens, cached_tokens, "
        "cost_usd) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (db.now(), result.provider, result.model, purpose, result.usage.input_tokens, result.usage.output_tokens,
         result.usage.cached_tokens, result.cost_usd))
    conn.commit()


# ---- JSON validation -------------------------------------------------------
_TYPES = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float),
          "boolean": bool, "null": type(None)}


def schema_errors(value, schema: dict, path: str = "$") -> list[str]:
    """Check the JSON Schema subset our prompts use: type, properties, required,
    additionalProperties, items, enum, minItems, maxItems."""
    errors: list[str] = []
    types = schema.get("type")
    if types:
        allowed = types if isinstance(types, list) else [types]
        ok = any(isinstance(value, _TYPES[t]) and not (t in ("integer", "number") and isinstance(value, bool))
                 for t in allowed)
        if not ok:
            return [f"{path} should be {' or '.join(allowed)}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path} must be one of {schema['enum']}")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        errors += [f"{path}.{k} is missing" for k in schema.get("required", []) if k not in value]
        if schema.get("additionalProperties") is False:
            errors += [f"{path}.{k} is not allowed" for k in value if k not in props]
        for k, sub in props.items():
            if k in value:
                errors += schema_errors(value[k], sub, f"{path}.{k}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path} needs at least {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path} allows at most {schema['maxItems']} items")
        if "items" in schema:
            for i, item in enumerate(value):
                errors += schema_errors(item, schema["items"], f"{path}[{i}]")
    return errors


def _parse(text: str, schema: dict) -> tuple[dict | None, str | None]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        return None, f"not JSON: {e.msg}"
    problems = schema_errors(data, schema)
    return (None, "; ".join(problems[:5])) if problems else (data, None)


# ---- the call --------------------------------------------------------------
def complete(conn: sqlite3.Connection, purpose: str, system: str, messages: list[dict],
             json_schema: dict | None = None, today: dt.date | None = None) -> AIResult:
    """Call the active provider for `purpose`. With json_schema, the result has `.data` (validated)."""
    if purpose not in PURPOSES:
        raise ValueError(f"Unknown AI purpose: {purpose}")
    today = today or dt.date.today()
    cfg = settings.all(conn)
    name = cfg["ai.provider"]
    model_key, max_tokens, effort, expected = PURPOSES[purpose]
    model, effort = cfg[model_key], effort or cfg["ai.effort"]
    if not configured(name):
        raise AIError(not_ready_message(conn))
    custom = cfg.get("ai.custom_prices") or {}
    _check_budget(conn, name, model, estimate(name, model, system, messages, expected, custom, today), today)

    provider = make(name, conn)
    result = _call(conn, provider, purpose, system, messages, model, effort, max_tokens, json_schema, custom, today)
    if json_schema is None:
        return result
    if result.truncated:
        raise AIError("The AI answer was cut off before the JSON was complete.")
    data, problem = _parse(result.text, json_schema)
    if problem:
        log.warning("AI JSON did not match the schema (%s); asking once to fix it", problem)
        retry = [*messages, {"role": "assistant", "content": result.text or "(empty)"},
                 {"role": "user", "content": FIX_JSON.format(error=problem)}]
        second = _call(conn, provider, purpose, system, retry, model, effort, max_tokens, json_schema, custom, today)
        data, problem = _parse(second.text, json_schema)
        if problem:
            raise AIError(f"The AI answer did not match the expected format: {problem}")
        second.cost_usd = round(second.cost_usd + result.cost_usd, 6)
        result = second
    result.data = data
    return result


def _call(conn, provider: AIProvider, purpose, system, messages, model, effort, max_tokens, json_schema,
          custom, today) -> AIResult:
    result = provider.complete(system=system, messages=messages, model=model, effort=effort,
                               max_tokens=max_tokens, json_schema=json_schema)
    result.cost_usd = pricing.cost(result.provider, result.model, result.usage, custom, today)
    record(conn, purpose, result)
    return result


def price_known(conn: sqlite3.Connection, model: str | None = None) -> bool:
    cfg = settings.all(conn)
    return pricing.price(cfg["ai.provider"], model or cfg["ai.model_report"], cfg.get("ai.custom_prices")) is not None
