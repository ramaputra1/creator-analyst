"""App commands. Run from the repo folder:  python -m analyst.cli <command>

  serve                Run the web app + Telegram bot + scheduler
  youtube-login FILE   Grant YouTube access once, print the refresh token (--write for the Proposals feature)
  collect              Fetch data from every configured platform
  alerts               Check daily alerts and send any that fire
  report [--dry-run]   Write the weekly report with Claude and send it
  summary              Print the number summary (JSON) without AI
  campaign-add ...     Record a Whop campaign
  link-clip ...        Mark a clip as part of a Whop campaign
  sample               Create sample data in data/sample.db for testing
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path

import yaml

from analyst import alerts, db, metrics, notify

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: str | None) -> dict:
    for candidate in [path, ROOT / "config.yaml", ROOT / "config.example.yaml"]:
        if candidate and Path(candidate).exists():
            return yaml.safe_load(Path(candidate).read_text()) or {}
    return {}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="analyst", description="AI social media analytics analyst")
    ap.add_argument("--db", default=os.environ.get("ANALYST_DB", str(db.DEFAULT_DB)))
    ap.add_argument("--config", default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("serve")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    p = sub.add_parser("youtube-login")
    p.add_argument("client_secret_file")
    p.add_argument("--write", action="store_true", help="add permission to change title/description/tags")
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

    args = ap.parse_args(argv)
    config = load_config(args.config)

    if args.cmd == "youtube-login":
        from analyst.collectors import youtube
        youtube.login(args.client_secret_file, write=args.write)
        return

    if args.cmd == "serve":
        import uvicorn
        os.environ["ANALYST_DB"] = args.db
        uvicorn.run("analyst.web:app", host=args.host, port=args.port)
        return

    if args.cmd == "sample":
        path = ROOT / "data" / "sample.db"
        path.unlink(missing_ok=True)
        from analyst import sample
        sample.generate(db.connect(path))
        print(f"Sample data created: {path}\nTry: python -m analyst.cli --db {path} report --dry-run")
        return

    conn = db.connect(args.db)

    if args.cmd == "collect":
        if os.environ.get("YT_REFRESH_TOKEN"):
            from analyst.collectors import youtube
            print("YouTube:", youtube.YouTubeCollector(conn).collect())
        else:
            print("YouTube skipped: YT_REFRESH_TOKEN is not set.")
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
        text, cost = report.write_report(summary, config)
        report.save(conn, text, cost, summary)
        print(f"Estimated cost: US${cost:.3f}")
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
