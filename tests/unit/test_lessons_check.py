"""Read-only lessons/check behavior with synthetic lesson rows."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql


_UNRESOLVED = "unresolved — needs investigation"
_DERIVED_UNRESOLVED = "No resolution recorded yet."


def _lesson(resolution: str, effectiveness: float, ident: str):
    return SimpleNamespace(
        id=ident,
        error_type="TimeoutError",
        skill_name="api_client",
        resolution=resolution,
        effectiveness=effectiveness,
        to_dict=lambda: {
            "id": ident,
            "error_type": "TimeoutError",
            "skill_name": "api_client",
            "resolution": resolution,
            "effectiveness": effectiveness,
        },
    )


@pytest.fixture
def check_lessons(monkeypatch):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.delitem(sys.modules, "routers.lessons", raising=False)
    import routers.lessons as lessons
    from deps import get_db

    class Session:
        def __init__(self, rows):
            self.rows = rows
            self.statement = None

        async def execute(self, stmt):
            compiled = stmt.compile(dialect=postgresql.dialect())
            self.statement = (str(compiled), dict(compiled.params))
            # Model the database predicate using synthetic rows; ordering and the
            # five-row limit are still asserted through the endpoint response.
            eligible = [
                row for row in self.rows
                if row.resolution.strip()
                and row.resolution.strip().casefold() != _UNRESOLVED.casefold()
                and not row.resolution.strip().casefold().startswith(_DERIVED_UNRESOLVED.casefold())
            ]
            eligible.sort(key=lambda row: row.effectiveness, reverse=True)
            result = MagicMock()
            result.scalars.return_value.all.return_value = eligible[:5]
            return result

    def _get(rows, fail=False):
        session = Session(rows)

        async def _db():
            if fail:
                raise RuntimeError("synthetic database failure")
            yield session

        app = FastAPI()
        app.include_router(lessons.router)
        app.dependency_overrides[get_db] = _db
        client = TestClient(app, raise_server_exceptions=False)
        response = client.get("/lessons/check", params={"error_type": "TimeoutError"})
        return response, session

    return _get


def test_check_excludes_both_unresolved_placeholders(check_lessons):
    response, session = check_lessons([
        _lesson(_UNRESOLVED, 1.0, "manual-unresolved"),
        _lesson(f"{_DERIVED_UNRESOLVED} Derived from repeated failures.", 0.0, "derived-unresolved"),
        _lesson("   ", 0.9, "blank"),
    ])

    assert response.status_code == 200
    assert response.json() == {"lessons": [], "has_resolution": False}
    sql, params = session.statement
    assert "lower(trim" in sql
    assert _UNRESOLVED in params.values()
    assert any(str(value).startswith(f"{_DERIVED_UNRESOLVED.lower()}%") for value in params.values())


def test_check_returns_a_recorded_resolution_with_existing_response_shape(check_lessons):
    response, _ = check_lessons([_lesson("Restart the service after its configuration is corrected.", 0.6, "resolved")])

    assert response.status_code == 200
    assert response.json() == {
        "lessons": [{
            "id": "resolved",
            "error_type": "TimeoutError",
            "skill_name": "api_client",
            "resolution": "Restart the service after its configuration is corrected.",
            "effectiveness": 0.6,
        }],
        "has_resolution": True,
    }


def test_check_does_not_let_high_ranked_placeholders_mask_a_resolution(check_lessons):
    rows = [_lesson(_UNRESOLVED, 1.0, f"unresolved-{i}") for i in range(6)]
    rows.append(_lesson("Use the documented fallback after the timeout.", 0.2, "resolved"))

    response, _ = check_lessons(rows)

    assert response.status_code == 200
    body = response.json()
    assert body["has_resolution"] is True
    assert [lesson["id"] for lesson in body["lessons"]] == ["resolved"]


def test_check_preserves_database_error_behavior(check_lessons):
    response, _ = check_lessons([], fail=True)

    assert response.status_code == 500


def test_bug_fix_prompt_reads_recorded_resolutions_as_advisory():
    from aria_skills.pipeline_executor import resolve_templates

    root = Path(__file__).resolve().parents[2]
    pipeline = yaml.safe_load((root / "aria_skills/pipelines/bug_fix.yaml").read_text())
    prompt = next(step for step in pipeline["steps"] if step["name"] == "analyze_error")["params"]["prompt"]
    rendered = resolve_templates(
        {"prompt": prompt},
        {"check_lessons": {"lessons": [{"resolution": "Use the documented fallback."}]}},
    )["prompt"]

    assert "Use the documented fallback." in rendered
    assert "advisory" in rendered
    assert "counts alone do not establish a cause" in rendered
