"""Calls to the API from outside the API client carry its key: without it every one was refused with 401."""
import asyncio
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def startup(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("aria_startup_under_test", ROOT / "aria_mind/startup.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setenv("ARIA_API_KEY", "the-key")
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "_TG_SESSIONS_FILE", tmp_path / "sessions.json")
    return module


def _ask(startup, answers, sessions):
    seen = []

    def handle(request):
        seen.append(request)
        status, body = answers.pop(0)
        return httpx.Response(status, json=body)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await startup._tg_ask("7", "hello", sessions, "http://api", client)

    return asyncio.run(run()), seen


def test_a_telegram_message_reaches_the_api_with_its_key(startup):
    sessions = {}
    reply, seen = _ask(startup, [(201, {"id": "one"}), (200, {"content": "Hi."})], sessions)
    assert reply == "Hi." and sessions == {"7": "one"}
    assert [request.headers["X-API-Key"] for request in seen] == ["the-key"] * 2


def test_an_archived_telegram_session_is_replaced(startup):
    sessions = {"7": "archived"}
    reply, seen = _ask(startup, [(404, {}), (201, {"id": "new"}), (200, {"content": "Hi."})], sessions)
    assert reply == "Hi." and sessions == {"7": "new"} and len(seen) == 3


def test_the_telegram_token_never_travels_with_the_key(startup):
    source = (ROOT / "aria_mind/startup.py").read_text(encoding="utf-8")
    for call in source.split("await client.post(")[1:]:
        head = call[:call.index(")\n")]
        assert ("tg_base" in head) != ("_tg_api_headers()" in head)


def test_the_bot_answers_nobody_when_its_owner_is_not_named(startup, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.delenv("TELEGRAM_ALLOWED_USER_ID", raising=False)
    monkeypatch.setattr(startup, "_httpx", SimpleNamespace())  # any use of it would fail
    asyncio.run(startup.telegram_poll_loop())


def test_an_activity_of_a_skill_is_sent_with_the_key(monkeypatch):
    from aria_skills import base

    made = {}

    class Client:
        def __init__(self, **kwargs):
            made.update(kwargs)

        async def post(self, path, json):
            made["path"] = path
            return SimpleNamespace(status_code=201)

    monkeypatch.setenv("ARIA_API_KEY", "the-key")
    monkeypatch.setattr(base, "_activity_client", None)
    monkeypatch.setattr(httpx, "AsyncClient", Client)
    asyncio.run(base._post_activity("a", "s", {}, True))
    assert made["headers"] == {"X-API-Key": "the-key"} and made["path"] == "/activities"
    monkeypatch.setattr(base, "_activity_client", None)


def test_both_filters_of_the_knowledge_entities_are_sent():
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    seen = []

    def handle(request):
        seen.append(dict(request.url.params))
        return httpx.Response(200, json={"entities": []})

    async def run():
        client = AriaAPIClient(SkillConfig(name="api_client", config={"max_retries": 1}))
        client._client = httpx.AsyncClient(transport=httpx.MockTransport(handle), base_url="http://api")
        return await client.get_entities(limit=5, entity_type="person", relation_type="knows")

    assert asyncio.run(run()).success
    assert seen == [{"limit": "5", "type": "person", "relation_type": "knows"}]
