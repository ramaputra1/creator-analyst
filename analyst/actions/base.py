"""Executor interface (BLUEPRINT section 6.2)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class ApplyResult:
    ok: bool
    before: str | None
    after: str | None
    message: str


class Executor(Protocol):
    platform: str
    supported: frozenset[str]  # proposal kinds this executor can apply
    revertible: frozenset[str]  # kinds it can undo

    def current_value(self, post_id: str, kind: str) -> str | None: ...
    def apply(self, proposal: dict) -> ApplyResult: ...
    def revert(self, action: dict) -> ApplyResult: ...


class ActionError(RuntimeError):
    """A message that can be shown to Rama as is."""


ALREADY_CHANGED = "value has already changed"
