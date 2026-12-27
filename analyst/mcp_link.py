"""Connect Claude Code to this app (BLUEPRINT section 26.4): `claude mcp add` with the command that starts
the MCP server (`analyst/mcp_server.py`) on this computer's data folder.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from analyst import paths
from analyst.ai import claude_code_provider as cc

NAME = "social-analyst"
TIMEOUT = 60

Runner = Callable[..., subprocess.CompletedProcess]
RUN: Runner = subprocess.run  # tests replace it


class LinkError(RuntimeError):
    """A problem with a message that can be shown to Rama as is."""


def server_command() -> list[str]:
    """How Claude Code starts the MCP server: the installed engine, or Python from the repo in dev mode."""
    base = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "analyst"]
    db = os.environ.get("ANALYST_DB")
    return [*base, *(["--db", str(Path(db).resolve())] if db else []), "mcp"]


def add_args(claude: str = "claude") -> list[str]:
    data = str(paths.data_dir().resolve())
    # An option between --env and the name, or the CLI reads the name as another KEY=value.
    return [claude, "mcp", "add", "--scope", "user", "--env", f"ANALYST_DATA_DIR={data}", "--transport", "stdio",
            NAME, "--", *server_command()]


def show(args: list[str]) -> str:
    return subprocess.list2cmdline(args) if os.name == "nt" else shlex.join(args)


def status() -> dict:
    found = cc.find_binary()
    return {"found": found is not None, "name": NAME, "command": show(add_args())}


def _run(args: list[str]) -> subprocess.CompletedProcess:
    kwargs: dict = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    try:
        return RUN(args, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cc.work_dir(),
                   env=cc.child_env(), timeout=TIMEOUT, **kwargs)
    except subprocess.TimeoutExpired:
        raise LinkError("Claude Code did not answer. Run the command below in a terminal instead.") from None
    except OSError as e:
        raise LinkError(f"Claude Code could not start: {e}") from None


def connect() -> dict:
    """Add (or replace) the `social-analyst` server in Claude Code's user settings."""
    binary = cc.find_binary()
    if binary is None:
        raise LinkError(cc.INSTALL)
    _run([str(binary), "mcp", "remove", "--scope", "user", NAME])  # fails when it was not added yet: fine
    proc = _run(add_args(str(binary)))
    if proc.returncode != 0:
        detail = " ".join((proc.stderr or proc.stdout or "").split())[:300]
        raise LinkError(f"Claude Code could not add the connection: {detail or 'no details'}")
    return {"ok": True, "message": "Connected. Open a terminal, run `claude`, and ask about your channels."}
