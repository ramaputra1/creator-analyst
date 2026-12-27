"""Claude through Rama's own Claude plan (BLUEPRINT section 26.1).

The app runs the Claude Code program that Rama installed and signed in to himself (`claude -p`). It never
reads, stores, or passes on Claude credentials. Claude Code runs without tools, MCP servers, skills, hooks,
settings files, or CLAUDE.md, in an empty folder, with a small allowlisted environment: text from other
people (viewer comments) in a prompt can therefore not make it do anything but answer.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from analyst import paths
from analyst.ai.base import AIError, AIResult, AIUsage
from analyst.logs import mask

MODELS = ["default", "opus", "sonnet", "haiku"]  # "default" = the plan's own default model (no --model)
EFFORTS = {"low", "medium", "high", "xhigh", "max"}
TIMEOUT = 900  # seconds; a weekly report can take several minutes
MAX_TURNS = 3  # an answer with a JSON schema takes 2 turns (the structured output is a tool call)
# The only environment variables Claude Code gets: enough to find its login and run. Never API keys,
# never the engine's launch token.
ENV_KEEP = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "SHELL",
            "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "USERPROFILE", "USERNAME", "HOMEDRIVE", "HOMEPATH",
            "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "TEMP", "TMP", "COMSPEC", "PATHEXT")
ENV_SET = {"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
NOT_SIGNED_IN = "Claude Code is not signed in. Open a terminal, run `claude`, and sign in with your Claude plan."
INSTALL = ("Claude Code was not found on this computer. Install it from claude.com/product/claude-code, "
           "run `claude` once in a terminal to sign in, then press Test.")

Runner = Callable[..., subprocess.CompletedProcess]
RUN: Runner = subprocess.run  # tests replace it (AGENTS.md rule 8)


def _candidates() -> list[Path]:
    home = Path.home()
    found = shutil.which("claude")
    out = [Path(found)] if found else []
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        out += [home / ".local" / "bin" / "claude.exe"]
        out += [Path(appdata) / "npm" / "claude.cmd"] if appdata else []
    else:
        # A Mac app started from Finder has a short PATH without these folders.
        out += [home / ".local" / "bin" / "claude", home / ".claude" / "local" / "claude",
                Path("/opt/homebrew/bin/claude"), Path("/usr/local/bin/claude")]
    return out


def find_binary() -> Path | None:
    """The Claude Code program, or None when it is not installed."""
    for path in _candidates():
        if path.is_file() and os.access(path, os.X_OK):
            return path
    return None


def configured() -> bool:
    return find_binary() is not None


def child_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k.upper() in ENV_KEEP}
    binary = find_binary()
    if binary:  # Claude Code may start helpers from its own folder
        env["PATH"] = os.pathsep.join(p for p in (str(binary.parent), env.get("PATH", "")) if p)
    return {**env, **ENV_SET}


def work_dir() -> Path:
    """A folder with only our short-lived prompt files: no project files, settings, or CLAUDE.md."""
    path = paths.work_dir() / "claude-code"
    path.mkdir(parents=True, exist_ok=True)
    return path


def flatten(messages: list[dict]) -> str:
    """One prompt from our message list: earlier turns go in a <conversation> block (Ask AI)."""
    if len(messages) == 1:
        return messages[0]["content"]
    turns = "\n\n".join(f"<{m['role']}>\n{m['content']}\n</{m['role']}>" for m in messages[:-1])
    return (f"<conversation>\n{turns}\n</conversation>\n\n"
            f"Answer the last message from the user:\n\n{messages[-1]['content']}")


def command(binary: Path, system_file: Path, model: str, effort: str, json_schema: dict | None) -> list[str]:
    cmd = [str(binary), "-p", "--output-format", "json",
           "--restricted",  # ignores user, project, and local settings files: no hooks, no plugins
           "--tools", "",  # no tools at all: no files, commands, or web
           "--strict-mcp-config",  # no MCP servers
           "--disable-slash-commands",  # no skills or commands
           "--no-session-persistence",
           "--max-turns", str(MAX_TURNS),
           # replaces Claude Code's own prompt; a file, because Ask AI puts the data here (Windows
           # limits a command line to 32,767 characters)
           "--system-prompt-file", str(system_file)]
    if model and model != "default":
        cmd += ["--model", model]
    if effort in EFFORTS:
        cmd += ["--effort", effort]
    if json_schema:
        cmd += ["--json-schema", json.dumps(json_schema, separators=(",", ":"))]
    return cmd


def _short(text: str) -> str:
    text = mask(" ".join((text or "").split()))
    return text if len(text) <= 300 else text[:297] + "..."


def _error(text: str) -> AIError:
    low = text.lower()
    if any(w in low for w in ("not logged in", "log in", "login", "sign in", "authenticat", "oauth")):
        return AIError(NOT_SIGNED_IN)
    return AIError(f"Claude Code error: {_short(text) or 'no answer'}")


def _usage(data: dict) -> AIUsage:
    u = data.get("usage") or {}
    cached = int(u.get("cache_read_input_tokens") or 0)
    written = int(u.get("cache_creation_input_tokens") or 0)
    return AIUsage(input_tokens=int(u.get("input_tokens") or 0) + cached + written,
                   output_tokens=int(u.get("output_tokens") or 0), cached_tokens=cached)


def _model(data: dict, asked: str) -> str:
    used = list((data.get("modelUsage") or {}).keys())
    return used[0] if used else asked


class ClaudeCodeProvider:
    name = "claude_code"

    def __init__(self, run: Runner | None = None, binary: Path | None = None):
        self._run = run
        self._binary = binary

    def _call(self, system: str, prompt: str, model: str, effort: str, json_schema: dict | None) -> dict:
        binary = self._binary or find_binary()
        if binary is None:
            raise AIError(INSTALL)
        folder = work_dir()
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=folder, prefix="system-", suffix=".txt",
                                         delete=False) as f:
            f.write(system)
        system_file = Path(f.name)
        kwargs: dict = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        try:
            proc = (self._run or RUN)(command(binary, system_file, model, effort, json_schema), input=prompt,
                             capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=folder,
                             env=child_env(), timeout=TIMEOUT, **kwargs)
        except subprocess.TimeoutExpired:
            raise AIError(f"Claude Code did not answer within {TIMEOUT // 60} minutes.") from None
        except OSError as e:
            raise AIError(f"Claude Code could not start: {_short(str(e))}") from None
        finally:
            system_file.unlink(missing_ok=True)
        try:
            data = json.loads(proc.stdout or "")
        except json.JSONDecodeError:
            raise _error(proc.stderr or proc.stdout or f"exit code {proc.returncode}") from None
        if not isinstance(data, dict):
            raise _error(f"exit code {proc.returncode}")
        if data.get("is_error") or proc.returncode != 0:
            raise _error(str(data.get("result") or proc.stderr or data.get("subtype") or ""))
        return data

    def complete(self, *, system: str, messages: list[dict], model: str, effort: str,
                 max_tokens: int, json_schema: dict | None = None) -> AIResult:
        data = self._call(system, flatten(messages), model, effort, json_schema)
        if json_schema is not None and "structured_output" in data:
            text = json.dumps(data["structured_output"], ensure_ascii=False)
        else:
            text = str(data.get("result") or "").strip()
        cut = data.get("subtype") == "error_max_turns" or data.get("stop_reason") == "max_tokens"
        return AIResult(text=text, usage=_usage(data), provider=self.name, model=_model(data, model), truncated=cut)

    def list_models(self) -> list[str]:
        return MODELS

    def test(self) -> str:
        res = self.complete(system="Reply with the single word OK.", messages=[{"role": "user", "content": "Test"}],
                            model="haiku", effort="low", max_tokens=200)
        return f"Claude plan answered with {res.model}."
