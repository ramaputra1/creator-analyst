"""Run the built sidecar like the shell does: READY, /api/health, shutdown (BLUEPRINT section 16).

  python packaging/smoke_test.py [path/to/analyst-backend]
Exits with code 1 on any failure.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_sidecar import destination, target_triple
from version import current as app_version

READY_TIMEOUT = 90  # a one-file binary unpacks itself first
EXIT_TIMEOUT = 10


def fail(message: str, proc: subprocess.Popen | None = None) -> None:
    if proc and proc.poll() is None:
        proc.kill()
    sys.exit(f"SMOKE TEST FAILED: {message}")


def main() -> None:
    binary = Path(sys.argv[1]) if len(sys.argv) > 1 else destination(target_triple())
    if not binary.exists():
        fail(f"{binary} not found. Run python packaging/build_sidecar.py first.")

    with tempfile.TemporaryDirectory() as data:
        env = {**os.environ, "ANALYST_DATA_DIR": data, "ANALYST_SECRETS": "memory",
               "ANALYST_LAUNCH_TOKEN": "c" * 64, "PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1"}
        for name in ("ANALYST_DB", "ANALYST_DEV", "ANALYST_STATIC"):
            env.pop(name, None)
        started = time.monotonic()
        proc = subprocess.Popen([str(binary), "serve", "--port", "0", "--stdin-watch"], env=env,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)

        lines: list[str] = []
        reader = threading.Thread(target=lambda: lines.extend(iter(proc.stdout.readline, "")), daemon=True)
        reader.start()
        while not lines and time.monotonic() - started < READY_TIMEOUT:
            if proc.poll() is not None:
                fail(f"engine exited with code {proc.returncode} before READY")
            time.sleep(0.1)
        if not lines or not lines[0].startswith("ANALYST_READY "):
            fail(f"no READY line within {READY_TIMEOUT}s (got {lines[:1]})", proc)
        ready = json.loads(lines[0].split(" ", 1)[1])
        print(f"READY after {time.monotonic() - started:.1f}s: {ready}")
        if ready.get("version") != app_version():
            fail(f"engine reports version {ready.get('version')}, the app is {app_version()}: rebuild the sidecar", proc)

        with urllib.request.urlopen(f"http://127.0.0.1:{ready['port']}/api/health", timeout=10) as resp:
            health = json.load(resp)
        if not health.get("ok"):
            fail(f"bad health response {health}", proc)
        print(f"health: {health}")
        with urllib.request.urlopen(f"http://127.0.0.1:{ready['port']}/", timeout=10) as resp:
            if b"<div id=\"root\">" not in resp.read():
                fail("the web UI is not bundled", proc)
        print("web UI: bundled")

        proc.stdin.write("shutdown\n")
        proc.stdin.flush()
        try:
            proc.wait(EXIT_TIMEOUT)
        except subprocess.TimeoutExpired:
            fail(f"engine did not exit within {EXIT_TIMEOUT}s after shutdown", proc)
        reader.join(2)
        if len(lines) > 1:
            fail(f"unexpected stdout lines: {lines[1:]}")
        print(f"shutdown: exit code {proc.returncode}")
    print("SMOKE TEST PASSED")


if __name__ == "__main__":
    main()
