"""S-166: rows of aria_data.model_usage: one builder, a kind on every row, no key stored,
no provider request forged or removed with the standard key. Fake sessions, no database."""
import ast
import asyncio
import logging
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

API_KEY, ADMIN_KEY = "api-key-for-tests", "admin-key-for-tests"
SECRET = "sk-" + "k" * 40
REQUEST_KINDS_SQL = "('failed', 'final', 'rotated', 'stream', 'summary', 'tool_iteration')"


@pytest.fixture
def api(monkeypatch):
    """The real ORM, telemetry and routes (other unit tests leave a MagicMock in place of `db`)."""
    for name in list(sys.modules):
        if name.split(".")[0] in {"db", "aria_engine"} and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import auth
    import db.models as models
    import db.session as session
    import routers.model_usage as routes
    import sentiment_autoscorer as scorer
    from aria_engine import telemetry
    from deps import get_db

    monkeypatch.setattr(routes, "ModelUsage", models.ModelUsage)
    monkeypatch.setattr(auth, "ARIA_API_KEY", API_KEY)
    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", ADMIN_KEY)
    return SimpleNamespace(
        auth=auth, models=models, session=session, routes=routes, scorer=scorer,
        telemetry=telemetry, get_db=get_db,
    )


class _Session:
    """Stands in for ``async with db_factory() as db``; keeps what is added."""

    def __init__(self, commit_error=None):
        self.added, self.commit_error = [], commit_error

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def add(self, row):
        self.added.append(row)

    async def commit(self):
        if self.commit_error:
            raise self.commit_error


def _http(api, db) -> TestClient:
    """The two routers mounted as src/api/main.py mounts them."""
    async def _db():
        yield db

    app = FastAPI()
    app.include_router(api.routes.router, dependencies=[Depends(api.auth.require_api_key)])
    app.include_router(api.routes.admin_router, dependencies=[Depends(api.auth.require_admin_key)])
    app.dependency_overrides[api.get_db] = _db
    return TestClient(app)


# ── Redaction ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, expected", [
    (f"Incorrect API key provided: {SECRET}.", "Incorrect API key provided: [redacted]."),
    ("401 Authorization: Bearer " + "t" * 30 + " rejected", "401 Authorization: [redacted] rejected"),
    ("cannot reach https://user:pw@host/v1", "cannot reach https://[redacted]@host/v1"),
    ("GET https://host/v1?api_key=abc123&x=1 failed", "GET https://host/v1?api_key=[redacted]&x=1 failed"),
    ("-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY----- sent", "[redacted] sent"),
    ("RateLimitError: free-models-per-day; code 429", "RateLimitError: free-models-per-day; code 429"),
    (None, None),
], ids=["key", "bearer-token", "url-credentials", "url-key-parameter", "private-key", "plain-text", "nothing"])
def test_redact_secrets_removes_what_is_shaped_like_a_key_and_keeps_the_rest(text, expected):
    from aria_skills.outbound_guard import redact_secrets

    assert redact_secrets(text) == expected


# ── One builder, a kind on every row ─────────────────────────────────────────

def test_row_needs_a_kind_and_stores_no_key(api):
    usage_row = api.telemetry.usage_row
    with pytest.raises(TypeError):
        usage_row(model="some-alias")  # a writer that forgets the kind fails here, not in the count

    row = usage_row(
        model="some-alias", call_kind="failed", error_message="x" * 190 + " " + SECRET,
        response_model=f"vendor/model?api_key={SECRET}",
    )

    assert isinstance(row, api.models.ModelUsage) and row.call_kind == "failed"
    # Redacted first, then cut: cut first, the head of the key would stay.
    assert len(row.error_message) == 200 and row.error_message.startswith("x" * 190 + " [redacted")
    assert row.response_model == "vendor/model?api_key=[redacted]"
    assert "kkkk" not in row.error_message + row.response_model


def test_gateway_row_is_written_through_the_builder(api):
    db = _Session()

    asyncio.run(api.telemetry.log_model_usage(
        lambda: db, model="some-alias", call_kind="rotated", latency_ms=41, success=False,
        error_message=f"TimeoutError {SECRET}", response_model="vendor/answering-model",
    ))

    (row,) = db.added
    assert (row.model, row.call_kind, row.latency_ms, row.success) == ("some-alias", "rotated", 41, False)
    assert row.response_model == "vendor/answering-model" and row.error_message == "TimeoutError [redacted]"


def test_failed_write_is_logged_and_not_raised(api, caplog):
    db = _Session(commit_error=RuntimeError("connection refused"))

    asyncio.run(api.telemetry.log_model_usage(lambda: db, model="some-alias", call_kind="final"))

    assert [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING] == [
        "telemetry.log_model_usage failed (non-fatal): connection refused"
    ]


def test_usage_list_exposes_and_displays_the_provider_answer(api):
    row = SimpleNamespace(
        id="usage-id",
        model="openrouter_free",
        response_model="vendor/selected-model",
        provider="openrouter",
        input_tokens=12,
        output_tokens=8,
        cost_usd=0,
        latency_ms=50,
        success=True,
        error_message=None,
        session_id=None,
        created_at=None,
    )
    count = MagicMock()
    count.scalar.return_value = 1
    records = MagicMock()
    records.scalars.return_value = records
    records.all.return_value = [row]
    db = MagicMock(execute=AsyncMock(side_effect=[count, records]))

    item = _http(api, db).get("/model-usage", headers={"X-API-Key": API_KEY}).json()["items"][0]

    assert item["model"] == "openrouter_free"
    assert item["response_model"] == "vendor/selected-model"
    assert item["display_model"] == "vendor/selected-model"


def test_scorer_rows_are_marked_and_not_counted(api):
    db = _Session()

    asyncio.run(api.scorer._track_model_usage(db, model="local-scorer", success=False, error_message=SECRET))

    (row,) = db.added
    assert (row.model, row.call_kind, row.error_message) == ("local-scorer", "sentiment", "[redacted]")
    assert row.call_kind in api.telemetry.OTHER_USAGE_KINDS
    assert not api.telemetry.OTHER_USAGE_KINDS & api.telemetry.PROVIDER_REQUEST_KINDS  # never counted


def test_scorer_usage_provider_follows_the_model_catalog(api, monkeypatch):
    db = _Session()
    monkeypatch.setattr(api.scorer, "get_provider_label", lambda model: f"provider-for-{model}")

    asyncio.run(api.scorer._track_model_usage(db, model="embedding"))
    asyncio.run(api.scorer._track_model_usage(db, model="sentiment_local"))

    assert [row.provider for row in db.added] == [
        "provider-for-embedding", "provider-for-sentiment_local",
    ]


def test_scorer_usage_respects_an_explicit_provider(api):
    db = _Session()

    asyncio.run(api.scorer._track_model_usage(db, model="embedding", provider="explicit"))

    assert db.added[0].provider == "explicit"


# ── Schema: two nullable columns, created by ensure_schema() alone ───────────

def test_two_nullable_columns_are_created_on_an_empty_database_by_the_bootstrap(api, monkeypatch):
    statements = []

    class _Conn:
        async def execute(self, statement, params=None):
            statements.append(" ".join(str(statement).split()))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(api.session, "_schema_report", {"ran": False, "steps": 0, "failed": []})
    monkeypatch.setattr(api.session, "async_engine", SimpleNamespace(begin=lambda: _Conn()))
    asyncio.run(api.session.ensure_schema())

    table = next(s for s in statements if s.startswith("CREATE TABLE IF NOT EXISTS aria_data.model_usage"))
    assert "response_model VARCHAR(200)," in table and "call_kind VARCHAR(30)," in table
    # The first two steps on this table; a later ticket's column follows them (S-147: test_allowance.py).
    assert [s for s in statements if s.startswith("ALTER TABLE aria_data.model_usage")][:2] == [
        "ALTER TABLE aria_data.model_usage ADD COLUMN IF NOT EXISTS response_model VARCHAR(200)",
        "ALTER TABLE aria_data.model_usage ADD COLUMN IF NOT EXISTS call_kind VARCHAR(30)",
    ]
    columns = api.models.ModelUsage.__table__.c
    assert columns.response_model.nullable and columns.call_kind.nullable
    assert columns.response_model.server_default is None and columns.call_kind.server_default is None


# ── The two routes ───────────────────────────────────────────────────────────

def test_posted_row_is_external_whatever_the_body_says(api):
    db = _Session()

    answer = _http(api, db).post("/model-usage", headers={"X-API-Key": API_KEY}, json={
        "model": "some-alias", "provider": "some-provider", "latency_ms": 7,
        "call_kind": "final", "response_model": "vendor/forged", "error_message": f"denied {SECRET}",
    })

    (row,) = db.added
    assert answer.status_code == 200 and answer.json() == {"id": str(row.id), "created": True}
    assert (row.call_kind, row.response_model, row.error_message) == ("external", None, "denied [redacted]")
    assert row.call_kind in api.telemetry.OTHER_USAGE_KINDS


def test_deleting_a_row_needs_the_admin_key(api):
    row = api.models.ModelUsage(model="some-alias")
    found = MagicMock()
    found.scalar_one_or_none.side_effect = [None, row]
    db = MagicMock(execute=AsyncMock(return_value=found), delete=AsyncMock(), commit=AsyncMock())
    http = _http(api, db)
    path = "/model-usage/7f3c6f0e-0000-4000-8000-000000000001"

    refused = [http.delete(path, headers=headers) for headers in ({}, {"X-API-Key": API_KEY})]
    assert [answer.status_code for answer in refused] == [403, 403]  # the standard key is not enough
    db.execute.assert_not_awaited()

    admin = {"X-API-Key": ADMIN_KEY}
    assert http.delete(path, headers=admin).status_code == 404  # reached the route: no such row
    assert http.delete(path, headers=admin).json() == {"deleted": True, "id": path.rsplit("/", 1)[1]}
    db.delete.assert_awaited_once_with(row)


def _mounted(router) -> set[tuple[str, str]]:
    return {(method, route.path) for route in router.routes for method in route.methods}


def test_main_mounts_the_delete_route_with_the_admin_key(api):
    assert _mounted(api.routes.admin_router) == {("DELETE", "/model-usage/{usage_id}")}
    assert "DELETE" not in {method for method, _ in _mounted(api.routes.router)}

    main = ast.parse((Path(api.routes.__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8"))
    mounts = [
        ast.unparse(node) for node in ast.walk(main)
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "include_router"
        and node.args and getattr(node.args[0], "id", "").startswith("model_usage_")
    ]
    assert mounts == [
        "app.include_router(model_usage_router, dependencies=_api_deps)",
        "app.include_router(model_usage_admin_router, dependencies=_admin_deps)",
    ]


# ── The dashboard's average ──────────────────────────────────────────────────

def test_stats_average_is_the_duration_of_one_provider_request(api):
    totals = MagicMock(total_requests=4, total_tokens=30, input_tokens=20, output_tokens=10, total_cost=0)
    totals.avg_latency = 1234.6
    answers = [MagicMock(), MagicMock(), MagicMock()]
    answers[0].one.return_value = totals
    answers[1].scalar.return_value = 3
    answers[2].all.return_value = [("some-alias", "some-provider", None, 4, 20, 10, 0, 1234.6)]
    db = MagicMock(execute=AsyncMock(side_effect=answers))

    body = _http(api, db).get("/model-usage/stats", headers={"X-API-Key": API_KEY}).json()

    assert body["avg_latency_ms"] == 1234 and body["total_requests"] == 4
    assert body["by_model"][0]["avg_latency"] == 1234
    assert body["by_model"][0]["response_model"] is None
    average = (
        "coalesce(avg(aria_data.model_usage.latency_ms) FILTER "
        f"(WHERE aria_data.model_usage.call_kind IN {REQUEST_KINDS_SQL}), 0) AS avg_latency"
    )
    for call in (db.execute.await_args_list[0], db.execute.await_args_list[2]):
        compiled = call.args[0].compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
        assert average in " ".join(str(compiled).split())
    # A row that is not a provider request (ws_turn, not_sent, quota_refused, sentiment, external)
    # is in no count of requests and in no success rate; a row without a kind still counts.
    counted = f"aria_data.model_usage.call_kind IS NULL OR aria_data.model_usage.call_kind IN {REQUEST_KINDS_SQL}"
    totals_sql, success_sql, by_model_sql = (
        " ".join(str(call.args[0].compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})).split())
        for call in db.execute.await_args_list
    )
    assert f"count(aria_data.model_usage.id) FILTER (WHERE {counted}) AS total_requests" in totals_sql
    assert f"count(aria_data.model_usage.id) FILTER (WHERE {counted}) AS requests" in by_model_sql
    assert f"AND ({counted}) AND aria_data.model_usage.success IS true" in success_sql
