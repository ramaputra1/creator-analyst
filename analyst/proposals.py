"""Change proposals from the AI and their execution after approval."""

from __future__ import annotations

import json
import sqlite3

from analyst import db, report
from analyst.ai import registry

KINDS_APPLICABLE = {"youtube": {"title", "description", "tags"}}

SCHEMA = {
    "type": "object",
    "properties": {
        "proposals": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "platform": {"type": "string", "enum": ["youtube", "instagram", "facebook", "tiktok"]},
                    "post_id": {"type": "string"},
                    "kind": {"type": "string", "enum": ["title", "description", "tags", "note"]},
                    "new_value": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["platform", "post_id", "kind", "new_value", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["proposals"],
    "additionalProperties": False,
}

TASK = """Task: from the data below, make at most 5 change proposals that are most likely to improve performance.

Proposal kinds:
- "title": a new title for a YouTube video performing below the median (low ratio_vs_median). At most 100 characters, honest to the video's content, in the target audience's language (English for US viewers).
- "description": a new opening paragraph for the description (2-3 sentences) that REPLACES the first paragraph of the old description.
- "tags": a comma-separated list of tags.
- "note": advice Rama must carry out manually (thumbnail, video ideas, upload schedule). post_id may be empty.

Rules:
- Only propose changes the data supports; quote the numbers in the reason (1-2 sentences, in {language}).
- Never propose changing a video less than 3 days old, or a clip that has a campaign_id (Whop campaign).
- Never change a video that already performs above the median.
- post_id must match the data exactly. If nothing is worth changing, return an empty list."""

EXTRA = """Current title, description, and tags for the relevant posts:
```json
{posts}
```"""


def generate(conn: sqlite3.Connection, summary: dict, config: dict) -> tuple[list[int], float]:
    posts = [dict(r) for r in conn.execute(
        "SELECT platform, post_id, title, substr(description, 1, 600) AS description, tags FROM posts "
        "WHERE platform='youtube' ORDER BY published_at DESC LIMIT 40")]
    task = TASK.format(language=config.get("general.language", "English"))
    system = report.role_prompt(config) + "\n\n" + task
    user = report.data_block(summary) + "\n\n" + EXTRA.format(posts=json.dumps(posts, ensure_ascii=False))
    res = registry.complete(conn, "proposals", system, [{"role": "user", "content": user}], json_schema=SCHEMA)
    data, cost = res.data or {}, res.cost_usd
    known = {(p["platform"], p["post_id"]): p for p in posts}
    ids = []
    for u in data.get("proposals", [])[:5]:
        current = None
        post = known.get((u["platform"], u["post_id"]))
        if u["kind"] != "note":
            if not post:
                continue  # made-up post_id: drop it
            current = {"title": post["title"], "description": (post["description"] or "").split("\n\n")[0],
                       "tags": post["tags"]}.get(u["kind"])
        cur = conn.execute(
            "INSERT INTO proposals (created_at, platform, post_id, kind, current_value, proposed_value, reason) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (db.now(), u["platform"], u["post_id"] or None, u["kind"], current, u["new_value"], u["reason"]),
        )
        ids.append(cur.lastrowid)
    conn.commit()
    return ids, cost


def get(conn: sqlite3.Connection, pid: int) -> dict | None:
    row = conn.execute(
        "SELECT p.*, x.title AS post_title, x.url AS post_url FROM proposals p "
        "LEFT JOIN posts x ON x.platform = p.platform AND x.post_id = p.post_id WHERE p.id=?", (pid,)
    ).fetchone()
    return dict(row) if row else None


def applicable(p: dict) -> bool:
    return p["kind"] in KINDS_APPLICABLE.get(p["platform"], set())


def decide(conn: sqlite3.Connection, pid: int, approve: bool, executor=None) -> dict:
    """Approve: apply it to the platform (if the kind can be executed). Reject: just mark it."""
    p = get(conn, pid)
    if not p:
        raise KeyError(pid)
    if p["status"] != "pending":
        return p
    if not approve:
        conn.execute("UPDATE proposals SET status='rejected', decided_at=? WHERE id=?", (db.now(), pid))
    elif not applicable(p):
        conn.execute("UPDATE proposals SET status='approved', decided_at=?, result=? WHERE id=?",
                     (db.now(), "Noted. This change is done manually.", pid))
    else:
        try:
            executor = executor or _youtube_executor()
            result = executor(p)
            conn.execute("UPDATE proposals SET status='executed', decided_at=?, result=? WHERE id=?",
                         (db.now(), result, pid))
            field = {"title": "title", "tags": "tags"}.get(p["kind"])
            if field:
                conn.execute(f"UPDATE posts SET {field}=? WHERE platform=? AND post_id=?",
                             (p["proposed_value"], p["platform"], p["post_id"]))
        except Exception as e:  # noqa: BLE001 - store the failure reason so it can be shown
            conn.execute("UPDATE proposals SET status='failed', decided_at=?, result=? WHERE id=?",
                         (db.now(), str(e)[:500], pid))
    conn.commit()
    return get(conn, pid)


def _youtube_executor():
    from analyst.collectors import youtube
    return youtube.apply_change
