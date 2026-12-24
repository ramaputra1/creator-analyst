"""What cloud history uploads, and nothing else (BLUEPRINT 24.4, AGENTS.md hard rule 15).

snapshot.json.gz      the JSON the app's own pages show, made by the same functions as the local API
history-YYYY.json.gz  every row of one year from five tables, with a fixed column list

Never exported: settings, secrets, the accounts table, local file paths, the comment inbox, AI usage,
logs, backups. check_no_secrets() runs before every upload.
"""

from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from analyst import __version__, secrets

FORMAT = 1
SNAPSHOT = "snapshot.json.gz"
HISTORY_PREFIX = "history-"
MIME = "application/gzip"
DAILY_DAYS = 90  # the Overview page asks for /daily?days=90

# table -> (column that gives the year, exported columns). Table and column names are fixed here,
# never taken from input.
HISTORY_COLUMNS: dict[str, tuple[str, tuple[str, ...]]] = {
    "reports": ("created_at", ("id", "created_at", "period_end", "provider", "model", "cost_usd", "markdown")),
    "proposals": ("created_at", (
        "id", "created_at", "platform", "post_id", "target_id", "kind", "current_value", "proposed_value",
        "reason", "metric_focus", "expected_effect", "status", "decided_at", "approved_via", "executed_at",
        "reverted_at", "result")),
    "action_log": ("created_at", (
        "id", "created_at", "proposal_id", "platform", "post_id", "action", "before_value", "after_value",
        "approved_via", "ok", "error")),
    "proposal_outcomes": ("applied_at", (
        "proposal_id", "applied_at", "baseline", "check_7", "check_14", "verdict", "verdict_note", "updated_at")),
    "chat_messages": ("created_at", ("id", "created_at", "source", "role", "content", "cost_usd")),
}


class SecretInExport(RuntimeError):
    """A stored secret value was found in a file about to be uploaded. Nothing is uploaded."""


@dataclass(frozen=True)
class Upload:
    name: str
    digest: str  # SHA-256 of the content without synced_at: unchanged content is not uploaded again
    data: bytes  # the JSON that is uploaded (gzip-compressed by gz())

    def gz(self) -> bytes:
        return gzip.compress(self.data, mtime=0)


def canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def clean_proposal(p: dict) -> dict:
    """A proposal as the page may see it: the local image path becomes has_asset."""
    p = dict(p)
    p["has_asset"] = bool(p.pop("asset_path", None))
    return p


def views(conn: sqlite3.Connection) -> dict[str, Any]:
    """Local API path -> the same JSON the app's pages get. The web page reads these as is."""
    from analyst.api import chat as chat_api
    from analyst.api import data as data_api
    from analyst.api import proposals as proposals_api
    from analyst.api import reports as reports_api

    plist = [clean_proposal(p) for p in proposals_api.list_proposals(conn)]
    out: dict[str, Any] = {
        "/summary": data_api.summary(conn),
        f"/daily?days={DAILY_DAYS}": data_api.daily(conn, DAILY_DAYS),
        "/posts": data_api.posts(conn),
        "/reports": reports_api.reports(conn),
        "/proposals": plist,
        "/outcomes": proposals_api.list_outcomes(conn),
        "/chat": chat_api.chat_history(conn),
    }
    acted = {r[0] for r in conn.execute("SELECT DISTINCT proposal_id FROM action_log WHERE proposal_id IS NOT NULL")}
    for p in plist:
        if p["id"] in acted:
            out[f"/proposals/{p['id']}/history"] = proposals_api.history(p["id"], conn)
    return out


def snapshot(conn: sqlite3.Connection, account: str | None, notes: dict, now: dt.datetime) -> Upload:
    body = {"format": FORMAT, "app_version": __version__, "account": account, "views": views(conn),
            "decision_notes": notes}
    digest = sha256(canonical(body))
    return Upload(SNAPSHOT, digest, canonical({**body, "synced_at": now.isoformat(timespec="seconds")}))


def history(conn: sqlite3.Connection) -> list[Upload]:
    years: dict[str, dict[str, list[dict]]] = {}
    for table, (year_column, columns) in HISTORY_COLUMNS.items():
        for row in conn.execute(f"SELECT {', '.join(columns)} FROM {table} ORDER BY rowid"):
            d = dict(row)
            year = str(d.get(year_column) or "")[:4]
            if len(year) == 4 and year.isdigit():
                years.setdefault(year, {t: [] for t in HISTORY_COLUMNS})[table].append(d)
    out = []
    for year, tables in sorted(years.items()):
        data = canonical({"format": FORMAT, "year": int(year), "tables": tables})
        out.append(Upload(f"{HISTORY_PREFIX}{year}.json.gz", sha256(data), data))
    return out


def build(conn: sqlite3.Connection, account: str | None, notes: dict, now: dt.datetime) -> list[Upload]:
    return [snapshot(conn, account, notes, now), *history(conn)]


def secret_values() -> list[str]:
    """Every stored secret, to check exports against. Never logged or returned."""
    values = []
    for name in secrets.NAMES:
        value = secrets.get_secret(name)
        if value and len(value) >= 8:
            values.append(value)
    return values


def check_no_secrets(data: bytes, values: Iterable[str]) -> None:
    text = data.decode("utf-8")
    for value in values:
        if value in text or json.dumps(value)[1:-1] in text:
            raise SecretInExport("A stored key or token was found in the cloud history files, so nothing "
                                 "was uploaded. Please report this.")
