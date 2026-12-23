"""Exercise the actual writer in a process isolated from unit-test module stubs."""

import asyncio
import subprocess
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


class _MemoryDB:
    def __init__(self):
        self.added = []
        self.events = []

    def add(self, row):
        self.added.append(row)
        self.events.append(("add", row))

    async def execute(self, statement):
        from db.models import EngineChatTurnOrigin

        self.events.append(("execute", statement))
        origin = next((row for row in self.added if isinstance(row, EngineChatTurnOrigin)), None)
        return SimpleNamespace(scalar_one_or_none=lambda: origin, scalar_one=lambda: 5)

    async def scalar(self, statement):
        if str(statement) == "SHOW transaction_isolation":
            return "read committed"
        return None

    async def flush(self):
        self.events.append(("flush", None))

    async def commit(self):
        self.events.append(("commit", None))

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False


def _worker_scenario(missing_capability=""):
    from aria_engine import durable_turns
    from background_delegation import BackgroundDelegationWorker

    db = _MemoryDB()

    async def send_message(*, reservation):
        pass

    worker = BackgroundDelegationWorker(
        SimpleNamespace(_db_factory=lambda: db, send_message=send_message), None,
    )

    async def run():
        if missing_capability:
            with pytest.MonkeyPatch.context() as monkeypatch:
                monkeypatch.delattr(durable_turns, missing_capability)
                with pytest.raises(RuntimeError, match="durable reservation writer"):
                    await worker.start()
            assert db.events == [] and worker._tasks == []
        else:
            await worker.start()
            try:
                assert len(worker._tasks) == 3
                assert len([event for event, _ in db.events if event == "execute"]) == 5
            finally:
                await worker.stop()

    asyncio.run(run())


def _writer_scenario():
    from aria_engine import durable_turns
    from aria_engine.exceptions import SessionError
    from aria_skills import turn_identity
    from db.models import EngineChatMessage, EngineChatTurnCompletion, EngineChatTurnOrigin

    parent_id, child_id, turn_id = (uuid.uuid4() for _ in range(3))
    reservation = durable_turns.QueueReservation(
        parent_session_id=parent_id, entry_id=uuid.uuid4(), claim_key=uuid.uuid4(),
        claim_generation=uuid.uuid4(), turn_id=turn_id,
    )
    parent = SimpleNamespace(id=parent_id, status="active", privacy_mode="private")
    child = SimpleNamespace(
        id=child_id, status="active", privacy_mode="private", agent_id="specialist",
        active_turns={str(turn_id): "running"},
    )
    entry = SimpleNamespace(reservation_adopted_at=None)
    db = _MemoryDB()
    input_message = EngineChatMessage(
        id=uuid.uuid4(), session_id=child_id, role="user", content="authorized input",
    )

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(durable_turns, "_lock_sessions", AsyncMock(return_value={
            parent_id: parent, child_id: child,
        }))
        monkeypatch.setattr(durable_turns, "_has_unfinished_origin", AsyncMock(return_value=False))
        monkeypatch.setattr(durable_turns, "_lock_queue_reservation", AsyncMock(return_value=entry))
        monkeypatch.setattr(durable_turns, "_lock_adopted_reservation", AsyncMock(return_value=entry))
        validate_prompt = AsyncMock()
        monkeypatch.setattr(durable_turns, "_validate_reserved_prompt", validate_prompt)
        monkeypatch.setattr(turn_identity, "bind_turn_id", lambda _turn_id: None)

        async def run():
            tracked = await durable_turns.track_turn(
                db, session_id=child_id, user_message=input_message,
                request_class="agent", reservation=reservation,
            )
            origin = next(row for row in db.added if isinstance(row, EngineChatTurnOrigin))
            assert entry.reservation_adopted_at is not None
            validate_prompt.assert_awaited_once()
            assert (origin.session_id, origin.turn_id, origin.user_message_id, origin.agent_id,
                    origin.request_class) == (child_id, turn_id, input_message.id, "specialist", "agent")
            assert input_message.metadata_json == {"turn_id": str(turn_id), "turn_phase": "input"}
            assert [event for event, _ in db.events] == ["add", "flush", "add", "flush", "commit"]

            final = EngineChatMessage(
                id=uuid.uuid4(), session_id=child_id, role="assistant", content="result",
                metadata_json={"turn_id": str(uuid.uuid4()), "turn_phase": "final"},
            )
            with pytest.raises(SessionError, match="not bound"):
                await durable_turns.complete_turn(db, tracked, final)
            assert len(db.added) == 2
            assert child.active_turns == {str(turn_id): "running"}

            final.metadata_json["turn_id"] = str(turn_id)
            await durable_turns.complete_turn(db, tracked, final)
            completion = next(row for row in db.added if isinstance(row, EngineChatTurnCompletion))
            assert (completion.session_id, completion.turn_id, completion.assistant_message_id) == (
                child_id, turn_id, final.id,
            )
            assert db.added[-2:] == [final, completion]
            assert child.active_turns == {}
            assert [event for event, _ in db.events[-4:]] == ["add", "flush", "add", "commit"]

        asyncio.run(run())


def _run_isolated(scenario, *args):
    result = subprocess.run(
        [sys.executable, "-c",
         "import pathlib, runpy, sys; "
         "root = pathlib.Path(sys.argv[1]).resolve().parents[1]; "
         "sys.path[:0] = [str(root), str(root / 'src/api')]; "
         "runpy.run_path(sys.argv[1])[sys.argv[2]](*sys.argv[3:])",
         __file__, scenario, *args],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("missing", [
    "", "DURABLE_TURN_ORIGIN_VERSION", "DURABLE_TURN_COMPLETION_VERSION",
])
def test_real_writer_worker_gate(missing):
    _run_isolated("_worker_scenario", missing)


def test_real_writer_records_linked_origin_and_completion():
    _run_isolated("_writer_scenario")
