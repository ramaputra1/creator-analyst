"""Change proposals, comment reply drafts, and outcomes.

Approving a proposal (proposals.decide) or reverting one (proposals.revert) is the only way an account
gets changed (AGENTS.md hard rule 1).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from analyst import comments, outcomes, paths, proposals, settings
from analyst.actions.base import ActionError
from analyst.ai import registry
from analyst.api.deps import Conn, auth

router = APIRouter(prefix="/api", dependencies=auth)


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except KeyError:
        raise HTTPException(404, "Proposal not found.") from None
    except ActionError as e:
        raise HTTPException(400, str(e)) from None


@router.get("/proposals")
def list_proposals(c: Conn):
    proposals.expire(c)
    ids = [r["id"] for r in c.execute("SELECT id FROM proposals ORDER BY id DESC LIMIT 200")]
    return [proposals.get(c, i) for i in ids]


class Decision(BaseModel):
    approve: bool


@router.post("/proposals/{pid}")
def decide(pid: int, body: Decision, c: Conn):
    return _call(proposals.decide, c, pid, body.approve, via="web")


class Edit(BaseModel):
    proposed_value: str = Field(max_length=10000)


@router.patch("/proposals/{pid}")
def edit(pid: int, body: Edit, c: Conn):
    return _call(proposals.edit, c, pid, body.proposed_value)


@router.post("/proposals/{pid}/revert")
def revert(pid: int, c: Conn):
    return _call(proposals.revert, c, pid, via="web")


@router.get("/proposals/{pid}/history")
def history(pid: int, c: Conn):
    return proposals.history(c, pid)


class Asset(BaseModel):
    # The image as base64 in JSON, like the CSV import: no multipart parser dependency needed.
    data_base64: str = Field(max_length=3 * 1024 * 1024)


@router.post("/proposals/{pid}/asset")
def upload_asset(pid: int, body: Asset, c: Conn):
    return _call(proposals.set_asset, c, pid, body.data_base64)


@router.get("/proposals/{pid}/asset")
def get_asset(pid: int, c: Conn):
    p = proposals.get(c, pid)
    path = Path(p["asset_path"]) if p and p.get("asset_path") else None
    # Only serve files from the thumbnails folder.
    if not path or not path.is_file() or path.resolve().parent != paths.thumbnails_dir().resolve():
        raise HTTPException(404, "No image uploaded for this proposal.")
    return FileResponse(path)


@router.get("/comments")
def list_comments(c: Conn):
    return {"new": comments.list_new(c), "counts": comments.counts(c)}


@router.post("/comments/draft")
def draft_comment_replies(c: Conn):
    try:
        ids, cost = comments.draft_replies(c, settings.all(c))
    except registry.AIError as e:  # not set up, over budget, or a bad answer
        raise HTTPException(400, str(e)) from None
    except Exception as e:  # noqa: BLE001 - SDK errors (bad key, unknown model) are shown to Rama
        raise HTTPException(502, f"AI error: {e}") from None
    return {"created": len(ids), "cost_usd": cost}


@router.get("/outcomes")
def list_outcomes(c: Conn):
    return {"outcomes": outcomes.list_all(c), "note": outcomes.NOTE,
            "rules": settings.get(c, "outcomes"), "today": dt.date.today().isoformat()}
