"""App commands:  python -m analyst <command>

  serve                Run the engine: local API + web UI + Telegram bot + scheduler
                       (--port 0 picks a free port; --stdin-watch reads commands from the shell)
  youtube-login FILE   Grant YouTube access once, save it in the keychain (--write for the Proposals feature)
  secret-set NAME      Save a secret (API key, bot token) in the keychain; the value is typed, not echoed
  secret-status        Show which secrets are set (never the values)
  collect              Fetch data from every configured platform
  alerts               Check daily alerts and send any that fire
  report [--dry-run]   Write the weekly report with Claude and send it
  summary              Print the number summary (JSON) without AI
  campaign-add ...     Record a Whop campaign
  link-clip ...        Mark a clip as part of a Whop campaign
  sample               Create sample data in data/sample.db for testing
  mcp                  Let Claude Code read the data (MCP over stdin/stdout; started by Claude Code)
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import socket
import sys

from analyst import alerts, db, logs, metrics, notify, paths, settings

log = logging.getLogger("analyst")

HOST = "127.0.0.1"  # the engine never listens on another interface (AGENTS.md hard rule 5)


def _listen(port: int) -> socket.socket:
    """Bind the socket ourselves, so port 0 gives a free port we can announce before uvicorn starts."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if os.name != "nt":  # on Windows SO_REUSEADDR would let another process share the port
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((HOST, port))
    sock.listen(128)
    return sock


def serve(db_path: str, port: int, stdin_watch: bool) -> None:
    import secrets as pysecrets

    import uvicorn

    from analyst import control, jobs, schedule
    from analyst.api.app import create_app

    jobs.DB_PATH = db_path
    conn = db.connect(db_path)  # migrations run here, before READY
    settings.import_legacy_config(conn)
    paused = settings.get(conn, "schedule.paused")
    conn.close()

    token = os.environ.get("ANALYST_LAUNCH_TOKEN") or pysecrets.token_hex(32)
    sock = _listen(port)
    port = sock.getsockname()[1]
    app = create_app(port=port, launch_token=token)
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, timeout_graceful_shutdown=3))

    def shutdown() -> None:
        server.should_exit = True

    def run(job: str) -> None:
        if job in jobs.JOBS:
            jobs.start(job)
        else:
            log.warning("Unknown job from the shell: %s", job[:40])

    if stdin_watch:
        control.watch_stdin({"shutdown": shutdown, "run": run,
                             "pause": lambda: schedule.set_paused(True), "resume": lambda: schedule.set_paused(False)})
    parent = os.environ.get("ANALYST_PARENT_PID", "")
    if parent.isdigit():
        control.watch_parent(int(parent), shutdown)

    control.announce_ready(port, paused=paused)
    if not os.environ.get("ANALYST_LAUNCH_TOKEN"):
        # Started by hand, not by the shell. Written to the terminal only, never to the log file.
        sys.stderr.write(f"\nOpen Social Analyst: http://{HOST}:{port}/auth/launch?token={token}\n\n")
        sys.stderr.flush()
    log.info("Engine listening on %s:%s", HOST, port)
    server.run(sockets=[sock])
    log.info("Engine stopped.")


def _secret_names() -> tuple[str, ...]:
    from analyst import secrets
    return tuple(n for n in secrets.NAMES if n != "cookie_secret")


def _secret_command(args: argparse.Namespace) -> None:
    from analyst import secrets
    if args.cmd == "secret-status":
        for name, st in secrets.status().items():
            print(f"{name:24} {'set ' + (st['hint'] or '') if st['set'] else '-'}")
        return
    import getpass
    value = getpass.getpass(f"{args.name}: ").strip()
    if not value:
        raise SystemExit("Nothing entered, nothing saved.")
    secrets.set_secret(args.name, value)
    print(f"{args.name} saved ({secrets.backend()} backend).")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="analyst", description="AI social media analytics analyst")
    ap.add_argument("--db", default=None, help="database file (default: analyst.db in the data folder)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("serve")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")), help="0 = any free port")
    p.add_argument("--stdin-watch", action="store_true", help="read shutdown/run/pause/resume from stdin")
    p = sub.add_parser("youtube-login")
    p.add_argument("client_secret_file")
    p.add_argument("--write", action="store_true", help="add permission to change title/description/tags")
    p = sub.add_parser("secret-set")
    p.add_argument("name", choices=_secret_names())
    sub.add_parser("secret-status")
    sub.add_parser("collect")
    sub.add_parser("alerts")
    p = sub.add_parser("report")
    p.add_argument("--dry-run", action="store_true", help="print the prompt only, without calling Claude")
    sub.add_parser("summary")
    p = sub.add_parser("campaign-add")
    p.add_argument("campaign_id")
    p.add_argument("name")
    p.add_argument("--cpm", type=float, required=True, help="US$ per 1,000 views")
    p.add_argument("--max-payout", type=float)
    p.add_argument("--platforms", default="")
    p.add_argument("--window-days", type=int, default=30)
    p = sub.add_parser("link-clip")
    p.add_argument("platform")
    p.add_argument("post_id")
    p.add_argument("campaign_id")
    sub.add_parser("sample")
    sub.add_parser("mcp")

    args = ap.parse_args(argv)
    if args.cmd == "mcp":  # stdout is the MCP channel (hard rule 6): logs go to stderr and logs/mcp.log only
        logs.setup(log_file=paths.logs_dir() / "mcp.log")
    else:
        logs.setup(to_file=args.cmd == "serve")
    if args.db:
        os.environ["ANALYST_DB"] = args.db
    db_path = str(paths.db_path())

    if args.cmd == "mcp":
        from analyst import mcp_server
        mcp_server.run()
        return

    if args.cmd == "youtube-login":
        from analyst.collectors import youtube
        channel_id, title, can_write = youtube.login(args.client_secret_file, write=args.write)
        from analyst import accounts
        conn = db.connect(db_path)
        accounts.connected_ok(conn, "youtube", account_id=channel_id, display_name=title, can_write=int(can_write))
        conn.close()
        print(f"YouTube connected: {title}")
        return

    if args.cmd == "serve":
        serve(db_path, args.port, args.stdin_watch)
        return

    if args.cmd in ("secret-set", "secret-status"):
        _secret_command(args)
        return

    if args.cmd == "sample":
        path = paths.sample_db_path()
        for suffix in ("", "-wal", "-shm"):
            path.with_name(path.name + suffix).unlink(missing_ok=True)
        from analyst import sample
        sample.generate(db.connect(path))
        print(f"Sample data created: {path}\nTry: python -m analyst --db {path} report --dry-run")
        return

    conn = db.connect(db_path)
    settings.import_legacy_config(conn)
    config = settings.all(conn)

    if args.cmd == "collect":
        from analyst.collectors import youtube
        if youtube.connected():
            print("YouTube:", youtube.YouTubeCollector(conn).collect())
        else:
            print("YouTube skipped: not connected. Run: python -m analyst youtube-login client_secret.json")
        # Phases 2-3: Instagram, Facebook, TikTok go here.

    elif args.cmd == "alerts":
        msgs = alerts.check(conn, config)
        if msgs:
            notify.send("Social media alerts\n\n" + "\n\n".join(msgs))
        else:
            print("No alerts.")

    elif args.cmd == "summary":
        print(json.dumps(metrics.build_summary(conn, config), ensure_ascii=False, indent=1, default=str))

    elif args.cmd == "report":
        summary = metrics.build_summary(conn, config)
        if not summary["accounts"]:
            print("The database is empty. Run `collect` first, or `sample` for sample data.")
            return
        from analyst import report
        if args.dry_run:
            system, user = report.build_prompt(summary, config)
            print(system, "\n\n", user)
            return
        res = report.write_report(conn, summary, config)
        report.save(conn, res, summary)
        text = res.text
        print(f"Cost: US${res.cost_usd:.3f} ({res.provider}, {res.model})")
        notify.send(f"Weekly social media report, {dt.date.today():%d %b %Y}\n\n{text}")

    elif args.cmd == "campaign-add":
        db.upsert(conn, "campaigns", {
            "campaign_id": args.campaign_id, "name": args.name, "platforms": args.platforms,
            "cpm_usd": args.cpm, "max_payout_usd": args.max_payout, "window_days": args.window_days,
        })
        conn.commit()
        print("Campaign saved.")

    elif args.cmd == "link-clip":
        cur = conn.execute("UPDATE posts SET campaign_id=? WHERE platform=? AND post_id=?",
                           (args.campaign_id, args.platform, args.post_id))
        conn.commit()
        print("Clip linked." if cur.rowcount else "Clip is not in the database yet; run collect first.")


if __name__ == "__main__":
    main()
