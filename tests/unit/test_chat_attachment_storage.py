"""Session-owned attachment storage, model inputs and retention."""
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.orm import Session

from aria_engine import chat_attachments as files

SID = str(uuid.UUID("11111111-2222-3333-4444-555555555555"))
OTHER = str(uuid.UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"))


@pytest.fixture
def memories(tmp_path, monkeypatch):
    root = tmp_path / "aria_memories"
    root.mkdir()
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(root))
    return root


def stored(name="note.txt", data=b"hello", mime="text/plain", now=100):
    return files.store(SID, name, data, {"mime": mime, "text": data.decode() if mime == "text/plain" else ""}, now=now)


def test_generated_paths_scope_and_image_model_content(memories, monkeypatch):
    from aria_models import loader

    text = stored("../../unsafe.txt")
    image = stored("image.png", b"fake png", "image/png")
    monkeypatch.setattr(loader, "get_model_entry", lambda model: {
        "type": "chat", "input": ["text", "image"] if model == "vision" else ["text"],
    })
    items = files.prepare(SID, [text["id"], image["id"]], "vision")
    blocks = files.content(SID, "Describe", items)
    assert blocks[0]["text"].startswith("Describe") and "hello" in blocks[0]["text"]
    assert blocks[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert not (memories / "unsafe.txt").exists()
    with pytest.raises(files.AttachmentError):
        files.load(OTHER, text["id"])
    with pytest.raises(files.AttachmentError):
        files.load(SID, "../unsafe")
    with pytest.raises(files.AttachmentError, match="does not accept images"):
        files.prepare(SID, [image["id"]], "text")
    with pytest.raises(files.AttachmentError, match="more than once"):
        files.prepare(SID, [text["id"], text["id"]], "vision")
    historical = files.historical_content(SID, "Earlier", {"attachments": [image]}, "text")
    assert "unavailable to this text-only model" in historical[0]["text"]
    historical_text = files.historical_content(SID, "Earlier", {"attachments": [text]}, "text")
    assert historical_text[0]["type"] == "text" and "hello" in historical_text[0]["text"]


def test_private_removal_only_after_successful_commit(memories):
    stored()
    session = Session()
    try:
        session.begin()
        files.remove_private_after_commit(SimpleNamespace(sync_session=session), [SID])
        assert files._safe_path(SID).exists()
        session.rollback()
        session.commit()
        assert files._safe_path(SID).exists()
        files.remove_private_after_commit(SimpleNamespace(sync_session=session), [SID])
        session.commit()
        assert not files._safe_path(SID).exists()
    finally:
        session.close()


class Result:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def scalar_one(self):
        return self.value

    def scalars(self):
        return self

    def all(self):
        return self.value


class DB:
    def __init__(self, *results):
        self.results = iter(results)
        self.statements = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def begin(self):
        return self

    async def execute(self, statement):
        self.statements.append(statement)
        return Result(next(self.results))


@pytest.mark.asyncio
async def test_concurrent_send_refuses_a_busy_attachment_without_waiting(memories, monkeypatch):
    from aria_models import loader

    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    monkeypatch.setattr(loader, "get_model_entry", lambda _model: {"type": "chat", "input": ["text"]})
    item = stored()
    session = SimpleNamespace(id=uuid.UUID(SID))
    with pytest.raises(files.AttachmentError, match="already being sent"):
        await files.prepare_for_send(DB(False), session, [item["id"]], "model")
    db = DB(True, [])
    assert (await files.prepare_for_send(db, session, [item["id"]], "model"))[0]["id"] == item["id"]
    assert "pg_try_advisory_xact_lock" in str(db.statements[0])
    with pytest.raises(files.AttachmentError, match="already sent"):  # one message carries a file, not two
        await files.prepare_for_send(DB(True, [{"attachments": [{"id": item["id"]}]}]), session, [item["id"]], "model")


@pytest.mark.asyncio
async def test_non_streaming_attachment_session_lock_allows_non_key_updates(monkeypatch):
    from sqlalchemy.dialects import postgresql

    for name in list(sys.modules):
        if name.split(".")[0] in {"db", "aria_engine"} and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    from aria_engine.chat_engine import ChatEngine
    from aria_engine.exceptions import SessionError

    db = DB(None)
    engine = ChatEngine.__new__(ChatEngine)
    engine._db_factory = lambda: db
    with pytest.raises(SessionError, match="not found"):
        await engine.send_message(SID, "hello", attachment_ids=[OTHER])
    assert "FOR KEY SHARE" in str(db.statements[0].compile(dialect=postgresql.dialect()))


@pytest.mark.asyncio
async def test_file_only_rest_turn_keeps_existing_input_admission(monkeypatch, memories):
    for name in list(sys.modules):
        if name.split(".")[0] in {"db", "aria_engine"} and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    from aria_engine.chat_engine import ChatEngine
    from aria_engine.exceptions import SessionError

    item = stored()
    session = SimpleNamespace(id=uuid.UUID(SID), agent_id=None, session_type="interactive",
                              status="active", model="model", metadata_json={})
    engine = ChatEngine.__new__(ChatEngine)
    engine.config = SimpleNamespace(default_model="model")
    engine._db_factory = lambda: DB(session)
    checked = AsyncMock(side_effect=SessionError("input checked"))
    engine._protector = SimpleNamespace(validate_and_check=checked)
    monkeypatch.setattr(files, "prepare_for_send", AsyncMock(return_value=[files.load(SID, item["id"])]))
    with pytest.raises(SessionError, match="input checked"):
        await engine.send_message(SID, "", attachment_ids=[item["id"]])
    assert checked.await_count == 1
    assert "hello" in checked.call_args.kwargs["content"]


@pytest.mark.asyncio
async def test_orphans_expire_but_sent_files_follow_archive_until_final_purge(memories):
    # Other unit modules install mocked db packages during collection.
    from pytest import MonkeyPatch
    with MonkeyPatch.context() as patch:
        for name in list(sys.modules):
            if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
                patch.delitem(sys.modules, name)
        patch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
        await _check_retention()


async def _check_retention():
    orphan = stored(now=1)
    sent = stored(now=1)
    reference = [{"attachments": [sent]}]
    live = SimpleNamespace(privacy_mode="normal", status="active")
    assert await files.sweep(lambda: DB(live, reference), now=10000) == 1
    assert not files._safe_path(SID, orphan["id"]).exists()
    assert files.load(SID, sent["id"])["id"] == sent["id"]
    assert await files.sweep(lambda: DB(None, live, reference), now=10000) == 0
    assert files.load(SID, sent["id"])["id"] == sent["id"]
    assert await files.sweep(lambda: DB(None, None), now=10000) == 1
    assert not files._safe_path(SID).exists()


def test_symlinked_attachment_directory_is_refused(memories):
    item = stored()
    directory = files._safe_path(SID, item["id"])
    files.remove(SID, item["id"])
    directory.symlink_to(memories, target_is_directory=True)
    with pytest.raises(files.AttachmentError):
        files.load(SID, item["id"])


@pytest.mark.asyncio
@pytest.mark.parametrize("archived", [False, True])
async def test_exports_describe_attachments_without_copying_files(memories, monkeypatch, archived):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    from aria_engine.export import export_session_jsonl, export_session_markdown

    item = stored()
    session = SimpleNamespace(
        id=uuid.UUID(SID), agent_id="main", title="Example", model="model", session_type="interactive",
        status="active", message_count=1, total_tokens=0, total_cost=0, created_at=None, ended_at=None,
        privacy_mode="normal",
    )
    message = SimpleNamespace(
        role="user", content="hello", thinking=None, created_at=None, model=None,
        tokens_input=None, tokens_output=None, tool_calls=None, tool_results=None, cost=None,
        latency_ms=None, metadata_json={"attachments": [item]},
    )
    def factory():
        return DB(None, session, [message]) if archived else DB(session, [message])
    config = SimpleNamespace(memories_path=str(memories))
    for export in (export_session_jsonl, export_session_markdown):
        result = await export(SID, factory, config, save_to_disk=True)
        assert item["id"] in result and item["name"] in result
    assert not (memories / "exports").exists()
