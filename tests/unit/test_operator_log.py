"""C-9: an action of the operator that has no ticket leaves one row, and the log is append-only.

Routers mounted as src/api/main.py mounts them, with the two dependencies of the operator log.
A stand-in for the session factory: no database.
"""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
API, ADMIN = {"X-API-Key": "api-key"}, {"X-API-Key": "admin-key"}
OPERATOR = {**API, "X-Operator-Key": "admin-key"}  # what the dashboard proxy adds to a goal or proposal change


class _Log:
    """Stands in for the session factory: the rows appended, in order."""

    def __init__(self):
        self.rows, self.away = [], False

    def __call__(self):
        if self.away:
            raise RuntimeError("database away")
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def add(self, row):
        self.rows.append((row.key_class, row.action, row.target))

    async def commit(self):
        pass


@pytest.fixture
def log(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import auth
    import db.session

    monkeypatch.setattr(auth, "ARIA_API_KEY", "api-key")
    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", "admin-key")
    store = _Log()
    monkeypatch.setattr(db.session, "AsyncSessionLocal", store)
    return store


@pytest.fixture
def http(log):
    import auth
    import operator_log

    standard, admin = APIRouter(), APIRouter()

    @standard.patch("/proposals/{proposal_id}")
    async def review(proposal_id: str, request: Request, refuse: bool = False):
        if refuse:
            raise HTTPException(409, "nothing was decided")
        operator_log.name_action(request, "proposal.approved", proposal_id)
        return {"updated": True}

    @standard.delete("/goals/{goal_id}")
    async def remove(goal_id: str):
        return {"deleted": True}

    @standard.get("/goals")
    async def read():
        return []

    @admin.post("/admin/services/{service_id}/{action}")
    async def control(service_id: str, action: str):
        return {"status": "ok"}

    @admin.get("/table-stats")
    async def stats():
        return []

    app = FastAPI()
    app.include_router(standard, dependencies=[Depends(auth.require_api_key), Depends(operator_log.log_operator_action)])
    app.include_router(admin, dependencies=[Depends(auth.require_admin_key), Depends(operator_log.log_admin_action)])
    return TestClient(app)


def test_what_the_operator_key_did_is_one_row_named_by_the_route_or_by_its_path(http, log):
    assert http.patch("/proposals/p-1", headers=OPERATOR).status_code == 200
    assert http.delete("/goals/g-1", headers=OPERATOR).status_code == 200

    assert log.rows == [
        ("operator", "proposal.approved", "p-1"),
        ("operator", "DELETE /goals/{goal_id}", "goal_id=g-1"),
    ]


def test_an_admin_route_is_one_row_with_its_key_class(http, log):
    assert http.post("/admin/services/aria-api/restart", headers=ADMIN).status_code == 200

    assert log.rows == [("admin", "POST /admin/services/{service_id}/{action}", "service_id=aria-api action=restart")]


@pytest.mark.parametrize("method, path, headers, status", [
    ("PATCH", "/proposals/p-1", API, 200),                                        # the agent's tools: no operator key
    ("DELETE", "/goals/g-1", {**API, "X-Operator-Key": "a guess"}, 200),          # a key that is not the operator's
    ("GET", "/goals", OPERATOR, 200),                                             # a read is not an action
    ("GET", "/table-stats", ADMIN, 200),
    ("PATCH", "/proposals/p-1?refuse=true", OPERATOR, 409),                       # the route did nothing
    ("POST", "/admin/services/aria-api/restart", API, 403),                       # refused before the route
    ("DELETE", "/goals/g-1", {"X-Operator-Key": "admin-key"}, 401),
])
def test_nothing_else_is_recorded(http, log, method, path, headers, status):
    assert http.request(method, path, headers=headers).status_code == status
    assert log.rows == []


def test_a_log_that_cannot_be_written_never_fails_the_operators_request(http, log, caplog):
    log.away = True

    assert http.patch("/proposals/p-1", headers=OPERATOR).json() == {"updated": True}
    assert "Operator action not recorded (/proposals/p-1): RuntimeError" in caplog.text


@pytest.mark.parametrize("headers, expected", [
    ({"X-Operator-Key": "admin-key", "X-API-Key": "api-key"}, "operator"),
    ({"X-API-Key": "admin-key"}, "admin"),
    ({"X-API-Key": "api-key"}, "api"),
    ({"X-API-Key": "a guess", "X-Operator-Key": "\u00e9"}, "none"),
    ({}, "none"),
])
def test_the_key_class_of_a_request(log, headers, expected):
    import auth

    assert auth.key_class(SimpleNamespace(headers=headers)) == expected


def test_a_key_of_other_characters_is_a_wrong_key_not_an_error(http, log):
    import auth

    odd = "cl\u00e9".encode("latin-1")  # as a header arrives: any byte, read as one character
    assert auth.is_operator_request(SimpleNamespace(headers={"X-Operator-Key": "cl\u00e9"})) is False
    assert asyncio.run(auth.validate_ws_api_key("cl\u00e9")) is False
    assert http.delete("/goals/g-1", headers={"X-API-Key": odd}).status_code == 401
    assert http.post("/admin/services/aria-api/restart", headers={"X-API-Key": odd}).status_code == 403
    assert http.delete("/goals/g-1", headers={**API, "X-Operator-Key": odd}).json() == {"deleted": True}
    assert log.rows == []


def test_a_caller_taken_for_the_operator_without_a_configured_key_leaves_a_row_with_its_real_key_class(log, monkeypatch):
    import auth
    import operator_log

    router = APIRouter()

    @router.patch("/proposals/{proposal_id}")
    async def review(proposal_id: str, request: Request):
        if not auth.is_operator_request(request):
            raise HTTPException(403, "operator only")
        return {"updated": True}

    @router.delete("/goals/{goal_id}")
    async def remove(goal_id: str):  # asks nobody who the caller is
        return {"deleted": True}

    app = FastAPI()
    app.include_router(router, dependencies=[Depends(auth.require_api_key), Depends(operator_log.log_operator_action)])
    http = TestClient(app)
    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", "")

    assert http.patch("/proposals/p-1", headers=API).status_code == 200
    assert http.delete("/goals/g-1", headers=API).status_code == 200
    assert log.rows == [("api", "PATCH /proposals/{proposal_id}", "proposal_id=p-1")]
    monkeypatch.setattr(auth, "ARIA_API_KEY", "")
    assert http.patch("/proposals/p-2").status_code == 200
    assert log.rows[1:] == [("none", "PATCH /proposals/{proposal_id}", "proposal_id=p-2")]
    monkeypatch.setattr(auth, "_IS_PRODUCTION", True)  # nobody is the operator there without a key
    assert http.patch("/proposals/p-3").status_code in (403, 503)
    assert len(log.rows) == 2


def test_no_key_configured_is_no_key_class(log, monkeypatch):
    import auth

    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", "")
    assert auth.key_class(SimpleNamespace(headers={"X-Operator-Key": "", "X-API-Key": "api-key"})) == "api"
    monkeypatch.setattr(auth, "ARIA_API_KEY", "")
    assert auth.key_class(SimpleNamespace(headers={"X-API-Key": "anything"})) == "none"


def test_the_log_is_append_only_by_code_and_every_router_list_ends_with_it():
    users = sorted(
        str(path.relative_to(ROOT)) for folder in ("src", "aria_engine", "aria_skills")
        for path in (ROOT / folder).rglob("*.py") if "OperatorAction" in path.read_text(encoding="utf-8", errors="ignore")
    )
    assert users == ["src/api/db/models.py", "src/api/operator_log.py"]
    writer = (ROOT / "src/api/operator_log.py").read_text()
    assert "db.add(OperatorAction(" in writer and not any(word in writer for word in ("update(", "delete(", "execute("))
    main = (ROOT / "src/api/main.py").read_text()
    assert "_api_deps = [Depends(require_api_key), Depends(log_operator_action)]" in main
    assert "_admin_deps = [Depends(require_admin_key), Depends(log_admin_action)]" in main


def test_a_review_and_a_deletion_of_a_proposal_name_their_action():
    source = (ROOT / "src/api/routers/proposals.py").read_text()
    assert 'name_action(request, f"proposal.{new_status}", str(proposal.id))' in source
    assert 'name_action(request, "proposal.deleted", proposal_id)' in source
