"""Change proposals from the AI, and their execution and revert after Rama approves them.

Hard rule 1: executors (`analyst/actions/`) are only called from `decide()` and `revert()` below.
Hard rule 2: posts with a `campaign_id` are dropped in `generate()`, refused in `suggest()`, and blocked
again in `decide()`.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import logging
import sqlite3
import struct

from analyst import paths, report
from analyst.actions.base import ActionError, ApplyResult, Executor
from analyst.actions.youtube import THUMBNAIL_MAX_BYTES, YouTubeExecutor, check_value
from analyst.ai import registry

log = logging.getLogger(__name__)

EXECUTORS: dict[str, type] = {"youtube": YouTubeExecutor}
WRITE_KINDS = {"title", "description", "tags", "thumbnail", "comment_reply", "playlist"}
OUTCOME_KINDS = {"title", "description", "tags", "thumbnail"}  # changes whose effect is measured
EDITABLE_KINDS = {"title", "description", "tags", "thumbnail", "comment_reply", "note"}
ACTION_NAMES = {"title": "set_title", "description": "set_description", "tags": "set_tags",
                "thumbnail": "set_thumbnail", "comment_reply": "reply_comment", "playlist": "add_to_playlist"}
COOLDOWN_DAYS = 14
EXPIRE_DAYS = 14
RETRYABLE = {"failed", "reverted"}  # approve again: retry a failure, or apply a reverted change again
SUGGEST_KINDS = ("title", "description", "tags", "note")  # what Claude Code in a terminal may suggest
NOTE_MAX = 2000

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
                    "kind": {"type": "string",
                             "enum": ["title", "description", "tags", "thumbnail", "playlist", "note"]},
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
- "title": a new title for a YouTube video performing below the median (low ratio_vs_median). At most 100 characters, no < or >, honest to the video's content, in the target audience's language (English for US viewers).
- "description": a new opening paragraph for the description (2-3 sentences) that REPLACES the first paragraph of the old description.
- "tags": a comma-separated list of tags, at most 500 characters in total.
- "thumbnail": direction for a new thumbnail (text on it, colors, composition). You do not make images; Rama makes it and uploads it.
- "playlist": add the video to one of Rama's playlists listed below; new_value is the playlist id exactly as listed.
- "note": advice Rama must carry out manually (video ideas, upload schedule). post_id may be empty.

Rules:
- Only propose changes the data supports; quote the numbers in the reason (1-2 sentences, in {language}).
- Never propose changing a video less than 3 days old, or a clip that has a campaign_id (Whop campaign).
- Never change a video that already performs above the median.
- Only the posts listed below can be changed (others are campaign clips or were changed in the last 14 days).
- Learn from the outcomes of earlier changes listed below: repeat what helped, avoid what hurt.
- post_id must match the data exactly. If nothing is worth changing, return an empty list."""

EXTRA = """Current title, description opening, and tags for the posts that can be changed:
```json
{posts}
```

Rama's playlists:
```json
{playlists}
```

{outcomes}"""


# ---- helpers --------------------------------------------------------------------------------

def _now(now: dt.datetime | None) -> dt.datetime:
    return now or dt.datetime.now(dt.UTC)


def _iso(t: dt.datetime) -> str:
    return t.isoformat(timespec="seconds")


def _first_paragraph(text: str | None) -> str:
    return (text or "").split("\n\n", 1)[0]


def get(conn: sqlite3.Connection, pid: int) -> dict | None:
    row = conn.execute(
        "SELECT p.*, x.title AS post_title, x.url AS post_url, x.thumbnail_url AS post_thumbnail, "
        "x.campaign_id AS post_campaign FROM proposals p "
        "LEFT JOIN posts x ON x.platform = p.platform AND x.post_id = p.post_id WHERE p.id=?", (pid,)
    ).fetchone()
    if not row:
        return None
    p = dict(row)
    p["executable"] = applicable(p)
    p["revertible"] = p["status"] == "executed" and p["kind"] in _revertible(p["platform"])
    return p


def applicable(p: dict) -> bool:
    cls = EXECUTORS.get(p["platform"])
    return bool(cls) and p["kind"] in cls.supported


def _revertible(platform: str) -> frozenset[str]:
    cls = EXECUTORS.get(platform)
    return cls.revertible if cls else frozenset()


def _executor(platform: str) -> Executor:
    return EXECUTORS[platform]()


def _active_change(conn: sqlite3.Connection, platform: str, post_id: str, now: dt.datetime,
                   exclude: int | None = None) -> str | None:
    """executed_at of a change to this post still being measured (applied less than 14 days ago)."""
    since = _iso(now - dt.timedelta(days=COOLDOWN_DAYS))
    row = conn.execute(
        "SELECT executed_at FROM proposals WHERE platform=? AND post_id=? AND status='executed' "
        "AND kind IN ('title','description','tags','thumbnail') AND executed_at>=? AND id IS NOT ? "
        "ORDER BY executed_at DESC LIMIT 1", (platform, post_id, since, exclude)).fetchone()
    return row["executed_at"] if row else None


def _campaign(conn: sqlite3.Connection, platform: str, post_id: str | None) -> bool:
    if not post_id:
        return False
    row = conn.execute("SELECT campaign_id FROM posts WHERE platform=? AND post_id=?", (platform, post_id)).fetchone()
    return bool(row and row["campaign_id"])


# ---- generate -------------------------------------------------------------------------------

def generate(conn: sqlite3.Connection, summary: dict, config: dict,
             now: dt.datetime | None = None) -> tuple[list[int], float]:
    from analyst import outcomes  # outcomes imports this module

    now = _now(now)
    rows = conn.execute(
        "SELECT platform, post_id, title, description, tags, campaign_id FROM posts "
        "WHERE platform='youtube' ORDER BY published_at DESC LIMIT 40").fetchall()
    posts = {(r["platform"], r["post_id"]): dict(r) for r in rows
             if not r["campaign_id"] and not _active_change(conn, r["platform"], r["post_id"], now)}
    shown = [{"platform": p["platform"], "post_id": p["post_id"], "title": p["title"],
              "description": _first_paragraph(p["description"])[:600], "tags": p["tags"]} for p in posts.values()]
    playlists = {pl["id"]: pl["title"] for pl in config.get("youtube.playlists", []) if pl.get("id")}
    task = TASK.format(language=config.get("general.language", "English"))
    system = report.role_prompt(config) + "\n\n" + task
    user = report.data_block(summary) + "\n\n" + EXTRA.format(
        posts=json.dumps(shown, ensure_ascii=False),
        playlists=json.dumps([{"id": k, "title": v} for k, v in playlists.items()], ensure_ascii=False),
        outcomes=outcomes.history_block(conn))
    res = registry.complete(conn, "proposals", system, [{"role": "user", "content": user}], json_schema=SCHEMA)
    ids = []
    for u in (res.data or {}).get("proposals", [])[:5]:
        kind, value, target, current = u["kind"], u["new_value"].strip(), None, None
        post = posts.get((u["platform"], u["post_id"]))
        if kind != "note":
            if not post:
                continue  # made-up post_id, a campaign clip, or a post still being measured: drop it
            try:
                value, current, target = _prepare(kind, value, post, playlists)
            except ActionError:
                continue
        elif _campaign(conn, u["platform"], u["post_id"]):
            continue
        ids.append(_insert(conn, now, u["platform"], u["post_id"], kind, current, value, u["reason"], target))
    conn.commit()
    return ids, res.cost_usd


def _prepare(kind: str, value: str, post: dict, playlists: dict) -> tuple[str, str | None, str | None]:
    """(value, current value, target) for a change to `post`; raises ActionError when the value is not allowed."""
    current = target = None
    if kind in ("title", "description", "tags"):
        current = {"title": post["title"], "description": _first_paragraph(post["description"]),
                   "tags": post["tags"]}[kind]
        value = check_value(kind, value)
    elif kind == "playlist":
        if value not in playlists:
            raise ActionError("Unknown playlist.")
        target, value = value, f"Add to the playlist: {playlists[value]}"
    return value, current, target


def _insert(conn: sqlite3.Connection, now: dt.datetime, platform: str, post_id: str | None, kind: str,
            current: str | None, value: str, reason: str, target: str | None) -> int:
    cur = conn.execute(
        "INSERT INTO proposals (created_at, platform, post_id, kind, current_value, proposed_value, reason, "
        "target_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (_iso(now), platform, post_id or None, kind, current, value, reason, target))
    return cur.lastrowid


def suggest(conn: sqlite3.Connection, platform: str, post_id: str | None, kind: str, new_value: str, reason: str,
            now: dt.datetime | None = None) -> dict:
    """A pending proposal from Claude Code in a terminal (BLUEPRINT section 26.3), with the same checks as
    `generate()`. It changes nothing on an account: Rama approves or rejects it in the app (`decide()`)."""
    now = _now(now)
    value, reason = (new_value or "").strip(), (reason or "").strip()
    if kind not in SUGGEST_KINDS:
        raise ActionError(f"Only these kinds can be suggested: {', '.join(SUGGEST_KINDS)}.")
    if not reason:
        raise ActionError("Give a reason for the suggestion.")
    row = conn.execute("SELECT platform, post_id, title, description, tags, campaign_id FROM posts "
                       "WHERE platform=? AND post_id=?", (platform, post_id or "")).fetchone()
    if (post_id or kind != "note") and not row:
        raise ActionError("No post with this platform and post_id.")
    if row and row["campaign_id"]:
        raise ActionError("This post is a Whop campaign clip. It is never changed.")
    if kind == "note":
        if not value or len(value) > NOTE_MAX:
            raise ActionError(f"A note needs 1-{NOTE_MAX:,} characters.")
        current = target = None
    else:
        if platform not in EXECUTORS:
            raise ActionError("Only YouTube videos can be changed for now; use kind 'note' for other posts.")
        if _active_change(conn, platform, post_id, now):
            raise ActionError(f"This video had a change in the last {COOLDOWN_DAYS} days; its effect is still "
                              "being measured.")
        if conn.execute("SELECT 1 FROM proposals WHERE platform=? AND post_id=? AND kind=? AND status='pending'",
                        (platform, post_id, kind)).fetchone():
            raise ActionError(f"A {kind} proposal for this video is already waiting. Approve, edit, or reject it "
                              "in Social Analyst first.")
        value, current, target = _prepare(kind, value, dict(row), {})
    pid = _insert(conn, now, platform, post_id, kind, current, value, reason[:1000], target)
    conn.commit()
    return get(conn, pid)


# ---- before approving -----------------------------------------------------------------------

def expire(conn: sqlite3.Connection, now: dt.datetime | None = None) -> int:
    """Pending proposals older than 14 days become `expired`: the data they were based on is stale."""
    cutoff = _iso(_now(now) - dt.timedelta(days=EXPIRE_DAYS))
    cur = conn.execute("UPDATE proposals SET status='expired', decided_at=? WHERE status='pending' AND created_at<?",
                       (_iso(_now(now)), cutoff))
    conn.execute("UPDATE comments SET reply_status='new' WHERE reply_status='draft' AND comment_id IN "
                 "(SELECT target_id FROM proposals WHERE kind='comment_reply' AND status='expired')")
    conn.commit()
    return cur.rowcount


def edit(conn: sqlite3.Connection, pid: int, value: str) -> dict:
    """Rama changes the proposed value before approving."""
    p = get(conn, pid)
    if not p:
        raise KeyError(pid)
    if p["status"] != "pending":
        raise ActionError("Only a pending proposal can be edited.")
    if p["kind"] not in EDITABLE_KINDS:
        raise ActionError("This kind of proposal cannot be edited.")
    value = check_value(p["kind"], value) if p["kind"] in WRITE_KINDS else value.strip()
    if not value:
        raise ActionError("The proposed value cannot be empty.")
    conn.execute("UPDATE proposals SET proposed_value=? WHERE id=?", (value, pid))
    conn.commit()
    return get(conn, pid)


def image_size(data: bytes) -> tuple[str, int, int]:
    """('png' | 'jpg', width, height) read from the file header; ActionError for anything else."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        w, h = struct.unpack(">II", data[16:24])
        return "png", w, h
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
                i += 1 if marker == 0xFF else 2
                continue
            length = struct.unpack(">H", data[i + 2:i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return "jpg", w, h
            i += 2 + length
    raise ActionError("The thumbnail must be a JPG or PNG image.")


def set_asset(conn: sqlite3.Connection, pid: int, data_base64: str) -> dict:
    """Store the thumbnail image Rama made for a thumbnail proposal (BLUEPRINT 9.3)."""
    p = get(conn, pid)
    if not p:
        raise KeyError(pid)
    if p["kind"] != "thumbnail" or p["status"] not in ("pending", "failed"):
        raise ActionError("An image can only be added to a pending thumbnail proposal.")
    try:
        data = base64.b64decode(data_base64, validate=True)
    except ValueError:
        raise ActionError("The image could not be read.") from None
    if len(data) > THUMBNAIL_MAX_BYTES:
        raise ActionError("The thumbnail must be 2 MB or smaller.")
    ext, w, h = image_size(data)
    if w < 640 or abs(w / max(h, 1) - 16 / 9) > 0.05:
        raise ActionError(f"The image is {w}x{h}. Use a 16:9 image at least 640 wide (1280x720 is best).")
    path = paths.thumbnails_dir() / f"proposal-{pid}.{ext}"
    for old in paths.thumbnails_dir().glob(f"proposal-{pid}.*"):
        old.unlink()
    path.write_bytes(data)
    conn.execute("UPDATE proposals SET asset_path=? WHERE id=?", (str(path), pid))
    conn.commit()
    return get(conn, pid)


# ---- decide, execute, revert ----------------------------------------------------------------

def _log_action(conn: sqlite3.Connection, p: dict, action: str, res: ApplyResult, via: str,
                now: dt.datetime) -> None:
    conn.execute(
        "INSERT INTO action_log (created_at, proposal_id, platform, post_id, action, before_value, after_value, "
        "approved_via, ok, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (_iso(now), p["id"], p["platform"], p["post_id"], action, res.before, res.after, via, int(res.ok),
         None if res.ok else res.message[:500]))


def _sync_post(conn: sqlite3.Connection, p: dict, value: str | None) -> None:
    """Keep the local copy of the post in step with what is now on the platform."""
    key = (p["platform"], p["post_id"])
    if p["kind"] in ("title", "tags"):
        conn.execute(f"UPDATE posts SET {p['kind']}=? WHERE platform=? AND post_id=?", (value, *key))
    elif p["kind"] == "description":
        row = conn.execute("SELECT description FROM posts WHERE platform=? AND post_id=?", key).fetchone()
        rest = (row["description"] or "").split("\n\n", 1) if row else [""]
        conn.execute("UPDATE posts SET description=? WHERE platform=? AND post_id=?",
                     ((value or "") + ("\n\n" + rest[1] if len(rest) > 1 else ""), *key))


def _run(executor: Executor, fn: str, arg: dict) -> ApplyResult:
    try:
        return getattr(executor, fn)(arg)
    except ActionError as e:
        return ApplyResult(False, None, None, str(e))
    except Exception as e:  # store the reason so Rama sees it
        log.exception("Executor %s failed", fn)
        return ApplyResult(False, None, None, f"Unexpected error: {e}"[:500])


def decide(conn: sqlite3.Connection, pid: int, approve: bool, executor: Executor | None = None,
           via: str = "web", now: dt.datetime | None = None) -> dict:
    """Reject, approve a manual note, or approve and apply a change.

    Raises ActionError (status unchanged) when the change cannot be applied yet."""
    from analyst import outcomes
    from analyst.cloud import home

    now = _now(now)
    p = get(conn, pid)
    if not p:
        raise KeyError(pid)
    home.ensure_here(conn, now)  # only the home computer changes accounts (BLUEPRINT 25.3)
    if p["status"] == "pending" and p["created_at"] < _iso(now - dt.timedelta(days=EXPIRE_DAYS)):
        expire(conn, now)
        return get(conn, pid)
    if not (p["status"] == "pending" or (approve and p["status"] in RETRYABLE and applicable(p))):
        return p
    if not approve:
        conn.execute("UPDATE proposals SET status='rejected', decided_at=?, approved_via=? WHERE id=?",
                     (_iso(now), via, pid))
        if p["kind"] == "comment_reply":
            conn.execute("UPDATE comments SET reply_status='ignored' WHERE platform=? AND comment_id=?",
                         (p["platform"], p["target_id"]))
        conn.commit()
        return get(conn, pid)
    if not applicable(p):
        conn.execute("UPDATE proposals SET status='approved', decided_at=?, approved_via=?, result=? WHERE id=?",
                     (_iso(now), via, "Noted. This change is done manually.", pid))
        conn.commit()
        return get(conn, pid)

    if _campaign(conn, p["platform"], p["post_id"]):
        conn.execute("UPDATE proposals SET status='failed', decided_at=?, result=? WHERE id=?",
                     (_iso(now), "Blocked: this post is part of a Whop campaign and is never changed.", pid))
        conn.commit()
        return get(conn, pid)
    if p["kind"] in OUTCOME_KINDS and (since := _active_change(conn, p["platform"], p["post_id"], now, pid)):
        until = (dt.datetime.fromisoformat(since) + dt.timedelta(days=COOLDOWN_DAYS)).date().isoformat()
        raise ActionError(f"Another change to this video was applied on {since[:10]}. Wait until {until} "
                          "so its effect can be measured.")
    if p["kind"] == "thumbnail" and not p.get("asset_path"):
        raise ActionError("Upload the new thumbnail image on the Proposals page first.")

    executor = executor or _executor(p["platform"])
    res = _run(executor, "apply", p)
    _log_action(conn, p, ACTION_NAMES[p["kind"]], res, via, now)
    if res.ok:
        conn.execute("UPDATE proposals SET status='executed', decided_at=?, executed_at=?, reverted_at=NULL, "
                     "approved_via=?, result=? WHERE id=?", (_iso(now), _iso(now), via, res.message, pid))
        _sync_post(conn, p, res.after)
        if p["kind"] == "comment_reply":
            conn.execute("UPDATE comments SET reply_status='replied' WHERE platform=? AND comment_id=?",
                         (p["platform"], p["target_id"]))
        if p["kind"] in OUTCOME_KINDS:
            outcomes.record_baseline(conn, pid, now)
    else:
        conn.execute("UPDATE proposals SET status='failed', decided_at=?, approved_via=?, result=? WHERE id=?",
                     (_iso(now), via, res.message, pid))
    conn.commit()
    return get(conn, pid)


def revert(conn: sqlite3.Connection, pid: int, executor: Executor | None = None, via: str = "web",
           now: dt.datetime | None = None) -> dict:
    """Undo an executed change with the before value from action_log. Raises ActionError when it cannot."""
    from analyst.cloud import home

    now = _now(now)
    p = get(conn, pid)
    if not p:
        raise KeyError(pid)
    home.ensure_here(conn, now)  # only the home computer changes accounts (BLUEPRINT 25.3)
    if not p["revertible"]:
        raise ActionError("Only an executed title, description, tags, thumbnail, or playlist change can be reverted.")
    action = conn.execute(
        "SELECT * FROM action_log WHERE proposal_id=? AND ok=1 AND action<>'revert' ORDER BY id DESC LIMIT 1",
        (pid,)).fetchone()
    if not action:
        raise ActionError("No record of this change was found, so it cannot be reverted.")
    executor = executor or _executor(p["platform"])
    res = _run(executor, "revert", dict(action))
    _log_action(conn, p, "revert", res, via, now)
    if res.ok:
        conn.execute("UPDATE proposals SET status='reverted', reverted_at=?, result=? WHERE id=?",
                     (_iso(now), res.message, pid))
        _sync_post(conn, p, res.after)
    conn.commit()
    if not res.ok:
        raise ActionError(res.message)
    return get(conn, pid)


def history(conn: sqlite3.Connection, pid: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT created_at, action, before_value, after_value, approved_via, ok, error FROM action_log "
        "WHERE proposal_id=? ORDER BY id", (pid,))]
