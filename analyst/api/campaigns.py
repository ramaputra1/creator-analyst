"""Whop Content Rewards campaigns and the clips linked to them."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from analyst import db
from analyst.api.deps import Conn, auth

router = APIRouter(prefix="/api", dependencies=auth)


@router.get("/campaigns")
def campaigns(c: Conn):
    return [dict(r) for r in c.execute("SELECT * FROM campaigns ORDER BY campaign_id")]


class Campaign(BaseModel):
    campaign_id: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=200)
    platforms: str = ""
    cpm_usd: float = Field(gt=0)
    max_payout_usd: float | None = None
    window_days: int = 30
    notes: str | None = None


@router.post("/campaigns")
def save_campaign(body: Campaign, c: Conn):
    db.upsert(c, "campaigns", body.model_dump())
    c.commit()
    return {"ok": True}


@router.delete("/campaigns/{cid}")
def delete_campaign(cid: str, c: Conn):
    c.execute("UPDATE posts SET campaign_id=NULL WHERE campaign_id=?", (cid,))
    c.execute("DELETE FROM campaigns WHERE campaign_id=?", (cid,))
    c.commit()
    return {"ok": True}


class Link(BaseModel):
    platform: str
    post_id: str
    campaign_id: str | None = None  # None = unlink from the campaign


@router.post("/campaigns/link")
def link_clip(body: Link, c: Conn):
    cur = c.execute("UPDATE posts SET campaign_id=? WHERE platform=? AND post_id=?",
                    (body.campaign_id, body.platform, body.post_id))
    c.commit()
    if not cur.rowcount:
        raise HTTPException(404, "Clip is not in the database yet.")
    return {"ok": True}
