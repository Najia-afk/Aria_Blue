"""S-216: GET /goals lists priority 1 first. 1 is the most urgent (aria_mind/GOALS.md). No database."""
import sys
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql


@pytest.fixture
def listing(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package; the order needs the real model.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.models as models
    import routers.goals as goals_router
    from deps import get_db

    monkeypatch.setattr(goals_router, "Goal", models.Goal)
    counted, rows = MagicMock(), MagicMock()
    counted.scalar.return_value = 3
    rows.scalars.return_value.all.return_value = []
    db = MagicMock()
    db.execute = AsyncMock(side_effect=[counted, rows])

    async def _fake_db():
        yield db

    app = FastAPI()
    app.include_router(goals_router.router)
    app.dependency_overrides[get_db] = _fake_db
    return TestClient(app), db


def _sql(db, call):
    statement = db.execute.await_args_list[call].args[0]
    return " ".join(str(statement.compile(dialect=postgresql.dialect())).split())


@pytest.mark.parametrize("query", ["", "?status=pending&limit=5", "?status=in_progress&limit=5&page=2"])
def test_goal_list_puts_priority_one_first_then_newest(listing, query):
    http, db = listing

    resp = http.get(f"/goals{query}")

    assert resp.status_code == 200
    rows_sql = _sql(db, 1)
    assert "ORDER BY aria_data.goals.priority ASC, aria_data.goals.created_at DESC" in rows_sql
    assert "priority DESC" not in rows_sql


def test_goal_list_answer_keeps_its_shape(listing):
    http, _ = listing

    body = http.get("/goals?limit=5").json()

    assert body == {"items": [], "total": 3, "page": 1, "limit": 5, "pages": 1}
