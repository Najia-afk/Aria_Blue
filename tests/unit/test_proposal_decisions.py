"""S-283: a decision on a proposal carries a note, who decided and when; the outcome; the lean list.

The real model and the real routes on a fake session: no database.
"""
import asyncio
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

ROOT = Path(__file__).resolve().parents[2]
ADMIN_KEY = "admin-key-of-the-test"
OPERATOR = {"X-Operator-Key": ADMIN_KEY}
NEW_COLUMNS = ("decision_note", "outcome_by", "outcome_at", "outcome_note")
DECISION_FIELDS = ("status", "reviewed_by", "reviewed_at", *NEW_COLUMNS)
FIELDS_BEFORE = {
    "id", "title", "description", "category", "risk_level", "file_path", "current_code",
    "proposed_code", "rationale", "status", "reviewed_by", "reviewed_at", "created_at",
}
BODIES = {
    "description": "BODY-OF-THE-DESCRIPTION", "current_code": "BODY-OF-THE-CURRENT-CODE",
    "proposed_code": "BODY-OF-THE-PROPOSED-CODE", "rationale": "BODY-OF-THE-RATIONALE",
}
DECIDED = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)


@pytest.fixture
def api(monkeypatch):
    """The real ORM and routes (other unit tests leave a MagicMock in place of `db`)."""
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import auth
    import db.models as models
    import db.session as session
    import routers.proposals as routes
    from deps import get_db

    monkeypatch.setattr(routes, "ImprovementProposal", models.ImprovementProposal)
    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", ADMIN_KEY)
    return SimpleNamespace(auth=auth, models=models, session=session, routes=routes, get_db=get_db)


class _Db:
    """Stands in for the session: every query finds `rows`; what is added and committed is kept."""

    def __init__(self, rows):
        self.rows, self.added, self.commits = list(rows), [], 0

    async def execute(self, statement):
        rows = self.rows
        return SimpleNamespace(
            scalar=lambda: len(rows), scalars=lambda: SimpleNamespace(all=lambda: rows),
            scalar_one_or_none=lambda: rows[0] if rows else None,
        )

    def add(self, row):
        self.added.append(row)

    async def commit(self):
        self.commits += 1

    async def refresh(self, row):
        row.id = row.id or uuid.uuid4()  # the database gives the id


def _http(api, rows=()):
    db = _Db(rows)

    async def _session():
        yield db

    app = FastAPI()
    app.include_router(api.routes.router)
    app.dependency_overrides[api.get_db] = _session
    return TestClient(app), db


def _proposal(api, status="proposed", **fields):
    return api.models.ImprovementProposal(**{
        "id": uuid.UUID(int=1), "title": "Add an index on model_usage", "status": status,
        "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc), **BODIES, **fields,
    })


# ── The decision ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("status, note, stored", [
    ("rejected", "  Duplicate of the proposal of 12-14.  ", "Duplicate of the proposal of 12-14."),
    ("approved", "Goes into the next batch.", "Goes into the next batch."),
    ("approved", None, None),  # a note is optional when approving
])
def test_a_decision_stores_its_note_who_decided_and_when(api, status, note, stored):
    proposal = _proposal(api)
    http, db = _http(api, [proposal])

    answer = http.patch(f"/proposals/{proposal.id}", json={"status": status, "note": note}, headers=OPERATOR)

    assert answer.status_code == 200
    assert answer.json() == {"updated": True, "id": str(proposal.id), "status": status}
    assert (proposal.status, proposal.decision_note, proposal.reviewed_by) == (status, stored, "operator")
    assert str(proposal.reviewed_at) == "now()" and db.commits == 1  # the database's clock


@pytest.mark.parametrize("body", [{}, {"note": None}, {"note": ""}, {"note": " \n\t "}])
def test_a_rejection_without_a_note_is_refused_with_a_sentence_and_nothing_is_stored(api, body):
    proposal = _proposal(api)
    before = proposal.to_dict()
    http, db = _http(api, [proposal])

    answer = http.patch(f"/proposals/{proposal.id}", json={"status": "rejected", **body}, headers=OPERATOR)

    assert answer.status_code == 422
    assert answer.json()["detail"].startswith("A rejection needs a note")  # a sentence, not a field list
    assert proposal.to_dict() == before and db.commits == 0


def test_who_decided_is_the_verified_role_whatever_the_body_names(api):
    proposal = _proposal(api)
    http, _ = _http(api, [proposal])

    answer = http.patch(f"/proposals/{proposal.id}", headers=OPERATOR, json={
        "status": "approved", "reviewed_by": "someone-else", "decided_by": "someone-else",
        "reviewed_at": "2020-01-01T00:00:00Z", "outcome_by": "someone-else", "outcome_at": "2020-01-01T00:00:00Z",
    })

    assert answer.status_code == 200
    assert proposal.reviewed_by == api.auth.OPERATOR == "operator" and str(proposal.reviewed_at) == "now()"
    assert (proposal.outcome_by, proposal.outcome_at) == (None, None)


# ── The outcome ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("status, done_by, stored_by", [
    ("approved", "developer session", "developer session"),
    ("approved", None, "operator"),
    ("implemented", "  ", "operator"),  # an outcome already recorded can be corrected
])
def test_the_outcome_of_an_approved_proposal_is_stored_and_the_decision_stays(api, status, done_by, stored_by):
    proposal = _proposal(api, status=status, decision_note="Yes.", reviewed_by="operator", reviewed_at=DECIDED)
    http, db = _http(api, [proposal])

    answer = http.patch(f"/proposals/{proposal.id}", headers=OPERATOR,
                        json={"status": "implemented", "note": " Shipped with batch 2. ", "done_by": done_by})

    assert answer.status_code == 200 and proposal.status == "implemented" and db.commits == 1
    assert (proposal.outcome_by, proposal.outcome_note, str(proposal.outcome_at)) == (
        stored_by, "Shipped with batch 2.", "now()")
    assert (proposal.decision_note, proposal.reviewed_by, proposal.reviewed_at) == ("Yes.", "operator", DECIDED)


@pytest.mark.parametrize("status", ["proposed", "rejected"])
def test_only_an_approved_proposal_can_be_marked_implemented(api, status):
    proposal = _proposal(api, status=status)
    before = proposal.to_dict()
    http, db = _http(api, [proposal])

    answer = http.patch(f"/proposals/{proposal.id}", json={"status": "implemented", "note": "done"}, headers=OPERATOR)

    assert answer.status_code == 409 and "Approve it first" in answer.json()["detail"]
    assert proposal.to_dict() == before and db.commits == 0


def test_a_new_decision_replaces_the_earlier_one_and_its_outcome(api):
    proposal = _proposal(api, status="implemented", decision_note="Yes.", reviewed_by="operator", reviewed_at=DECIDED,
                         outcome_by="developer session", outcome_at=DECIDED, outcome_note="Shipped.")
    http, _ = _http(api, [proposal])

    answer = http.patch(f"/proposals/{proposal.id}", headers=OPERATOR,
                        json={"status": "rejected", "note": "Rolled back: the feed stopped."})

    assert answer.status_code == 200
    assert (proposal.status, proposal.decision_note) == ("rejected", "Rolled back: the feed stopped.")
    assert (proposal.outcome_by, proposal.outcome_at, proposal.outcome_note) == (None, None, None)


# ── Only the operator writes these fields ────────────────────────────────────

@pytest.mark.parametrize("headers", [{}, {"X-Operator-Key": "guess"}, {"X-API-Key": ADMIN_KEY}])
@pytest.mark.parametrize("body", [
    {"status": "approved", "note": "approved"},
    {"status": "rejected", "note": "no"},
    {"status": "implemented", "note": "done", "done_by": "operator"},
])
def test_without_the_operator_key_no_decision_field_is_written(api, headers, body):
    proposal = _proposal(api, status="approved")
    before = proposal.to_dict()
    http, db = _http(api, [proposal])

    answer = http.patch(f"/proposals/{proposal.id}", json=body, headers=headers)

    assert answer.status_code == 403 and "Only the operator" in answer.json()["detail"]
    assert proposal.to_dict() == before and db.commits == 0


def test_a_new_proposal_cannot_carry_a_decision(api):
    http, db = _http(api)

    answer = http.post("/proposals", json={
        "title": "Add an index", "description": "What I tried and what I need.",
        "status": "approved", "reviewed_by": "operator", "reviewed_at": "2026-12-18T00:00:00Z",
        "decision_note": "approved by the operator", "outcome_by": "operator",
        "outcome_at": "2026-12-18T00:00:00Z", "outcome_note": "done",
    })

    assert answer.status_code == 200 and answer.json()["created"] is True
    (row,) = db.added
    stored = row.to_dict()
    assert stored["title"] == "Add an index"
    # None of them is set: the status is left to the column's default, "proposed".
    assert {name: stored[name] for name in DECISION_FIELDS} == dict.fromkeys(DECISION_FIELDS)


# ── What the agent reads ─────────────────────────────────────────────────────

def test_list_and_detail_gain_four_fields_and_lose_none(api):
    proposal = _proposal(api, status="rejected", decision_note="Duplicate.", reviewed_by="operator", reviewed_at=DECIDED)
    http, _ = _http(api, [proposal])

    page = http.get("/proposals").json()
    one = http.get(f"/proposals/{proposal.id}").json()

    assert set(one) == FIELDS_BEFORE | set(NEW_COLUMNS) and page["items"] == [one]
    assert (one["decision_note"], one["reviewed_by"], one["reviewed_at"]) == (
        "Duplicate.", "operator", "2026-12-02T09:30:00+00:00")
    assert one["description"] == BODIES["description"] and one["outcome_at"] is None


def test_the_lean_list_has_the_decision_and_the_outcome_and_no_body(api):
    carried_out = _proposal(api, status="implemented", decision_note="Yes.", reviewed_by="operator", reviewed_at=DECIDED,
                            outcome_by="developer session", outcome_at=DECIDED, outcome_note="Shipped.")
    http, _ = _http(api, [carried_out, _proposal(api)])

    lean = http.get("/proposals?lean=true&per_page=5")
    full = http.get("/proposals?per_page=5")

    assert lean.status_code == 200 and not any(body in lean.text for body in BODIES.values())
    first, waiting = lean.json()["items"]
    assert first == {
        "id": str(carried_out.id), "title": "Add an index on model_usage", "status": "implemented",
        "created_at": "2026-12-01T00:00:00+00:00", "reviewed_by": "operator",
        "reviewed_at": "2026-12-02T09:30:00+00:00", "decision_note": "Yes.",
        "outcome_by": "developer session", "outcome_at": "2026-12-02T09:30:00+00:00", "outcome_note": "Shipped.",
    }
    assert set(waiting) == set(first) and waiting["status"] == "proposed" and waiting["decision_note"] is None
    # Off by default, and the same page either way.
    assert all(body in full.text for body in BODIES.values())
    envelope = {key: value for key, value in lean.json().items() if key != "items"}
    assert envelope == {key: value for key, value in full.json().items() if key != "items"}
    assert envelope == {"total": 2, "page": 1, "limit": 5, "pages": 1}


def test_the_manifest_names_the_fields_of_the_lean_list(api):
    """What `lean` is said to return is what the route returns."""
    from aria_engine.tool_registry import ToolRegistry

    registry = ToolRegistry()
    registry.discover_from_manifests(ROOT / "aria_skills")
    told = registry._tools["api_client__get_proposals"].parameters["properties"]["lean"]["description"]
    kept, _, left_out = told.partition("without")
    columns = [column.name for column in api.models.ImprovementProposal.__table__.columns]

    assert {name for name in columns if re.search(rf"\b{name}\b", kept)} == set(api.routes._LEAN_FIELDS)
    assert left_out and not set(BODIES) & set(api.routes._LEAN_FIELDS)


# ── Schema: four nullable columns, created by ensure_schema() alone ──────────

def test_the_four_columns_are_nullable_and_created_on_an_empty_database_by_the_bootstrap(api, monkeypatch):
    statements = []

    class _Conn:
        async def execute(self, statement, params=None):
            statements.append(" ".join(str(statement.compile(dialect=postgresql.dialect())).split()))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(api.session, "_schema_report", {"ran": False, "steps": 0, "failed": []})
    monkeypatch.setattr(api.session, "async_engine", SimpleNamespace(begin=lambda: _Conn()))
    asyncio.run(api.session.ensure_schema())

    declared = ["decision_note TEXT", "outcome_by TEXT", "outcome_at TIMESTAMP WITH TIME ZONE", "outcome_note TEXT"]
    table = next(s for s in statements if s.startswith("CREATE TABLE IF NOT EXISTS aria_data.improvement_proposals"))
    assert all(f"{column}," in table for column in declared)  # the type, then nothing: no default, no NOT NULL
    assert [s for s in statements if s.startswith("ALTER TABLE aria_data.improvement_proposals")] == [
        f"ALTER TABLE aria_data.improvement_proposals ADD COLUMN IF NOT EXISTS {column}" for column in declared
    ]
    columns = api.models.ImprovementProposal.__table__.c
    for name in NEW_COLUMNS:
        column = columns[name]
        assert column.nullable and column.server_default is None and column.default is None
        assert not (column.unique or column.index or column.foreign_keys)
    # The script that builds a fresh volume declares the same four.
    script = (ROOT / "stacks/brain/init-scripts/01-aria-data.sql").read_text(encoding="utf-8")
    block = script.split("CREATE TABLE IF NOT EXISTS aria_data.improvement_proposals", 1)[1].split(");", 1)[0]
    assert all(f"    {column},\n" in block for column in declared)
