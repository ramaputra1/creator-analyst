"""Send messages to Telegram. Without TELEGRAM_BOT_TOKEN, messages are only printed."""

from __future__ import annotations

import os

import requests

LIMIT = 4000  # Telegram's message limit is 4096 characters


def configured() -> bool:
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))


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
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    resp = requests.post(f"https://api.telegram.org/bot{token}/{method}", json=payload, timeout=30)
    resp.raise_for_status()
    return resp.json()


def send(text: str, chat_id: str | None = None, reply_markup: dict | None = None) -> bool:
    chat = chat_id or os.environ.get("TELEGRAM_CHAT_ID")
    if not os.environ.get("TELEGRAM_BOT_TOKEN") or not chat:
        print(text)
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
        lines.append(f"Current: {p['current_value']}")
    lines.append(f"Proposed: {p['proposed_value']}")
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


def send_proposal(p: dict | None) -> None:
    if p:
        send(proposal_text(p), reply_markup=proposal_buttons(p))
