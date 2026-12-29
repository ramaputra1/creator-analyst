"""Two-way Telegram bot (long polling, no webhook, so no domain needed).

Only the paired chat (the telegram.chat_id setting) is served. Pairing: Settings shows a 6-digit
code valid for 10 minutes; whoever sends it to the bot becomes the owner. Anyone else gets no data.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hmac
import logging
import secrets as pysecrets
import threading
import time

import httpx

from analyst import (
    accounts,
    chat,
    db,
    jobs,
    metrics,
    notify,
    proposals,
    schedule,
    secrets,
    settings,
)
from analyst.actions.base import ActionError

log = logging.getLogger(__name__)

HELP = """Commands:
/summary - numbers for the last 7 days
/proposals - change proposals waiting for approval
/report - write the weekly report now (uses Claude, about US$0.30)
/collect - fetch the latest data now
/cost - AI cost this month
/pause - pause the schedule
/resume - resume the schedule
/help - this list of commands

Or just type a question, for example: "why did views drop this week?" """

PAIRING_SECONDS = 10 * 60
PAIRING_MAX_TRIES = 5
AWAY_SLEEP = 60  # seconds between checks while another computer runs Social Analyst
_pairing: dict | None = None  # {"code": "123456", "expires": monotonic seconds, "tries": int}
_pairing_lock = threading.Lock()


def new_pairing_code() -> tuple[str, int]:
    """A fresh 6-digit code. Returns (code, seconds valid). Replaces any earlier code."""
    global _pairing
    code = f"{pysecrets.randbelow(1_000_000):06d}"
    with _pairing_lock:
        _pairing = {"code": code, "expires": time.monotonic() + PAIRING_SECONDS, "tries": 0}
    return code, PAIRING_SECONDS


def pairing_active() -> bool:
    with _pairing_lock:
        return bool(_pairing and time.monotonic() < _pairing["expires"])


def _check_pairing(text: str) -> bool:
    """True when text is the active code. Wrong 6-digit guesses use up the code after 5 tries."""
    global _pairing
    guess = text.strip()
    if not (len(guess) == 6 and guess.isdigit()):
        return False
    with _pairing_lock:
        if not _pairing or time.monotonic() >= _pairing["expires"]:
            return False
        if hmac.compare_digest(guess, _pairing["code"]):
            _pairing = None
            return True
        _pairing["tries"] += 1
        if _pairing["tries"] >= PAIRING_MAX_TRIES:
            _pairing = None
        return False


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


def cost_text(conn) -> str:
    today = dt.date.today()
    spent = metrics.ai_cost_month(conn, today)
    budget = settings.get(conn, "ai.monthly_budget_usd")
    return f"AI cost in {today:%B %Y}: US${spent:,.2f} of the US${budget:,.2f} monthly budget."


class Bot:
    def __init__(self, token: str, owner_chat: str | None):
        self.base = f"https://api.telegram.org/bot{token}"
        self.owner = str(owner_chat or "")
        self.offset = 0

    async def call(self, client: httpx.AsyncClient, method: str, **payload):
        r = await client.post(f"{self.base}/{method}", json=payload, timeout=70)
        r.raise_for_status()
        return r.json().get("result")

    async def run(self) -> None:
        async with httpx.AsyncClient() as client:
            try:
                me = await self.call(client, "getMe")
                await self.call(client, "setMyCommands", commands=[
                    {"command": "summary", "description": "Numbers for the last 7 days"},
                    {"command": "proposals", "description": "Proposals waiting for approval"},
                    {"command": "report", "description": "Write the weekly report now"},
                    {"command": "collect", "description": "Fetch the latest data"},
                    {"command": "cost", "description": "AI cost this month"},
                    {"command": "pause", "description": "Pause the schedule"},
                    {"command": "resume", "description": "Resume the schedule"},
                    {"command": "help", "description": "List of commands"},
                ])
            except httpx.HTTPStatusError as e:
                log.error("Telegram rejected the bot token (HTTP %s).", e.response.status_code)
                await asyncio.to_thread(self._with_conn, lambda conn, _: accounts.failed(
                    conn, "telegram", "Telegram rejected the bot token.", needs_login=True))
                return
            except httpx.HTTPError as e:
                log.warning("Telegram not reachable at start: %s", e)
                me = None
            if me:
                username = f"@{me.get('username', '')}"
                await asyncio.to_thread(self._with_conn, lambda conn, _: accounts.update(
                    conn, "telegram", "connected" if self.owner else "not_connected", display_name=username,
                    last_error=None))
            while True:
                if await asyncio.to_thread(self._with_conn, lambda conn, cfg: cfg["device.away"]):
                    await asyncio.sleep(AWAY_SLEEP)  # another computer is the home; its bot answers (BLUEPRINT 25.3)
                    continue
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
            text, buttons = await asyncio.to_thread(self._callback, action, int(pid))
            await self.call(client, "editMessageText", chat_id=chat_id, message_id=q["message"]["message_id"],
                            text=text, **({"reply_markup": buttons} if buttons else {}))
            return

        msg = u.get("message") or {}
        chat_id, text = str(msg.get("chat", {}).get("id", "")), (msg.get("text") or "").strip()
        if not chat_id or not text:
            return
        if chat_id != self.owner:
            if _check_pairing(text):
                await asyncio.to_thread(self._pair, chat_id)
                await self.call(client, "sendMessage", chat_id=chat_id,
                                text="Paired. Social Analyst will send reports, alerts, and proposals to this chat.\n\n"
                                     + HELP)
            else:
                await self.call(client, "sendMessage", chat_id=chat_id,
                                text="This bot is private. To connect it, send the 6-digit code from "
                                     "Social Analyst > Settings > Telegram.")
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
        elif cmd == "/cost":
            await self.reply(client, await asyncio.to_thread(self._with_conn, lambda conn, _: cost_text(conn)))
        elif cmd in ("/pause", "/resume"):
            await asyncio.to_thread(schedule.set_paused, cmd == "/pause")
            await self.reply(client, "Schedule paused. Send /resume to start it again." if cmd == "/pause"
                             else "Schedule resumed.")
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

    def _pair(self, chat_id: str) -> None:
        def save(conn, _):
            settings.set(conn, "telegram.chat_id", chat_id)
            accounts.update(conn, "telegram", "connected", account_id=chat_id, last_error=None)
        self._with_conn(save)
        self.owner = chat_id
        log.info("Telegram paired with a new chat.")

    def _ask(self, text: str) -> str:
        try:
            return self._with_conn(lambda conn, cfg: chat.answer(
                conn, cfg, text, "telegram", refresh_note=chat.refresh_if_stale(conn, cfg))["content"])
        except Exception as e:  # noqa: BLE001
            return f"Could not answer: {e}"

    def _pending(self) -> list[dict]:
        def q(conn, _):
            ids = [r["id"] for r in conn.execute("SELECT id FROM proposals WHERE status='pending' ORDER BY id")]
            return [proposals.get(conn, i) for i in ids]
        return self._with_conn(q)

    def _callback(self, action: str, pid: int) -> tuple[str, dict | None]:
        """Approve (ok) asks for a second tap on write actions (yes); back returns to the proposal."""
        def work(conn, _):
            p = proposals.get(conn, pid)
            if not p:
                return "This proposal no longer exists.", None
            if p["status"] != "pending" or action == "back":
                return notify.proposal_text(p), notify.proposal_buttons(p)
            if action == "ok" and notify.needs_confirm(p):
                return notify.confirm_text(p), notify.confirm_buttons(p)
            if action not in ("ok", "yes", "no"):
                return notify.proposal_text(p), notify.proposal_buttons(p)
            try:
                p = proposals.decide(conn, pid, action != "no", via="telegram")
            except ActionError as e:
                return notify.proposal_text(p) + f"\n\nNot applied: {e}", notify.proposal_buttons(p)
            return notify.proposal_text(p), notify.proposal_buttons(p)
        return self._with_conn(work)


def from_secrets() -> Bot | None:
    """The bot, when a token is saved. Without a paired chat it only accepts the pairing code."""
    token = secrets.get_secret("telegram_bot_token")
    if not token:
        return None
    conn = db.connect(jobs.DB_PATH)
    try:
        owner = settings.get(conn, "telegram.chat_id")
    finally:
        conn.close()
    return Bot(token, owner)
