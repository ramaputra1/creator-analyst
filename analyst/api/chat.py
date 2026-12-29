"""Questions to the AI analyst."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from analyst import chat, settings
from analyst.ai import registry
from analyst.api.deps import Conn, auth

router = APIRouter(prefix="/api", dependencies=auth)


@router.get("/chat")
def chat_history(c: Conn):
    return chat.history(c, 100)


class Question(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


@router.post("/chat")
def ask(body: Question, c: Conn):
    if not registry.available(c):
        raise HTTPException(503, registry.not_ready_message(c))
    config = settings.all(c)
    note = chat.refresh_if_stale(c, config)  # new uploads and live counts before the answer
    try:
        msg = chat.answer(c, config, body.message, "web", refresh_note=note)
    except registry.AIError as e:
        raise HTTPException(502, str(e)) from None
    return {"answer": msg["content"], "message": msg}
