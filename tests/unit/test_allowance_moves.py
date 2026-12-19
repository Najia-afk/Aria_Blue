"""S-276: her share is hers to move. The routes of the moves, her tool, and what no tool, route or memory key reaches.

The real models and routes on the stand-in of the ticket core: no database, no provider.
"""
import asyncio
import json
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.unit.test_tickets_core import OPERATOR, SESSION, _Db, api  # noqa: F401  the stand-ins

ROOT = Path(__file__).resolve().parents[2]
NUMBERS = {"text": "Yours now: 57 requests", "moved": {"held": 40}}
TICKET = uuid.uuid4()


@pytest.fixture
def world(api, monkeypatch):  # noqa: F811
    monkeypatch.delitem(sys.modules, "routers.allowance_moves", raising=False)
    import deps
    import routers.allowance_moves as moves
    from aria_engine import tool_registry

    api.moves, api.isolated = moves, {"publisher"}

    async def caller(request):
        return deps.VerifiedCaller(operator=api.auth.is_operator_request(request), agent=api.agent, session=api.session)

    async def isolated(db, agent):
        return agent in api.isolated

    async def numbers():
        return NUMBERS

    monkeypatch.setattr(moves, "verified_caller", caller)
    monkeypatch.setattr(moves, "get_allowance", numbers)
    monkeypatch.setattr(tool_registry, "is_agent_isolated", isolated)
    return api


def _client(world, db):
    async def session():
        yield db

    app = FastAPI()
    app.include_router(world.moves.router)
    app.dependency_overrides[world.moves.get_db] = session
    return TestClient(app)


def _move(world, **fields):
    values = {"id": uuid.uuid4(), "kind": "hold", "requests": 40, "created_by": "aria",
              "until_at": datetime.now(timezone.utc) + timedelta(hours=1)}
    return world.models.EngineAllowanceMove(**{**values, **fields})


def test_she_holds_requests_back_for_a_ticket_and_the_move_counts_until_the_reset_at_the_latest(world):
    db = _Db(tickets=[(TICKET,)])

    answer = _client(world, db).post("/engine/allowance/moves", json={
        "kind": "hold", "requests": 40, "ticket_id": "goal-1", "until": "2999-01-01T00:00:00Z", "note": "the audit"})

    assert answer.status_code == 200, answer.text
    move, = db.added
    assert (move.kind, move.requests, move.ticket_id, move.created_by, move.created_by_session) == (
        "hold", 40, TICKET, "aria", SESSION)
    now = datetime.now(timezone.utc)
    assert now < move.until_at <= now + timedelta(days=1) and (move.until_at.hour, move.until_at.minute) == (0, 0)
    assert answer.json()["allowance"] == NUMBERS and answer.json()["move"]["note"] == "the audit"


@pytest.mark.parametrize("body", [
    {"kind": "hold", "requests": 1, "request_class": "operator_chat"},
    {"kind": "advance", "requests": 1, "reserves": {"operator_chat": 0}},
    {"kind": "advance", "requests": 1, "limit": 5000, "used": 0},
    {"kind": "operator_jobs", "requests": 1},          # not a kind of the catalog
    {"kind": "hold", "requests": 0},
    {"kind": "advance", "requests": 5, "ticket_id": "goal-1"},  # only a hold is for a ticket
    {"kind": "hold", "requests": 5, "until": "2026-01-01T00:00:00Z"},
])
def test_a_body_that_names_a_class_a_reserve_or_a_limit_is_refused_and_nothing_is_stored(world, body):
    db = _Db(tickets=[(TICKET,)])

    answer = _client(world, db).post("/engine/allowance/moves", json=body)

    assert answer.status_code == 422, answer.text
    assert not db.added and db.commits == 0


def test_only_the_coordinating_agent_moves_its_share(world):
    body = {"kind": "advance", "requests": 5}
    state = world.models.EngineAgentState.__tablename__
    statuses = [_client(world, _Db()).post("/engine/allowance/moves", json=body, headers=OPERATOR).status_code]
    world.agent = "devops"
    statuses.append(_client(world, _Db(**{state: [("aria",)]})).post("/engine/allowance/moves", json=body).status_code)
    world.agent = "publisher"
    statuses.append(_client(world, _Db()).post("/engine/allowance/moves", json=body).status_code)
    world.agent = ""
    statuses.append(_client(world, _Db()).post("/engine/allowance/moves", json=body).status_code)

    assert statuses == [403, 403, 403, 403]


def test_a_day_holds_a_bounded_number_of_moves_and_a_move_is_released_once(world):
    most = world.moves._settings()["per_day"]
    move = _move(world)
    client = _client(world, _Db(allowance_moves=[move] * most))

    full = client.post("/engine/allowance/moves", json={"kind": "advance", "requests": 5})
    released = client.post(f"/engine/allowance/moves/{move.id}/release")
    again = client.post(f"/engine/allowance/moves/{move.id}/release")
    listed = client.get("/engine/allowance/moves", params={"day": "2026-12-18"})

    assert full.status_code == 409 and f"({most})" in full.json()["detail"]
    assert released.status_code == 200 and move.ended_at is not None and move.ended_reason == "Released by aria."
    assert again.status_code == 409
    assert listed.json()["day"] == "2026-12-18" and len(listed.json()["moves"]) == most  # an earlier day: the archive


def test_the_reserves_and_the_counter_are_out_of_reach_of_every_tool_route_and_memory_key(world):
    def sources(*folders):
        return {path.relative_to(ROOT).as_posix(): path.read_text(encoding="utf-8")
                for folder in folders for path in (ROOT / folder).rglob("*.py")}

    # Tools: the only allowance paths a skill calls are the read and her own moves; none ends a quota block.
    called = {found for text in sources("aria_skills").values()
              for found in re.findall(r'"(/engine/(?:allowance|quota)[^"]*)"', text)}
    assert called == {"/engine/allowance", "/engine/allowance/moves", "/engine/allowance/moves/{move_id}/release"}
    manifest = json.loads((ROOT / "aria_skills/api_client/skill.json").read_text(encoding="utf-8"))
    tool = next(tool for tool in manifest["tools"] if tool["name"] == "move_allowance")
    assert set(tool["parameters"]["properties"]) == {"action", "requests", "ticket_id", "until", "note", "move_id", "day"}
    # Routes: the counter's row is written by the allowance and the gateway alone; the body and the row name no class.
    code = sources("src/api", "aria_engine", "aria_skills")
    assert {name for name, text in code.items() if "EngineProviderQuotaState" in text} == {
        "src/api/db/models.py", "aria_engine/allowance.py", "aria_engine/llm_gateway.py"}
    route = code["src/api/routers/allowance_moves.py"]
    assert not re.search(r"ModelUsage|request_class|reserves\W*\]|Memory|\.delete\(|\bupdate\(", route)
    assert set(world.moves.MoveAllowance.model_fields) == {"kind", "requests", "ticket_id", "until", "note"}
    assert set(world.models.EngineAllowanceMove.__table__.c.keys()) == {
        "id", "kind", "requests", "ticket_id", "note", "until_at", "created_by", "created_by_session", "created_at",
        "ended_at", "ended_reason"}
    # Memory keys: the shares and the limit are the catalog's and the provider's; the allowance reads no memory and no setting of the environment.
    engine = code["aria_engine/allowance.py"]
    assert "load_catalog().get(\"allowance\")" in engine and not re.search(r"Memory|KeyValue|getenv|environ", engine)
    assert [name for name, text in code.items() if re.search(r"""\[["']reserves["']\]|\.get\(["']reserves["']\)""", text)] == [
        "aria_engine/allowance.py"]


def test_her_tool_is_one_request_to_the_moves_of_her_own_share():
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    client = AriaAPIClient(SkillConfig(name="api_client"))
    response = MagicMock(status_code=200)
    response.json.return_value = NUMBERS
    client._client = SimpleNamespace(request=AsyncMock(return_value=response))

    held = asyncio.run(client.move_allowance(action="hold", requests=40, ticket_id="goal-1"))
    released = asyncio.run(client.move_allowance(action="release", move_id="m-1"))
    unnamed = asyncio.run(client.move_allowance(action="release"))

    sent = client._client.request.await_args_list
    assert held.success and released.success and not unnamed.success and len(sent) == 2
    assert sent[0].args[:2] == ("POST", "/engine/allowance/moves")
    assert sent[0].kwargs["json"] == {"kind": "hold", "requests": 40, "ticket_id": "goal-1"}
    assert sent[1].args[:2] == ("POST", "/engine/allowance/moves/m-1/release")
