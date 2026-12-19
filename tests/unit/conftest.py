"""
Unit test conftest — stubs the ``db`` namespace so engine modules
can be imported without a live PostgreSQL / Docker environment.
"""
from __future__ import annotations

import sys
from unittest.mock import MagicMock



class _StubModule(MagicMock):
    """A stand-in module that answers every name, also after a test gave one of them a value and took it back.

    monkeypatch.setattr(db.models, "X", ...) is undone with delattr when the stub had no value of
    its own for X, and a MagicMock remembers a deleted name for ever: every later
    ``from db.models import X`` in the same process then fails. Seen in CI with pytest 9.2
    (19 December 2026): 17 tests of three files failed after one fixture of another test.
    """

    def __delattr__(self, name):
        if name in self.__dict__:
            object.__delattr__(self, name)
        self.__dict__["_mock_children"].pop(name, None)


# Stub db package before any module under test is imported.
# This lets aria_engine.context_manager / session_protection etc.
# be imported in a pure-Python unit-test context.
if "db" not in sys.modules:
    _db_stub = _StubModule()
    _db_stub.models = _StubModule()
    _db_stub.session = _StubModule()
    _db_stub.session.AsyncSessionLocal = MagicMock()
    _db_stub.session.LiteLLMSessionLocal = MagicMock()
    sys.modules["db"] = _db_stub
    sys.modules["db.models"] = _db_stub.models
    sys.modules["db.session"] = _db_stub.session

# Stub sqlalchemy async components (used in session_protection constructor)
if "sqlalchemy.ext.asyncio" not in sys.modules:
    _sa_async = MagicMock()
    sys.modules.setdefault("sqlalchemy.ext.asyncio", _sa_async)
