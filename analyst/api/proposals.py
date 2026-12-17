"""Change proposals. Approving one is the only way an account gets changed (proposals.decide)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from analyst import proposals
from analyst.api.deps import Conn, auth

router = APIRouter(prefix="/api", dependencies=auth)


@router.get("/proposals")
def list_proposals(c: Conn):
    ids = [r["id"] for r in c.execute("SELECT id FROM proposals ORDER BY id DESC LIMIT 100")]
    return [proposals.get(c, i) | {"executable": proposals.applicable(proposals.get(c, i))} for i in ids]


class Decision(BaseModel):
    approve: bool


@router.post("/proposals/{pid}")
def decide(pid: int, body: Decision, c: Conn):
    try:
        return proposals.decide(c, pid, body.approve)
    except KeyError:
        raise HTTPException(404, "Proposal not found.") from None
