"""TikTok Studio CSV import (BLUEPRINT section 19.4, path 1): preview, flexible column mapping, save.

TikTok's export format changes, so columns are mapped by name with a guess Rama can correct."""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import sqlite3
import threading
import time

from analyst import accounts, db

PLATFORM = "tiktok"
FIELDS = ("post_id", "url", "title", "published_at", "views", "likes", "comments", "shares", "saves", "date")
NUMBERS = ("views", "likes", "comments", "shares", "saves")
MAX_ROWS = 5000
PENDING_SECONDS = 30 * 60

# Column-name hints, checked in order (lowercase "contains").
HINTS: dict[str, tuple[str, ...]] = {
    "post_id": ("video id", "post id", "item id"),
    "url": ("video link", "link", "url"),
    "title": ("video title", "title", "description", "caption"),
    "published_at": ("post time", "posted", "publish", "create time", "created"),
    "views": ("video views", "views", "plays"),
    "likes": ("likes",),
    "comments": ("comments",),
    "shares": ("shares",),
    "saves": ("saves", "favorites", "favourites", "add to favorites"),
    "date": ("date",),
}
DATE_FORMATS = ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d", "%m/%d/%Y", "%m/%d/%Y %H:%M",
                "%d %b %Y", "%b %d, %Y", "%B %d, %Y")
VIDEO_ID = re.compile(r"/video/(\d+)")


class ImportErrorMessage(ValueError):
    """A message that can be shown to Rama as is."""


_pending: dict[int, tuple[float, list[str], list[dict]]] = {}
_lock = threading.Lock()


def read_csv(content: str) -> tuple[list[str], list[dict]]:
    text = content.lstrip("﻿")
    if not text.strip():
        raise ImportErrorMessage("The file is empty.")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    headers = [h.strip() for h in (reader.fieldnames or []) if h]
    if not headers:
        raise ImportErrorMessage("No column names found in the first line.")
    rows = []
    for i, row in enumerate(reader):
        if i >= MAX_ROWS:
            break
        rows.append({(k or "").strip(): (v or "").strip() for k, v in row.items() if k})
    return headers, rows


def guess_mapping(headers: list[str]) -> dict[str, str | None]:
    mapping: dict[str, str | None] = {}
    used: set[str] = set()
    for fld, hints in HINTS.items():
        mapping[fld] = None
        for hint in hints:
            match = next((h for h in headers if h not in used and
                          (h.lower() == hint if fld == "date" else hint in h.lower())), None)
            if match:
                mapping[fld] = match
                used.add(match)
                break
    return mapping


def number(value: str) -> int | None:
    """'1,234' -> 1234, '1.2K' -> 1200, '3M' -> 3000000, '' or '-' -> None."""
    v = value.replace(",", "").replace(" ", "").strip()
    if not v or v in {"-", "--"}:
        return None
    scale = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}.get(v[-1].lower(), 1)
    if scale > 1:
        v = v[:-1]
    try:
        return round(float(v) * scale)
    except ValueError:
        return None


def date(value: str) -> str | None:
    v = value.strip()
    if not v:
        return None
    if re.fullmatch(r"\d{10}", v):  # unix seconds
        return dt.datetime.fromtimestamp(int(v), dt.UTC).isoformat(timespec="seconds")
    try:
        return dt.datetime.fromisoformat(v).isoformat(timespec="seconds")
    except ValueError:
        pass
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(v, fmt).isoformat(timespec="seconds")
        except ValueError:
            continue
    return None


def convert(row: dict, mapping: dict, today: dt.date) -> dict:
    """One CSV row -> {post_id, title, ..., error}. Needs a video id (or link) and views."""
    def get(field: str) -> str:
        return row.get(mapping.get(field) or "", "")

    url = get("url")
    post_id = get("post_id") or (m.group(1) if (m := VIDEO_ID.search(url)) else "")
    out = {"post_id": post_id, "url": url or (f"https://www.tiktok.com/video/{post_id}" if post_id else None),
           "title": get("title")[:150] or None, "published_at": date(get("published_at")),
           "date": (date(get("date")) or today.isoformat())[:10]}
    for f in NUMBERS:
        out[f] = number(get(f))
    if not post_id:
        out["error"] = "no video id or link"
    elif out["views"] is None:
        out["error"] = "no views"
    return out


def preview(conn: sqlite3.Connection, filename: str, content: str, today: dt.date) -> dict:
    headers, rows = read_csv(content)
    mapping = guess_mapping(headers)
    cur = conn.execute("INSERT INTO imports (created_at, platform, filename, rows, status, mapping) "
                       "VALUES (?, ?, ?, ?, 'preview', ?)", (db.now(), PLATFORM, filename[:200], len(rows),
                                                              json.dumps(mapping)))
    conn.commit()
    with _lock:
        now = time.monotonic()
        for k in [k for k, (t, _, _) in _pending.items() if now - t > PENDING_SECONDS]:
            del _pending[k]
        _pending[cur.lastrowid] = (now, headers, rows)
    return {"id": cur.lastrowid, "filename": filename, "headers": headers, "mapping": mapping, "fields": FIELDS,
            "total": len(rows), "sample": [convert(r, mapping, today) for r in rows[:10]]}


def commit(conn: sqlite3.Connection, import_id: int, mapping: dict, today: dt.date) -> dict:
    with _lock:
        pending = _pending.pop(import_id, None)
    if pending is None:
        raise ImportErrorMessage("This preview has expired. Choose the file again.")
    _, headers, rows = pending
    unknown = {v for v in mapping.values() if v} - set(headers)
    if unknown or set(mapping) - set(FIELDS):
        raise ImportErrorMessage("The column mapping does not match the file.")
    if not (mapping.get("post_id") or mapping.get("url")) or not mapping.get("views"):
        raise ImportErrorMessage("Map at least the views column and the video id or link column.")
    account = accounts.get(conn, PLATFORM).get("account_id") or PLATFORM
    saved, skipped = 0, 0
    for row in rows:
        r = convert(row, mapping, today)
        if r.get("error"):
            skipped += 1
            continue
        post = {"platform": PLATFORM, "post_id": r["post_id"], "account": account, "format": "short", "url": r["url"]}
        if r["title"]:
            post["title"] = r["title"]
        if r["published_at"]:
            post["published_at"] = r["published_at"]
        if not conn.execute("SELECT 1 FROM posts WHERE platform=? AND post_id=?", (PLATFORM, r["post_id"])).fetchone():
            post.setdefault("title", f"TikTok video {r['post_id']}")
        db.upsert_post(conn, post)
        db.upsert(conn, "post_snapshots", {"platform": PLATFORM, "post_id": r["post_id"], "date": r["date"],
                                           **{f: r[f] for f in NUMBERS}})
        saved += 1
    conn.execute("UPDATE imports SET status='saved', rows=?, mapping=? WHERE id=?",
                 (saved, json.dumps(mapping), import_id))
    conn.commit()
    return {"saved": saved, "skipped": skipped}


def cancel(conn: sqlite3.Connection, import_id: int) -> None:
    with _lock:
        _pending.pop(import_id, None)
    conn.execute("UPDATE imports SET status='cancelled' WHERE id=? AND status='preview'", (import_id,))
    conn.commit()
