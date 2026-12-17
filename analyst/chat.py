"""Q&A with the AI analyst (used by the web page and the Telegram bot)."""

from __future__ import annotations

import sqlite3

from analyst import db, metrics, report
from analyst.ai import registry

TASK = """Task: answer Rama's question about how Rama's social media accounts are performing, based on the data below.
- Answer briefly and directly (about 150 words at most unless asked for more), in {language}.
- If the data is missing, say plainly which data is not available yet.
- If the question asks for advice, give concrete steps.
- Plain text with line breaks; you may use - for lists. Do not use tables."""

HISTORY = 12  # number of recent messages to remember


def history(conn: sqlite3.Connection, limit: int = 50) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM (SELECT * FROM chat_messages ORDER BY id DESC LIMIT ?) ORDER BY id", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]


def answer(conn: sqlite3.Connection, config: dict, question: str, source: str) -> dict:
    """Save the question, ask the AI, save the answer. Returns the answer message row."""
    question = question.strip()[:4000]
    conn.execute("INSERT INTO chat_messages (created_at, source, role, content) VALUES (?, ?, 'user', ?)",
                 (db.now(), source, question))
    conn.commit()

    summary = metrics.build_summary(conn, config)
    task = TASK.format(language=config.get("general.language", "English"))
    system = report.role_prompt(config) + "\n\n" + task + "\n\n" + report.data_block(summary)
    msgs = [{"role": r["role"], "content": r["content"]} for r in history(conn, HISTORY)]
    while msgs and msgs[0]["role"] != "user":  # the conversation must start with a user message
        msgs.pop(0)
    msgs = _merge_same_role(msgs)

    res = registry.complete(conn, "chat", system, msgs)
    text = res.text or "Sorry, no answer yet."
    cur = conn.execute(
        "INSERT INTO chat_messages (created_at, source, role, content, cost_usd) VALUES (?, ?, 'assistant', ?, ?)",
        (db.now(), source, text, res.cost_usd))
    conn.commit()
    return dict(conn.execute("SELECT * FROM chat_messages WHERE id=?", (cur.lastrowid,)).fetchone())


def _merge_same_role(msgs: list[dict]) -> list[dict]:
    """Merge consecutive messages from the same role (e.g. after an earlier failed answer)."""
    out: list[dict] = []
    for m in msgs:
        if out and out[-1]["role"] == m["role"]:
            out[-1] = {"role": m["role"], "content": out[-1]["content"] + "\n\n" + m["content"]}
        else:
            out.append(dict(m))
    return out
