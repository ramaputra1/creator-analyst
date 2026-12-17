"""Weekly reports."""

from __future__ import annotations

from fastapi import APIRouter

from analyst.api.deps import Conn, auth

router = APIRouter(prefix="/api", dependencies=auth)


@router.get("/reports")
def reports(c: Conn):
    return [dict(r) for r in c.execute(
        "SELECT id, created_at, period_end, cost_usd, markdown FROM reports ORDER BY id DESC LIMIT 52")]
