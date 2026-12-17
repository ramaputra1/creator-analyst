"""Line protocol with the Tauri shell (BLUEPRINT section 13.3).

stdout carries only ANALYST_READY and ANALYST_CMD lines. The shell writes commands to stdin:
shutdown, run <job>, pause, resume. EOF on stdin means the shell died. Separately, the engine
exits when ANALYST_PARENT_PID disappears (Windows can leave the second PyInstaller process behind).
"""

from __future__ import annotations

import json
import logging
import sys
import threading
from collections.abc import Callable
from typing import IO

from analyst import __version__

log = logging.getLogger(__name__)

PARENT_CHECK_SECONDS = 5.0


def _emit(line: str, out: IO[str] | None = None) -> None:
    out = out or sys.stdout
    out.write(line + "\n")
    out.flush()


def announce_ready(port: int, paused: bool = False, out: IO[str] | None = None) -> None:
    """paused: whether the schedule is paused, so the tray can show the right checkbox state."""
    _emit("ANALYST_READY " + json.dumps({"port": port, "version": __version__, "paused": paused}), out)


def send_cmd(cmd: dict, out: IO[str] | None = None) -> None:
    _emit("ANALYST_CMD " + json.dumps(cmd, ensure_ascii=False), out)


def handle_line(line: str, handlers: dict[str, Callable]) -> bool:
    """Run the handler for one stdin line. Returns False when the engine should stop reading."""
    parts = line.strip().split()
    if not parts:
        return True
    cmd, args = parts[0].lower(), parts[1:]
    if cmd == "shutdown":
        handlers["shutdown"]()
        return False
    if cmd == "run" and len(args) == 1:
        handlers["run"](args[0])
    elif cmd in ("pause", "resume") and not args:
        handlers[cmd]()
    else:
        log.warning("Unknown command on stdin: %s", line.strip()[:80])
    return True


def _stdin_loop(handlers: dict[str, Callable], stream: IO[str]) -> None:
    for line in stream:
        try:
            if not handle_line(line, handlers):
                return
        except Exception:
            log.exception("stdin command failed: %s", line.strip()[:80])
    log.info("stdin closed, shutting down.")
    handlers["shutdown"]()


def watch_stdin(handlers: dict[str, Callable], stream: IO[str] | None = None) -> threading.Thread:
    """Read commands on a daemon thread. handlers: shutdown(), run(job), pause(), resume()."""
    thread = threading.Thread(target=_stdin_loop, args=(handlers, stream or sys.stdin),
                              name="stdin-watch", daemon=True)
    thread.start()
    return thread


def _parent_loop(pid: int, on_gone: Callable[[], None], interval: float,
                 exists: Callable[[int], bool], stop: threading.Event) -> None:
    while not stop.wait(interval):
        if not exists(pid):
            log.info("Parent process %s is gone, shutting down.", pid)
            on_gone()
            return


def watch_parent(pid: int, on_gone: Callable[[], None], interval: float = PARENT_CHECK_SECONDS,
                 exists: Callable[[int], bool] | None = None,
                 stop: threading.Event | None = None) -> threading.Thread:
    """Call on_gone() once the parent process no longer exists (checked every `interval` seconds)."""
    if exists is None:
        import psutil
        exists = psutil.pid_exists
    thread = threading.Thread(target=_parent_loop, args=(pid, on_gone, interval, exists, stop or threading.Event()),
                              name="parent-watch", daemon=True)
    thread.start()
    return thread
