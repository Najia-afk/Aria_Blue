"""Aria in a code editor, on the disposable PostgreSQL (scripts/test_real_postgres.sh): the real engine, tables and
MCP client; only the model is a stand-in."""
import asyncio
import json
import uuid
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi import HTTPException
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
    monkeypatch.setattr(editor.editor_work, "POLL_SECONDS", 0.02)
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
            assert offered == {"ask_aria": False, "build_in_lab": False, "follow_aria": False, "run_in_lab": False, "search_memory": True, "find_tickets": True, "read_ticket": True, "create_ticket": False}

            wrong, told = await use("search_memory", query="database")
            assert not wrong and "PostgreSQL" in told and "embedding" not in told and asked["scope"].reader == "agent_work"

            wrong, told = await use("create_ticket", title="Look at the parser", criteria=["It reads an empty file"])
            made = json.loads(told)["ticket_id"]
            assert not wrong and made in (await use("find_tickets"))[1]
            assert "It reads an empty file" in (await use("read_ticket", ticket_id=made))[1]
            assert (await use("read_ticket", ticket_id="T-none"))[0] and (await use("create_ticket"))[0]

            assert "ran print(1) in 30" in (await use("run_in_lab", code="print(1)"))[1]
            wrong, told = await use("build_in_lab", task="A parser", code="def parse(): ...", private=True)
            assert not wrong and "untested" in told and "erased" in told
            assert "sandbox__run_code" in one.model.words() and "def parse()" in one.model.words()
            sessions, messages = await rows(one)
            assert messages == 0 and sessions[-1].max_tokens == editor.LAB_ANSWER_TOKENS
            assert (await use("follow_aria", session=str(uuid.uuid4())))[0] and (await use("follow_aria", session="x"))[0]
    desk(scenario)


def number_of(told):
    return told.split()[1].strip(":")


def test_her_session_goes_on_until_everything_she_handed_on_is_back(desk):
    from types import SimpleNamespace

    from aria_engine.exceptions import LLMError
    from routers import editor

    async def scenario(one, _):
        async def use(name, **given):
            return await editor.use_tool(name, given, SimpleNamespace(headers={}, state=SimpleNamespace()), None, one.engine, None)

        async def she_wakes():
            await one.work()
            await one.look()

        one.model.script[SLOW] = ["I am on it with my agents, back in a few minutes."]
        # The line may drop: her turn goes on.
        number = number_of(await use("ask_aria", question=SLOW, wait=0))
        assert "still going on" in await use("follow_aria", session=number, wait=0)
        with pytest.raises(HTTPException):
            await use("ask_aria", question="More", session=number)
        # In this turn she hands a part to one of her agents. Whoever asked hears only that she is not done.
        while not one.model.at_once:
            await asyncio.sleep(0.02)
        await one.hand_on(number, "find the sources")
        one.model.release.set()
        while (await editor.editor_work.look(one.engine, number)).writing:
            await asyncio.sleep(0.02)
        told = await use("follow_aria", session=number, wait=0)
        assert told.startswith(f"Session {number}: working.\n\nShe says: I am on it with my agents, back") and "creator" not in told
        # A question in between: she says what she wants, and the work goes on.
        one.model.script["How far"] = ["Half of it."]
        told = await use("ask_aria", question="How far are you?", session=number)
        assert "Half of it." in told and "still going on" in told
        one.model.script["Server notice"] = ["Here is all of it."]
        await she_wakes()
        assert await use("follow_aria", session=number) == f"Session {number}: done.\n\nHere is all of it."
        # The same after a restart, and in the next question she knows what was said.
        editor.editor_work._turns.clear()
        assert "Here is all of it." in await use("follow_aria", session=number)
        assert "Understood." in await use("ask_aria", question="Thanks", session=number) and "Here is all of it." in one.model.words()
        assert len([row for row in (await rows(one))[0] if row.agent_id == "aria"]) == 1

        # A stop ends her turn and what she handed on.
        one.model.release.clear()
        number = number_of(await use("ask_aria", question=SLOW + " again", wait=0))
        while not one.model.at_once:
            await asyncio.sleep(0.02)
        waiting = (await one.hand_on(number, "never needed"))["entry"]
        assert "working" not in await use("follow_aria", session=number, stop=True)
        assert one.model.at_once == 0 and (await one.entry(waiting)).state == "withdrawn"

        one.model.script["break"] = [LLMError("no model") for _ in range(12)]
        assert "failed" in await use("ask_aria", question="break it")
    desk(scenario)


def test_a_private_one_is_erased_only_when_everything_is_back_and_is_told_once(desk):
    from types import SimpleNamespace

    from routers import editor

    async def scenario(one, _):
        async def use(name, **given):
            return await editor.use_tool(name, given, SimpleNamespace(headers={}, state=SimpleNamespace()), None, one.engine, None)

        number = number_of(await use("ask_aria", question=SLOW, private=True, wait=0))
        while not one.model.at_once:
            await asyncio.sleep(0.02)
        await one.hand_on(number, "a part of it")
        one.model.release.set()
        await asyncio.sleep(0.3)
        assert "still going on" in await use("follow_aria", session=number, wait=0) and (await rows(one))[1] > 0
        one.model.script["Server notice"] = ["The secret answer."]
        await one.work()
        await one.look()
        told = await use("follow_aria", session=number)
        assert "erased" in told and "The secret answer." in told and (await rows(one))[1] == 0
        with pytest.raises(HTTPException):
            await use("follow_aria", session=number)
    desk(scenario)
