"""Shared types for AI providers (BLUEPRINT section 8.1)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class AIUsage:
    input_tokens: int
    output_tokens: int
    cached_tokens: int = 0


@dataclass
class AIResult:
    text: str
    usage: AIUsage
    provider: str
    model: str
    truncated: bool
    cost_usd: float = 0.0
    data: dict | None = None  # the validated JSON, when a json_schema was given


class AIError(RuntimeError):
    """An AI problem with a message that can be shown to Rama as is."""


class BudgetExceeded(AIError):
    pass


class AIProvider(Protocol):
    name: str

    def complete(self, *, system: str, messages: list[dict], model: str, effort: str,
                 max_tokens: int, json_schema: dict | None = None) -> AIResult: ...

    def list_models(self) -> list[str]: ...

    def test(self) -> str: ...
