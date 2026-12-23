"""What a newcomer meets first: a chat that is Aria's, a connection that outlives a slow answer, and personas."""
import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]


def test_the_web_server_waits_longer_for_a_ping_than_a_turn_takes():
    """uvicorn stops reading while a message waits, and a turn reads nothing: its default of 20 s ended each turn over 40 s."""
    start = (ROOT / "src/api/entrypoint.sh").read_text(encoding="utf-8")
    assert int(re.search(r"^\s+--ws-ping-timeout (\d+)", start, re.M).group(1)) >= 1800


def test_the_page_opens_a_chat_for_aria_and_is_silent_while_she_answers():
    page = (ROOT / "src/web/templates/engine_chat.html").read_text(encoding="utf-8")
    assert "getElementById('agentSelector').value || 'aria'" in page
    assert "ws.readyState !== WebSocket.OPEN || isStreaming) return;" in page


def test_only_an_empty_table_gets_the_personas(monkeypatch):
    from routers import engine_focus

    async def seed(_db):
        return {"inserted": 8}

    monkeypatch.setattr(engine_focus, "seed_focus_profiles", seed)
    monkeypatch.setattr(engine_focus, "select", lambda *_: None)
    monkeypatch.setattr(engine_focus, "func", SimpleNamespace(count=lambda *_: None))

    class Db:
        def __init__(self, held):
            self.held = held

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def execute(self, _statement):
            return SimpleNamespace(scalar=lambda: self.held)

    assert asyncio.run(engine_focus.seed_when_empty(lambda: Db(0))) == 8
    assert asyncio.run(engine_focus.seed_when_empty(lambda: Db(3))) == 0
