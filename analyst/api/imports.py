"""TikTok CSV import: preview, then save with the mapping Rama checked (BLUEPRINT section 19.4)."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from analyst import imports
from analyst.api.deps import Conn, auth

router = APIRouter(prefix="/api/imports", dependencies=auth)
MAX_CHARS = 5_000_000


class Upload(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=MAX_CHARS)


@router.post("/tiktok-csv")
def preview(body: Upload, c: Conn):
    """The UI reads the file and sends its text (no multipart upload, so no extra dependency)."""
    if not body.filename.lower().endswith((".csv", ".tsv", ".txt")):
        raise HTTPException(400, "Choose a .csv file. In Excel or Numbers, export the TikTok file as CSV first.")
    try:
        return imports.preview(c, body.filename, body.content, dt.date.today())
    except imports.ImportErrorMessage as e:
        raise HTTPException(400, str(e)) from None


class Commit(BaseModel):
    mapping: dict[str, str | None]


@router.post("/{import_id}/commit")
def commit(import_id: int, body: Commit, c: Conn):
    try:
        return imports.commit(c, import_id, body.mapping, dt.date.today())
    except imports.ImportErrorMessage as e:
        raise HTTPException(400, str(e)) from None


@router.post("/{import_id}/cancel")
def cancel(import_id: int, c: Conn):
    imports.cancel(c, import_id)
    return {"ok": True}
