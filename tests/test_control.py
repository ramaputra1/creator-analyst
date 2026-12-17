import io
import json
import threading

from analyst import __version__, control


def recorder():
    calls = []
    handlers = {
        "shutdown": lambda: calls.append("shutdown"),
        "run": lambda job: calls.append(f"run {job}"),
        "pause": lambda: calls.append("pause"),
        "resume": lambda: calls.append("resume"),
    }
    return calls, handlers


def test_ready_and_cmd_lines():
    out = io.StringIO()
    control.announce_ready(51234, paused=True, out=out)
    control.send_cmd({"cmd": "notify", "title": "Spike", "body": "3x views"}, out)
    ready, cmd = out.getvalue().splitlines()
    assert ready.startswith("ANALYST_READY ")
    assert json.loads(ready.split(" ", 1)[1]) == {"port": 51234, "version": __version__, "paused": True}
    assert json.loads(cmd.removeprefix("ANALYST_CMD ")) == {"cmd": "notify", "title": "Spike", "body": "3x views"}


def test_stdin_commands_in_order():
    calls, handlers = recorder()
    stream = io.StringIO("run collect\npause\n\nbogus\nrun\nresume\nshutdown\nrun report\n")
    control.watch_stdin(handlers, stream).join(2)
    assert calls == ["run collect", "pause", "resume", "shutdown"]  # nothing after shutdown


def test_stdin_eof_shuts_down():
    calls, handlers = recorder()
    control.watch_stdin(handlers, io.StringIO("pause\n")).join(2)
    assert calls == ["pause", "shutdown"]


def test_failing_handler_does_not_stop_watcher():
    calls, handlers = recorder()
    handlers["pause"] = lambda: 1 / 0
    control.watch_stdin(handlers, io.StringIO("pause\nresume\nshutdown\n")).join(2)
    assert calls == ["resume", "shutdown"]


def test_parent_watchdog():
    gone = threading.Event()
    alive = {"value": True}
    thread = control.watch_parent(4242, gone.set, interval=0.01, exists=lambda pid: alive["value"])
    assert not gone.wait(0.1)
    alive["value"] = False
    assert gone.wait(2)
    thread.join(2)
    assert not thread.is_alive()
