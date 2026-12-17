"""End to end: the engine as the Tauri shell runs it (BLUEPRINT sections 3.1, 13.3, 16)."""

import json
import os
import subprocess
import sys
import time

import httpx
import pytest

from analyst import paths

TIMEOUT = 30


def start_engine(tmp_path, **extra_env):
    env = {**os.environ, "ANALYST_DATA_DIR": str(tmp_path / "data"), "ANALYST_SECRETS": "memory",
           "ANALYST_SCHEDULER": "0", "ANALYST_LAUNCH_TOKEN": "b" * 64, "PYTHONUNBUFFERED": "1", **extra_env}
    env.pop("ANALYST_DB", None)
    return subprocess.Popen(
        [sys.executable, "-m", "analyst", "serve", "--port", "0", "--stdin-watch"],
        cwd=paths.REPO_ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True)


def read_ready(proc) -> int:
    line = proc.stdout.readline()
    assert line.startswith("ANALYST_READY "), (line, proc.stderr.read() if proc.poll() is not None else "")
    return json.loads(line.split(" ", 1)[1])["port"]


def wait_exit(proc, seconds=10) -> int:
    try:
        return proc.wait(seconds)
    except subprocess.TimeoutExpired:
        proc.kill()
        pytest.fail("engine did not exit in time")


def get(port, path, **kw):
    deadline = time.monotonic() + TIMEOUT
    while True:
        try:
            return httpx.get(f"http://127.0.0.1:{port}{path}", timeout=5, **kw)
        except httpx.ConnectError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.1)


def test_ready_health_auth_and_shutdown(tmp_path):
    proc = start_engine(tmp_path)
    try:
        port = read_ready(proc)
        assert port > 0
        health = get(port, "/api/health")
        assert health.status_code == 200 and health.json()["ok"] is True
        assert get(port, "/api/summary").status_code == 401
        assert get(port, "/api/summary", headers={"Host": f"evil.example:{port}"}).status_code == 403
        launched = get(port, f"/auth/launch?token={'b' * 64}", follow_redirects=False)
        assert launched.status_code == 303
        assert get(port, "/api/summary", cookies=launched.cookies).status_code == 200
        proc.stdin.write("shutdown\n")
        proc.stdin.flush()
        assert wait_exit(proc) == 0
        assert proc.stdout.read() == ""  # nothing but the READY line on stdout
        log = (tmp_path / "data" / "logs" / "backend.log").read_text()
        assert "Engine listening" in log and "b" * 64 not in log  # launch token masked in the access log
        assert (tmp_path / "data" / "analyst.db").exists()
    finally:
        if proc.poll() is None:
            proc.kill()


def test_stdin_eof_stops_engine(tmp_path):
    proc = start_engine(tmp_path)
    try:
        read_ready(proc)
        proc.stdin.close()
        assert wait_exit(proc) == 0
    finally:
        if proc.poll() is None:
            proc.kill()


def test_parent_gone_stops_engine(tmp_path):
    parent = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    proc = start_engine(tmp_path, ANALYST_PARENT_PID=str(parent.pid))
    try:
        read_ready(proc)
        parent.kill()
        parent.wait()
        assert wait_exit(proc, 15) == 0
    finally:
        for p in (proc, parent):
            if p.poll() is None:
                p.kill()
