"""Send messages to Telegram. Without a bot token or chat id, messages only go to the log."""

from __future__ import annotations

import logging

import requests

from analyst import secrets

log = logging.getLogger(__name__)

LIMIT = 4000  # Telegram's message limit is 4096 characters


def _token() -> str | None:
    return secrets.get_secret("telegram_bot_token")


def _chat_id() -> str | None:
    """The paired chat (telegram.chat_id setting)."""
    from analyst import db, jobs, settings  # jobs imports this module

    conn = db.connect(jobs.DB_PATH)
    try:
        return settings.get(conn, "telegram.chat_id") or None
    finally:
        conn.close()


def configured() -> bool:
    return bool(_token() and _chat_id())


def chunks(text: str, limit: int = LIMIT) -> list[str]:
    parts, current = [], ""
    for para in text.split("\n\n"):
        while len(para) > limit:  # a very long paragraph is force-split
            if current:
                parts.append(current)
                current = ""
            parts.append(para[:limit])
            para = para[limit:]
        candidate = f"{current}\n\n{para}" if current else para
        if len(candidate) > limit:
            parts.append(current)
            current = para
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


def api(method: str, payload: dict) -> dict:
    token = _token()
    if not token:
        raise RuntimeError("Telegram bot token is not set.")
    resp = requests.post(f"https://api.telegram.org/bot{token}/{method}", json=payload, timeout=30)
    resp.raise_for_status()
    return resp.json()


def send(text: str, chat_id: str | None = None, reply_markup: dict | None = None) -> bool:
    chat = chat_id or _chat_id()
    if not _token() or not chat:
        log.info("Telegram not configured, message not sent:\n%s", text)
        return False
    parts = chunks(text)
    for i, part in enumerate(parts):
        payload = {"chat_id": chat, "text": part, "disable_web_page_preview": True}
        if reply_markup and i == len(parts) - 1:
            payload["reply_markup"] = reply_markup
        api("sendMessage", payload)
    return True


def proposal_text(p: dict) -> str:
    lines = [f"Proposal #{p['id']} ({p['platform']}, {p['kind']})"]
    if p.get("post_title"):
        lines.append(f"Video: {p['post_title']}")
    if p.get("current_value"):
        lines.append(("Comment: " if p["kind"] == "comment_reply" else "Current: ") + p["current_value"])
    lines.append(("Reply: " if p["kind"] == "comment_reply" else "Proposed: ") + p["proposed_value"])
    if p.get("reason"):
        lines.append(f"Reason: {p['reason']}")
    if p["status"] != "pending":
        lines.append(f"Status: {p['status']}" + (f". {p['result']}" if p.get("result") else ""))
    return "\n".join(lines)


def proposal_buttons(p: dict) -> dict | None:
    if p["status"] != "pending":
        return None
    return {"inline_keyboard": [[
        {"text": "Approve", "callback_data": f"ok:{p['id']}"},
        {"text": "Reject", "callback_data": f"no:{p['id']}"},
    ]]}


CONFIRM = {
    "title": "This will change the title on YouTube. Apply it?",
    "description": "This will change the description opening on YouTube. Apply it?",
    "tags": "This will change the tags on YouTube. Apply it?",
    "thumbnail": "This will replace the thumbnail on YouTube. Apply it?",
    "comment_reply": "This will post the reply publicly on YouTube. Post it?",
    "playlist": "This will add the video to the playlist on YouTube. Apply it?",
}


def needs_confirm(p: dict) -> bool:
    """Write actions get a second tap in Telegram (BLUEPRINT section 11)."""
    return bool(p.get("executable")) and p["kind"] in CONFIRM


def confirm_text(p: dict) -> str:
    return proposal_text(p) + "\n\n" + CONFIRM[p["kind"]]


def confirm_buttons(p: dict) -> dict:
    return {"inline_keyboard": [[
        {"text": "Yes, apply", "callback_data": f"yes:{p['id']}"},
        {"text": "Cancel", "callback_data": f"back:{p['id']}"},
    ]]}


def send_proposal(p: dict | None) -> None:
    if p:
        send(proposal_text(p), reply_markup=proposal_buttons(p))
