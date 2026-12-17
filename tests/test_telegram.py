import asyncio
import datetime as dt

import pytest

from analyst import db, jobs, sample, telegram_bot


class Recorder(telegram_bot.Bot):
    def __init__(self, owner):
        super().__init__("TOKEN", owner)
        self.sent = []

    async def call(self, client, method, **payload):
        self.sent.append((method, payload))
        return True


@pytest.fixture(autouse=True)
def sample_db(tmp_path, monkeypatch):
    path = tmp_path / "bot.db"
    sample.generate(db.connect(path), today=dt.date.today())
    monkeypatch.setattr(jobs, "DB_PATH", str(path))
    return path


def msg(chat, text):
    return {"update_id": 1, "message": {"chat": {"id": chat}, "text": text}}


def test_stranger_only_gets_chat_id():
    bot = Recorder("111")
    asyncio.run(bot.handle(None, msg(999, "/summary")))
    _method, payload = bot.sent[-1]
    assert payload["chat_id"] == "999" and "999" in payload["text"]
    assert "Views" not in payload["text"]


def test_owner_gets_summary():
    bot = Recorder("111")
    asyncio.run(bot.handle(None, msg(111, "/summary")))
    texts = " ".join(p["text"] for m, p in bot.sent if m == "sendMessage")
    assert "YOUTUBE" in texts and "Monetization" in texts


def test_pending_proposals_have_buttons():
    bot = Recorder("111")
    asyncio.run(bot.handle(None, msg(111, "/proposals")))
    buttons = [p for m, p in bot.sent if m == "sendMessage" and p.get("reply_markup")]
    assert len(buttons) == 2


def test_callback_rejects_proposal(sample_db):
    bot = Recorder("111")
    pid = db.connect(sample_db).execute("SELECT id FROM proposals WHERE kind='note'").fetchone()["id"]
    cb = {"update_id": 2, "callback_query": {"id": "q", "data": f"no:{pid}",
                                             "message": {"chat": {"id": 111}, "message_id": 5}}}
    asyncio.run(bot.handle(None, cb))
    edited = next(p for m, p in bot.sent if m == "editMessageText")
    assert "rejected" in edited["text"]


def test_callback_from_stranger_ignored(sample_db):
    bot = Recorder("111")
    cb = {"update_id": 2, "callback_query": {"id": "q", "data": "ok:1", "message": {"chat": {"id": 5}, "message_id": 5}}}
    asyncio.run(bot.handle(None, cb))
    assert bot.sent == []
    assert db.connect(sample_db).execute("SELECT status FROM proposals WHERE id=1").fetchone()["status"] == "pending"
