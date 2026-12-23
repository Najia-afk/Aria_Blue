"""The Telegram listener of the brain: whose chat it is, and where it remembers it."""
import asyncio
import json
import logging

import pytest

startup = pytest.importorskip("aria_mind.startup")


class NoNetwork:
    def __getattr__(self, name):
        raise AssertionError("the listener went to the network")


def test_the_number_of_the_bot_is_refused_as_the_owner(monkeypatch, caplog):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:secret-part")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "123")
    monkeypatch.delenv("TELEGRAM_ALLOWED_USER_ID", raising=False)
    monkeypatch.setattr(startup, "_httpx", NoNetwork())
    with caplog.at_level(logging.ERROR):
        asyncio.run(startup.telegram_poll_loop())
    assert "number of the bot itself" in caplog.text and "secret-part" not in caplog.text


def test_the_session_of_a_chat_is_marked_and_remembered(monkeypatch, tmp_path):
    sent = []

    class Client:
        async def post(self, url, **kwargs):
            sent.append(kwargs["json"])
            return type("Answer", (), {"raise_for_status": lambda self: None, "json": lambda self: {"id": "s-1"}})()

    monkeypatch.setattr(startup, "_TG_SESSIONS_FILE", tmp_path / "memory" / "telegram_sessions.json")
    assert asyncio.run(startup._tg_get_or_create_session("7", {}, "http://api", Client())) == "s-1"
    assert sent[0]["metadata"] == {"channel": "telegram"}
    assert startup._tg_load_sessions() == {"7": "s-1"} == json.loads((tmp_path / "memory" / "telegram_sessions.json").read_text())
