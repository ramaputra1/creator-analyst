"""Questions to the AI analyst."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from analyst import ai, chat, settings
from analyst.api.deps import Conn, auth

router = APIRouter(prefix="/api", dependencies=auth)


@router.get("/chat")
def chat_history(c: Conn):
    return chat.history(c, 100)


class Question(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


@router.post("/chat")
def ask(body: Question, c: Conn):
    if not ai.available():
        raise HTTPException(503, "No Claude API key is set.")
    return {"answer": chat.answer(c, settings.all(c), body.message, "web")}
