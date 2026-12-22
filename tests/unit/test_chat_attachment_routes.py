"""Authenticated attachment routes with real parser and session-scoped storage."""
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

pytest.importorskip("pypdfium2")  # the parser process: only where its packages are, not in the engine
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from aria_engine import memory_scope
from tests.unit.test_chat_attachment_storage import DB, OTHER, SID, Result


@pytest.fixture
def api(tmp_path, monkeypatch):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    root = tmp_path / "aria_memories"
    root.mkdir()
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(root))
    import auth
    from routers import chat_attachments as routes

    monkeypatch.setattr(auth, "ARIA_API_KEY", "test-key")
    session = SimpleNamespace(id=uuid.UUID(SID), status="active", session_type="interactive",
                              privacy_mode="normal", sensitivity=None, model="test-model")
    state = SimpleNamespace(scope=memory_scope.operator_scope(), references=[], existing=None)

    class RouteDB(DB):
        def __init__(self):
            pass

        async def execute(self, statement):
            name = statement.column_descriptions[0]["name"]
            if name == "metadata_json":
                return Result(state.references)
            if name == "EngineChatMessage":
                return Result(state.existing if "retry-id" in statement.compile().params.values() else None)
            return Result(session)

        async def commit(self):
            pass

    engine = SimpleNamespace(_db_factory=RouteDB, config=SimpleNamespace(default_model="test-model"))
    async def scope(_request):
        return state.scope
    async def refuse(*args, **kwargs):
        pass
    monkeypatch.setattr(routes, "caller_scope", scope)
    monkeypatch.setattr(routes, "refuse_isolated_session_on_a_turn", refuse)
    from aria_models import loader
    monkeypatch.setattr(loader, "get_model_entry", lambda _model: {"type": "chat", "input": ["text"]})
    app = FastAPI()
    app.include_router(routes.router, dependencies=[Depends(auth.require_api_key)])
    app.dependency_overrides[routes._engine] = lambda: engine
    with TestClient(app) as client:
        yield client, state, session


def test_upload_requires_auth_and_session_access_and_sent_files_cannot_be_removed(api):
    client, state, session = api
    url = f"/engine/chat/sessions/{SID}/attachments"
    assert client.post(url, content=b"hello", headers={"Content-Type": "text/plain"}).status_code == 401
    headers = {"X-API-Key": "test-key", "Content-Type": "text/plain", "X-Attachment-Name": "note.txt"}
    state.scope = memory_scope.Scope(memory_scope.AGENT_WORK, "owner", "internal", uuid.UUID(OTHER))
    assert client.post(url, content=b"hello", headers=headers).status_code == 403
    state.scope = memory_scope.operator_scope()
    response = client.post(url, content=b"hello", headers=headers)
    assert response.status_code == 201, response.text
    item = response.json()
    assert item["preview"] == "hello"
    assert client.get(f"{url}/{item['id']}", headers=headers).content == b"hello"
    state.references = [{"attachments": [item]}]
    assert client.delete(f"{url}/{item['id']}", headers=headers).status_code == 409
    payload = {"attachment_ids": [item["id"]], "client_message_id": "retry-id", "content": "question"}
    state.existing = SimpleNamespace(metadata_json={"attachments": [item]}, content="question")
    assert client.post(f"{url}/validate", json=payload, headers={"X-API-Key": "test-key"}).status_code == 200
    assert client.post(f"{url}/validate", json={**payload, "client_message_id": "different"},
                       headers={"X-API-Key": "test-key"}).status_code == 400
    state.existing.content = "another draft"
    assert client.post(f"{url}/validate", json=payload, headers={"X-API-Key": "test-key"}).status_code == 400
    session.status = "ended"
    assert client.post(url, content=b"again", headers=headers).status_code == 409
