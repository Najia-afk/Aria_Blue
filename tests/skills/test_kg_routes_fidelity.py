"""Exercise route SQL with real ORM modules, isolated from other test stubs."""
import subprocess
import sys
from pathlib import Path


def test_exact_id_and_relation_filters_are_applied_before_pagination():
    subprocess.run([sys.executable, "-c", """
import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

sys.path.insert(0, str(Path.cwd() / "src" / "api"))
from routers import knowledge
from fastapi import FastAPI
from fastapi.testclient import TestClient

async def check():
    db = AsyncMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = []
    result.all.return_value = []
    db.execute.return_value = result
    entity_id = str(uuid4())
    assert await knowledge.get_knowledge_entities(
        limit=500, offset=0, type="concept", entity_id=entity_id,
        relation_type="knows", db=db,
    ) == {"entities": []}
    statement = db.execute.call_args.args[0]
    sql = str(statement)
    assert "knowledge_entities.id" in sql and "knowledge_relations.relation_type" in sql
    assert entity_id in {str(value) for value in statement.compile().params.values()}
    assert await knowledge.get_knowledge_relations(
        limit=500, offset=500, relation_type="knows", db=db,
    ) == {"relations": []}
    statement = db.execute.call_args.args[0]
    assert "knowledge_relations.relation_type" in str(statement)
    assert "knows" in statement.compile().params.values()

asyncio.run(check())

db = AsyncMock()
result = MagicMock()
result.scalars.return_value.all.return_value = []
db.execute.return_value = result
app = FastAPI()
app.include_router(knowledge.router)
app.dependency_overrides[knowledge.get_db] = lambda: db
with TestClient(app) as client:
    for bad in ("not-a-uuid", ""):
        response = client.get("/knowledge-graph/entities", params={"entity_id": bad})
        assert response.status_code == 422, response.text
        assert "entity_id" in response.json()["detail"]
    db.execute.assert_not_awaited()
    response = client.get("/knowledge-graph/entities", params={"entity_id": str(uuid4())})
    assert response.status_code == 200 and response.json() == {"entities": []}
"""], check=True, cwd=Path(__file__).resolve().parents[2])
