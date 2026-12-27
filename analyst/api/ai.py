"""AI provider status, models, test, usage, and the Claude Code connection (BLUEPRINT sections 7 and 26)."""

from __future__ import annotations

import datetime as dt
import re

from fastapi import APIRouter, HTTPException, Query

from analyst import mcp_link, settings
from analyst.ai import pricing, registry
from analyst.api.deps import Conn, auth

router = APIRouter(prefix="/api/ai", dependencies=auth)


@router.get("/providers")
def providers(c: Conn):
    cfg = settings.all(c)
    return {
        "active": cfg["ai.provider"],
        "providers": [{"name": n, "label": registry.LABELS[n], "configured": registry.configured(n),
                       "secret": registry.SECRET.get(n), "default_models": registry.DEFAULT_MODELS[n]}
                      for n in registry.PROVIDERS],
        "price_known": {k: registry.price_known(c, cfg[k]) for k in ("ai.model_report", "ai.model_chat")},
    }


@router.get("/models")
def models(c: Conn, provider: str = Query(...)):
    if provider not in registry.PROVIDERS:
        raise HTTPException(404, "Unknown AI provider.")
    names = registry.make(provider, c).list_models() if registry.configured(provider) else []
    suggested = [m for m in registry.DEFAULT_MODELS[provider] if m]
    custom = settings.get(c, "ai.custom_prices") or {}
    out = list(dict.fromkeys([*suggested, *names]))
    return [{"id": m, "price": pricing.price(provider, m, custom)} for m in out]


@router.post("/test")
def test(c: Conn):
    """Check the active provider with the smallest possible call (Ollama: list models only)."""
    name = settings.get(c, "ai.provider")
    if not registry.configured(name):
        raise HTTPException(400, registry.not_ready_message(c))
    if name == "ollama":
        try:
            return {"ok": True, "message": registry.make(name, c).test()}
        except registry.AIError as e:
            raise HTTPException(502, str(e)) from None
    try:
        res = registry.complete(c, "test", "Reply with the single word OK.", [{"role": "user", "content": "Test"}])
    except registry.AIError as e:
        raise HTTPException(502, str(e)) from None
    except Exception as e:  # noqa: BLE001 - SDK errors (bad key, unknown model) are shown to Rama
        raise HTTPException(502, f"{registry.LABELS.get(name, name)} error: {e}") from None
    cost = "no API cost: it uses your Claude plan" if name == "claude_code" else f"US${res.cost_usd:.4f}"
    return {"ok": True, "message": f"{registry.LABELS[name]} answered with {res.model} ({cost})."}


@router.get("/usage")
def usage(c: Conn, month: str | None = Query(None)):
    month = month or dt.date.today().strftime("%Y-%m")
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise HTTPException(400, "month must look like 2026-12.")
    out = registry.usage_by_month(c, month)
    out["budget_usd"] = settings.get(c, "ai.monthly_budget_usd")
    return out


@router.get("/claude-code")
def claude_code(c: Conn):
    """Whether Claude Code is installed, and the command that lets it read this app's data (MCP)."""
    return mcp_link.status()


@router.post("/claude-code/connect")
def claude_code_connect(c: Conn):
    try:
        return mcp_link.connect()
    except mcp_link.LinkError as e:
        raise HTTPException(502, str(e)) from None
