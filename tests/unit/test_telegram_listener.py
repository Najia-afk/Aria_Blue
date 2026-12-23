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


def test_what_the_engine_wrote_is_read_again_and_a_reset_that_could_not_be_saved_stands(monkeypatch, tmp_path):
    path = tmp_path / "memory" / "telegram_sessions.json"
    monkeypatch.setattr(startup, "_TG_SESSIONS_FILE", path)
    monkeypatch.setattr(startup, "_tg_unsaved", False)
    in_memory = {"7": "old"}
    startup._tg_refresh(in_memory)  # no file: nothing is forgotten
    assert in_memory == {"7": "old"}
    path.parent.mkdir()
    path.write_text(json.dumps({"7": "of the letter"}))
    startup._tg_refresh(in_memory)
    assert in_memory == {"7": "of the letter"}

    in_memory.clear()  # /reset, on a disk that takes nothing
    monkeypatch.setattr(startup.os, "replace", lambda *_: (_ for _ in ()).throw(OSError("full")))
    startup._tg_save_sessions(in_memory)
    startup._tg_refresh(in_memory)
    assert in_memory == {}
