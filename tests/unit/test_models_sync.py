import sys
from types import SimpleNamespace

import pytest

from aria_engine.catalog_overlay import ADDED
from src.api.models_sync import sync_models_from_yaml


@pytest.mark.asyncio
async def test_sync_removes_rows_that_left_the_catalog_and_keeps_the_ones_added_in_the_app(monkeypatch):
    from src.api.db import models as api_models

    monkeypatch.setitem(sys.modules, "db.models", api_models)
    LlmModelEntry = api_models.LlmModelEntry

    retired = SimpleNamespace(id="retired-model", extra={})
    added = SimpleNamespace(id="my-own-model", extra={ADDED: True})
    session = _Session([retired, added])
    catalog = {
        "models": {
            "openrouter_free": {
                "name": "OpenRouter Free Models Router",
                "litellm": {"model": "openrouter/openrouter/free"},
            }
        }
    }
    monkeypatch.setattr("aria_models.loader.load_base_catalog", lambda: catalog)

    stats = await sync_models_from_yaml(lambda: session)

    assert session.deleted == [retired]
    assert any(isinstance(row, LlmModelEntry) and row.id == "openrouter_free" for row in session.added)
    assert stats == {"inserted": 1, "updated": 0, "skipped": 0, "deleted": 1, "total": 1}


class _Result:
    def __init__(self, rows=()):
        self.rows = rows

    def scalars(self):
        return self

    def all(self):
        return self.rows

    def scalar_one_or_none(self):
        return None


class _Session:
    def __init__(self, rows):
        self.rows = rows
        self.deleted = []
        self.added = []
        self.queries = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def execute(self, _statement):
        self.queries += 1
        return _Result(self.rows if self.queries == 1 else ())

    async def delete(self, row):
        self.deleted.append(row)

    def add(self, row):
        self.added.append(row)

    async def commit(self):
        pass
