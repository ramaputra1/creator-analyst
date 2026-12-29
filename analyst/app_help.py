"""What Ask AI knows about the app itself (BLUEPRINT 8.4): a short manual, and the app's current state.

The state never holds secrets, emails, account ids, or account names: only whether something is set up,
when it last worked, and a short error with links and tokens removed.
"""

from __future__ import annotations

import datetime as dt
import re
import sqlite3

from analyst import __version__, accounts, secrets
from analyst.logs import mask

MANUAL = """Social Analyst is Rama's desktop app. It reads YouTube, Instagram, Facebook Page, and TikTok analytics,
writes reports with AI, and changes an account only after Rama approves each proposal. Data stays on this
computer.

Pages
- Overview: totals and trends per platform, goal progress, "New and scheduled" videos with "Check with Ask AI",
  and the "Collect data now" button.
- Content: every post with its numbers; filters by platform and format; scheduled, private, and unlisted
  videos have a label; "Views now" is YouTube's live counter.
- Reports: weekly reports written by the AI; "Write report now".
- Proposals: changes the AI suggests (title, description, tags, thumbnail, comment replies, playlists). Rama
  can edit, approve, or reject each one. Nothing changes on an account before approval. An executed change
  can be reverted, and its effect is measured after 7 and 14 days against similar videos (Outcomes tab).
  Whop campaign clips are never changed. A video changed in the last 14 days gets no new change.
- Ask AI: this chat. It reads the account data and this app. "Question ideas" has starter questions.
- Whop: campaign clips and estimated payouts; TikTok numbers can be imported from a CSV file.
- Settings tabs: AI, Accounts, Telegram, Schedule, Goals, Profile, Cloud history, App.

Connecting accounts (Settings > Accounts; every card has a "Step-by-step guide" with pictures)
- YouTube (about 5 minutes): on Google Cloud, open Google Auth Platform Personal mode, choose "Desktop app",
  download the key file (client_secret.json), turn on YouTube Data API v3, YouTube Analytics API, and YouTube
  Reporting API, then choose the file in the YouTube card, press Connect, sign in, and allow access. Delete
  the downloaded file afterwards. A Google app in Testing status needs "Connect again" every 7 days;
  Personal mode or a published app does not.
- Instagram: the account must be Professional (Business or Creator). Create a Meta app with the Instagram
  use case, open "API setup with Instagram login", add the account, generate a token, and paste it in the
  Instagram card. The token lasts 60 days; the app refreshes it while it is valid.
- Facebook Page: give the Meta app the Page use case, paste its App ID and App secret in the Facebook Page
  card, make a user token in Graph API Explorer (pages_show_list, pages_read_engagement, read_insights),
  paste it within the hour, press "Exchange for Page token", choose the Page, and press Connect.
- TikTok live: create a TikTok developer app, switch to Sandbox, add Login Kit and Display API, add the
  account as a target user, then copy the client key and secret into the TikTok card and press Connect.
- TikTok without a developer app: download the data in TikTok Studio Analytics and import the CSV in the
  "TikTok CSV import" card.
- Telegram: in Telegram, open @BotFather, send /newbot, copy the token, paste it in Settings > Telegram,
  press "Show pairing code", and send that code to the bot. Bot commands: /summary, /proposals, /report,
  /collect, /cost, /pause, /resume, /help; any other text is a question to the AI.

Data and schedule
- Data is collected daily at the time in Settings > Schedule, with "Collect data now" on Overview, with
  /collect in Telegram, and before an Ask AI answer when the data is older than the refresh setting.
- YouTube analytics arrive 2 to 3 days late; titles, privacy, and live counts are current at each collect.
- A login that expired shows "Login needed" on the account card: press "Connect again".

AI (Settings > AI)
- Providers: Claude with an API key, Claude plan (Rama's Claude Pro or Max through Claude Code on this
  computer, no API key, shares the plan's limits), OpenAI, Gemini, or Ollama on this computer.
- Separate models for reports and for Ask AI, an effort level, and a monthly budget: AI calls stop when the
  next one would go over it. The Claude plan costs nothing per call here.
- "Use with Claude Code": press Connect, then run `claude` in a terminal and ask about the channel there.
  Claude Code can read the app and add pending proposals; Rama still approves them in the app.

Cloud history and computers (Settings > Cloud history)
- Optional: after Rama agrees to the notice, the app keeps a history in Rama's own Google Drive (app folder)
  and a web page shows it from any device; proposals can be approved there too.
- One computer is the home: only it collects data and changes accounts. "Move it to this computer" moves
  the home with one confirmation; the logins are connected again once on the new computer.

Troubleshooting
- Numbers look old: press "Collect data now"; YouTube's daily numbers still lag 2 to 3 days.
- An account shows "needs login": Settings > Accounts > Connect again.
- AI stopped answering: the monthly budget may be used up (Settings > AI), or Claude Code is not signed in
  (run `claude` in a terminal once).
- The engine does not start: the window shows the error with "Restart" and "Open log folder"."""

_LINK = re.compile(r"https?://\S+")
# "access_token=...", "client_secret: ..." and the like, also outside a link.
_KEY_VALUE = re.compile(r"(?i)\b([a-z_]*(?:token|secret|code|key|password)[a-z_]*)\s*[=:]\s*[^\s,;\"']+")
PLATFORM_NAMES = {"youtube": "YouTube", "instagram": "Instagram", "facebook": "Facebook Page", "tiktok": "TikTok",
                  "telegram": "Telegram"}


def _clean(text: str | None, limit: int = 160) -> str | None:
    """An error message without links (they can hold tokens) and with token-like text masked."""
    if not text:
        return None
    text = mask(_KEY_VALUE.sub(r"\1=***", _LINK.sub("[link]", text)))
    return text[:limit] + ("..." if len(text) > limit else "")


def status(conn: sqlite3.Connection, config: dict, today: dt.date) -> dict:
    """The app's state right now, for questions such as "why is YouTube not updating?"."""
    from analyst.ai import registry

    acc = []
    for platform in accounts.PLATFORMS:
        a = accounts.get(conn, platform)
        acc.append({k: v for k, v in {
            "platform": PLATFORM_NAMES[platform],
            "status": a["status"],  # not_connected, connected, needs_login, error
            "last_ok_at": a["last_ok_at"],
            "token_expires_at": a["token_expires_at"],
            "can_change_videos": bool(a["can_write"]) if platform == "youtube" else None,
            "last_error": _clean(a["last_error"]) if a["status"] in ("needs_login", "error") else None,
        }.items() if v is not None})
    provider = config.get("ai.provider")
    cloud_state = config.get("cloud.state") or {}
    return {
        "app_version": __version__,
        "accounts": acc,
        "ai": {"provider": registry.LABELS.get(provider, provider), "ready": registry.available(conn),
               "model_for_reports": config.get("ai.model_report"), "model_for_ask": config.get("ai.model_chat"),
               "effort": config.get("ai.effort"), "monthly_budget_usd": config.get("ai.monthly_budget_usd"),
               "spent_this_month_usd": round(registry.month_cost(conn, today), 4)},
        "telegram": {"bot_token_saved": bool(secrets.get_secret("telegram_bot_token")),
                     "paired": config.get("telegram.chat_id") is not None},
        "cloud_history": {"on": bool(config.get("cloud.enabled")), "last_sync_at": cloud_state.get("last_sync_at"),
                          "needs_login": bool(cloud_state.get("needs_login")),
                          "last_error": _clean(cloud_state.get("last_error")),
                          "this_computer_is_home": config.get("device.away") is None},
    }
