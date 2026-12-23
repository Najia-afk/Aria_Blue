"""Aria in a code editor, on the disposable PostgreSQL (scripts/test_real_postgres.sh): the real engine, tables and
MCP client; only the model is a stand-in."""
import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import pytest
from sqlalchemy import func, select

from tests.unit.test_chat_delegation_real_postgres import empty_database  # noqa: F401
from tests.unit.test_orchestration_postgres import SLOW, world  # noqa: F401

KEY = {"Authorization": "Bearer the-key"}


@pytest.fixture
def desk(world, monkeypatch):  # noqa: F811
    import auth
    from routers import editor

    monkeypatch.setattr(auth, "ARIA_API_KEY", "the-key")
    monkeypatch.setattr(editor, "KEEP_ALIVE_SECONDS", 0.05)
    monkeypatch.setenv("ARIA_EDITOR_ACCESS", "true")

    def run(scenario):
        async def with_door(one):
            app = one.http._transport.app
            app.include_router(editor.router)
            await scenario(one, app)
        world.run(with_door)

    return run


async def chat(one, *said, model="aria-private", **more):
    messages = [{"role": role, "content": words} for role, words in said]
    return await one.http.post("/editor/v1/chat/completions", headers=KEY, json={
        "model": model, "messages": messages, "tools": [{"type": "function", "function": {"name": "edit_file"}}], **more})


async def rows(one):
    from db.models import EngineChatMessage, EngineChatSession

    async with one.factory() as db:
        sessions = (await db.execute(select(EngineChatSession).order_by(EngineChatSession.created_at))).scalars().all()
        return sessions, (await db.execute(select(func.count()).select_from(EngineChatMessage))).scalar()


def test_a_chat_is_answered_with_what_was_said_before_and_then_erased(desk):
    async def scenario(one, _):
        assert (await one.http.get("/editor/v1/models", headers=KEY)).json()["data"][1]["id"] == "aria-private"
        assert (await one.http.get("/editor/v1/models")).status_code == 401
        answer = (await chat(one, ("system", "Use edit_file."), ("user", "My name is Blue"), ("assistant", "Hello Blue"), ("user", "Who am I?"))).json()
        assert answer["choices"][0]["message"] == {"role": "assistant", "content": "Understood."}
        read = one.model.words()
        assert "Hello Blue" in read and "asked from a code editor" in read and "Private session" in read and "edit_file" not in read
        sessions, messages = await rows(one)
        assert [(row.status, row.privacy_mode) for row in sessions] == [("ended", "private")] and messages == 0
    desk(scenario)


def test_a_stream_shows_life_then_the_answer_and_a_stop_ends_the_turn(desk):
    async def scenario(one, _):
        waiting = asyncio.create_task(chat(one, ("user", SLOW), stream=True, stream_options={"include_usage": True}))
        await asyncio.sleep(0.4)
        one.model.release.set()
        text = (await waiting).text
        chunks = [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: {")]
        assert ": she is at work" in text and text.endswith("data: [DONE]\n\n") and "usage" in chunks[-1]
        assert "".join(c["choices"][0]["delta"].get("content", "") for c in chunks if c["choices"]) == "Understood."

        one.model.release.clear()
        stopped = asyncio.create_task(chat(one, ("user", SLOW + " again"), stream=True))
        while not one.model.at_once:
            await asyncio.sleep(0.02)
        stopped.cancel()
        for _ in range(100):
            sessions, messages = await rows(one)
            if messages == 0:
                break
            await asyncio.sleep(0.05)
        assert one.model.at_once == 0 and messages == 0 and {row.status for row in sessions} == {"ended"}
    desk(scenario)


def test_a_failure_is_an_error_the_editor_can_show(desk):
    async def scenario(one, _):
        from aria_engine.exceptions import LLMError

        one.model.script["break"] = [LLMError("no model") for _ in range(12)]
        plain, streamed = await chat(one, ("user", "break it")), await chat(one, ("user", "break this"), stream=True)
        assert plain.status_code >= 400 and plain.json()["error"]["message"]
        assert '"error"' in streamed.text and streamed.text.endswith("data: [DONE]\n\n")
        assert (await rows(one))[1] == 0
    desk(scenario)


def test_a_kept_conversation_goes_on_in_one_chat(desk):
    async def scenario(one, _):
        await chat(one, ("user", "One"), model="aria")
        await chat(one, ("user", "One"), ("assistant", "Understood."), ("user", "Two"), model="aria")
        await chat(one, ("user", "Another"), model="aria")
        assert (await chat(one, ("user", "x"), model="gpt")).status_code == 404
        sessions, messages = await rows(one)
        assert [(row.privacy_mode, row.status) for row in sessions] == [("normal", "active")] * 2 and messages == 6
        assert sessions[0].title.startswith("From the editor")
    desk(scenario)


def test_the_tools_through_the_real_mcp_client(desk, monkeypatch):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    from routers import editor, memories

    asked = {}

    async def search(**given):
        asked.update(given)
        return {"memories": [{"content": "We chose PostgreSQL", "category": "decision", "embedding": "x"}]}

    monkeypatch.setattr(memories, "search_memories", search)

    async def lab(code, timeout):
        return {"stdout": f"ran {code} in {timeout}", "exit_code": 0}

    monkeypatch.setattr(editor, "_run_in_lab", lab)

    async def scenario(one, app):
        @asynccontextmanager
        async def connected():
            def client(headers=None, timeout=None, auth=None):
                return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), headers=headers, timeout=timeout)
            async with streamablehttp_client("http://test/editor/mcp", headers=KEY, httpx_client_factory=client) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    yield session

        async with connected() as session:
            async def use(name, **given):
                told = await session.call_tool(name, given)
                return told.isError, told.content[0].text

            offered = {tool.name: tool.annotations.readOnlyHint for tool in (await session.list_tools()).tools}
            assert offered == {"ask_aria": False, "build_in_lab": False, "run_in_lab": False, "search_memory": True, "find_tickets": True, "read_ticket": True, "create_ticket": False}

            wrong, told = await use("search_memory", query="database")
            assert not wrong and "PostgreSQL" in told and "embedding" not in told and asked["scope"].reader == "agent_work"

            wrong, told = await use("create_ticket", title="Look at the parser", criteria=["It reads an empty file"])
            made = json.loads(told)["ticket_id"]
            assert not wrong and made in (await use("find_tickets"))[1]
            assert "It reads an empty file" in (await use("read_ticket", ticket_id=made))[1]
            assert (await use("read_ticket", ticket_id="T-none"))[0] and (await use("create_ticket"))[0]

            assert "ran print(1) in 30" in (await use("run_in_lab", code="print(1)"))[1]
            wrong, told = await use("build_in_lab", task="A parser", code="def parse(): ...", private=True)
            assert not wrong and "untested" in told and "sandbox__run_code" in one.model.words() and "def parse()" in one.model.words()
            wrong, told = await use("ask_aria", question="What is this?", context="def f(): pass", private=True)
            assert (wrong, told) == (False, "Understood.") and "def f(): pass" in one.model.words()
            assert (await rows(one))[1] == 0
            await use("ask_aria", question="Our rule: tests first.")
            assert (await rows(one))[1] == 2
    desk(scenario)
