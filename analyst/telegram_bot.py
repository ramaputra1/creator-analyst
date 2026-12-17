"""Two-way Telegram bot (long polling, no webhook, so no domain needed).

Only the chat with TELEGRAM_CHAT_ID is served. Anyone else who finds the bot
is only told their own chat id, with no access to data.
"""

from __future__ import annotations

import asyncio
import logging
import os

import httpx

from analyst import chat, db, jobs, metrics, notify, proposals, secrets, settings

log = logging.getLogger(__name__)

HELP = """Commands:
/summary - numbers for the last 7 days
/proposals - change proposals waiting for approval
/report - write the weekly report now (uses Claude, about US$0.30)
/collect - fetch the latest data now
/help - this list of commands

Or just type a question, for example: "why did views drop this week?" """


def _pct(change: dict, key: str) -> str:
    return "" if change.get(key) is None else f" ({change[key]:+.0f}%)"


def quick_summary(conn, config) -> str:
    s = metrics.build_summary(conn, config)
    if not s["accounts"]:
        return "No data yet. Connect an account first on the Settings page."
    lines = []
    for a in s["accounts"]:
        w, ch = a.get("this_week"), a.get("change_pct", {})
        if not w:
            lines.append(f"{a['platform']}: {a.get('post_count', 0)} posts, no daily data yet.")
            continue

        lines.append(f"{a['platform'].upper()} (7 days to {a['data_until']})\n"
                     f"Views {w['views']:,}{_pct(ch, 'views')}, "
                     f"watch hours {w['watch_hours']:,}{_pct(ch, 'watch_hours')}, "
                     f"subscribers {w['subs_net']:+}")
        prog = a.get("monetization_progress")
        if prog:
            lines.append(f"Monetization: {prog['watch_hours_365d']:,} / {prog['target_hours']:,} hours, "
                         f"{prog['subscribers']:,} / {prog['target_subscribers']:,} subscribers")
    if s["whop"]:
        lines.append(f"Whop: estimated US${s['whop_total_estimate_usd']:,} from {len(s['whop'])} clips")
    return "\n\n".join(lines)


class Bot:
    def __init__(self, token: str, owner_chat: str):
        self.base = f"https://api.telegram.org/bot{token}"
        self.owner = str(owner_chat)
        self.offset = 0

    async def call(self, client: httpx.AsyncClient, method: str, **payload):
        r = await client.post(f"{self.base}/{method}", json=payload, timeout=70)
        r.raise_for_status()
        return r.json().get("result")

    async def run(self) -> None:
        async with httpx.AsyncClient() as client:
            await self.call(client, "setMyCommands", commands=[
                {"command": "summary", "description": "Numbers for the last 7 days"},
                {"command": "proposals", "description": "Proposals waiting for approval"},
                {"command": "report", "description": "Write the weekly report now"},
                {"command": "collect", "description": "Fetch the latest data"},
                {"command": "help", "description": "List of commands"},
            ])
            while True:
                try:
                    updates = await self.call(client, "getUpdates", offset=self.offset, timeout=50,
                                              allowed_updates=["message", "callback_query"])
                    for u in updates or []:
                        self.offset = u["update_id"] + 1
                        try:
                            await self.handle(client, u)
                        except Exception:
                            log.exception("Telegram handler error")
                except (httpx.HTTPError, TimeoutError) as e:
                    log.warning("Telegram polling error: %s", e)
                    await asyncio.sleep(5)

    async def handle(self, client: httpx.AsyncClient, u: dict) -> None:
        if "callback_query" in u:
            q = u["callback_query"]
            chat_id = str(q["message"]["chat"]["id"])
            if not self.owner or chat_id != self.owner:
                return
            action, _, pid = q.get("data", "").partition(":")
            await self.call(client, "answerCallbackQuery", callback_query_id=q["id"], text="Processing...")
            p = await asyncio.to_thread(self._decide, int(pid), action == "ok")
            await self.call(client, "editMessageText", chat_id=chat_id, message_id=q["message"]["message_id"],
                            text=notify.proposal_text(p))
            return

        msg = u.get("message") or {}
        chat_id, text = str(msg.get("chat", {}).get("id", "")), (msg.get("text") or "").strip()
        if not chat_id or not text:
            return
        if chat_id != self.owner:
            hint = "" if self.owner else " Put this number in TELEGRAM_CHAT_ID, then restart the app."
            await self.call(client, "sendMessage", chat_id=chat_id,
                            text=f"This bot is private. Your chat id: {chat_id}.{hint}")
            return

        cmd = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
        if cmd in ("/start", "/help"):
            await self.reply(client, HELP)
        elif cmd == "/summary":
            await self.reply(client, await asyncio.to_thread(self._with_conn, quick_summary))
        elif cmd == "/proposals":
            items = await asyncio.to_thread(self._pending)
            if not items:
                await self.reply(client, "No proposals are waiting.")
            for p in items:
                await self.call(client, "sendMessage", chat_id=self.owner, text=notify.proposal_text(p),
                                reply_markup=notify.proposal_buttons(p))
        elif cmd == "/report":
            jobs.start("report")
            await self.reply(client, "Writing the report, usually 1-2 minutes.")
        elif cmd == "/collect":
            jobs.start("collect")
            await self.reply(client, "Fetching the latest data...")
        elif cmd:
            await self.reply(client, "Unknown command.\n\n" + HELP)
        else:
            await self.call(client, "sendChatAction", chat_id=self.owner, action="typing")
            answer = await asyncio.to_thread(self._ask, text)
            await self.reply(client, answer)

    async def reply(self, client: httpx.AsyncClient, text: str) -> None:
        for part in notify.chunks(text):
            await self.call(client, "sendMessage", chat_id=self.owner, text=part, disable_web_page_preview=True)

    # ---- synchronous work on a separate thread ----------------------------
    def _with_conn(self, fn):
        conn = db.connect(jobs.DB_PATH)
        try:
            return fn(conn, settings.all(conn))
        finally:
            conn.close()

    def _ask(self, text: str) -> str:
        try:
            return self._with_conn(lambda conn, cfg: chat.answer(conn, cfg, text, "telegram"))
        except Exception as e:  # noqa: BLE001
            return f"Could not answer: {e}"

    def _pending(self) -> list[dict]:
        def q(conn, _):
            ids = [r["id"] for r in conn.execute("SELECT id FROM proposals WHERE status='pending' ORDER BY id")]
            return [proposals.get(conn, i) for i in ids]
        return self._with_conn(q)

    def _decide(self, pid: int, ok: bool) -> dict:
        return self._with_conn(lambda conn, _: proposals.decide(conn, pid, ok))


def from_secrets() -> Bot | None:
    token = secrets.get_secret("telegram_bot_token")
    if not token:
        return None
    # Without TELEGRAM_CHAT_ID the bot still runs, but only tells senders their chat id.
    return Bot(token, os.environ.get("TELEGRAM_CHAT_ID", ""))
