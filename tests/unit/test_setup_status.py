"""U-6: a status route says what is off for want of a local model. No database, no model, no network."""
from __future__ import annotations

import asyncio
import sys
from unittest.mock import MagicMock

import httpx
import pytest

from aria_engine import embeddings


@pytest.fixture
def status(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.delitem(sys.modules, "routers.setup_status", raising=False)
    import routers.setup_status as module
    return module


def test_the_embedding_function_says_what_it_last_saw(monkeypatch):
    for name, value in {"_last_failure": "", "_last_vector_at": float("-inf"), "_breaker_until": 0.0,
                        "_cold_start_spent": False}.items():
        monkeypatch.setattr(embeddings, name, value)
    monkeypatch.setattr(embeddings, "_memory_cache", lambda: None)
    assert embeddings.state()["state"] == "unknown"

    async def refuse(text, timeout, purpose):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(embeddings, "_request", refuse)
    with pytest.raises(embeddings.EmbeddingError):
        asyncio.run(embeddings.embed_text("hello"))
    seen = embeddings.state()
    assert seen["state"] == "off" and "could not be reached" in seen["reason"] and seen["retry_in_seconds"] > 0
    with pytest.raises(embeddings.EmbeddingError):  # the breaker answers: still off
        asyncio.run(embeddings.embed_text("hello"))
    assert embeddings.state()["state"] == "off"

    async def answer(text, timeout, purpose):
        return [0.1] * embeddings.get_embedding_dimensions()

    monkeypatch.setattr(embeddings, "_request", answer)
    monkeypatch.setattr(embeddings, "_breaker_until", 0.0)
    asyncio.run(embeddings.embed_text("hello"))
    assert embeddings.state() == {"state": "on", "reason": ""}


def test_the_line_names_what_is_off_and_is_empty_when_the_model_answers(status):
    off = {"state": "off", "reason": "the gateway could not be reached (ConnectError)"}
    said = status.degraded_answer(off, "semantic")
    assert said["degraded"] is True
    assert said["banner"] == "embeddings off: no recall, no semantic writes; sentiment: lexicon"
    assert said["embeddings"]["reason"] == off["reason"]
    assert status.degraded_answer(off, "auto")["sentiment"] == {"configured": "auto", "in_effect": "model, then lexicon"}
    for state in ("on", "unknown"):
        fine = status.degraded_answer({"state": state, "reason": ""}, "auto")
        assert fine["degraded"] is False and fine["banner"] == "" and fine["embeddings"]["effects"] == []
        assert fine["sentiment"]["in_effect"] == "auto"


def test_before_the_first_embedding_a_silent_model_server_counts_as_off(status, monkeypatch):
    asked = []

    def server(answers):
        async def probe():
            asked.append(answers)
            return answers
        return probe

    monkeypatch.setattr(status.embeddings, "state", lambda: {"state": "unknown", "reason": "not asked yet"})
    monkeypatch.setattr(status, "_model_server_answers", server(False))
    assert asyncio.run(status.embeddings_state()) == {"state": "off", "reason": "the local model server does not answer"}
    monkeypatch.setattr(status, "_model_server_answers", server(True))
    assert asyncio.run(status.embeddings_state())["state"] == "unknown"
    # What the embedding function saw is the answer: the server is not asked.
    monkeypatch.setattr(status.embeddings, "state", lambda: {"state": "on", "reason": ""})
    monkeypatch.setattr(status, "_model_server_answers", server(False))
    assert asyncio.run(status.embeddings_state())["state"] == "on" and asked == [False, True]


def test_the_route_is_served_behind_the_api_key():
    from pathlib import Path
    main = (Path(__file__).resolve().parents[2] / "src" / "api" / "main.py").read_text(encoding="utf-8")
    assert "app.include_router(setup_status_router, dependencies=_api_deps)" in main
    assert main.count("routers.setup_status import router as setup_status_router") == 1  # one import path since S-258


# ── U-11: the first-run guide ────────────────────────────────────────────────

ON = {"state": "on", "reason": ""}


def _doctor():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "scripts" / "aria_doctor.py"
    specification = importlib.util.spec_from_file_location("aria_doctor_for_setup", path)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def test_the_checklist_reads_the_report_the_doctor_wrote(status, tmp_path):
    found = [("FAIL", "DB_PASSWORD", "looks like a placeholder, not a key"),
             ("WARN", "ARIA_API_KEY", "empty: a new instance gets a generated value here"),
             ("OK", "DB_USER", "passed to aria-db")]
    report = tmp_path / status.DOCTOR_REPORT_NAME
    _doctor().write_report(report, found)
    [doctor, models, *_, hello] = status.setup_steps(status.read_doctor_report(str(tmp_path)), ON, True, str(tmp_path))
    assert doctor["done"] is False and doctor["detail"].startswith("1 FAIL (DB_PASSWORD), 1 WARN, checked 20")
    assert models["done"] is True and hello == {"id": "first_conversation", "label": "You have said hello",
                                                 "done": True, "detail": "", "href": "/chat/"}
    _doctor().write_report(report, found[1:])
    assert status.setup_steps(status.read_doctor_report(str(tmp_path)), ON, True, str(tmp_path))[0]["done"] is True

    for unreadable in ("{not json", "[]", '{"counts": {"FAIL": "none", "WARN": 0}}'):
        report.write_text(unreadable, encoding="utf-8")
        assert status.read_doctor_report(str(tmp_path)) is None
    assert status.read_doctor_report("") is None and status.read_doctor_report(str(tmp_path / "absent")) is None


def test_a_new_instance_is_told_what_is_left_and_a_running_one_is_not_called_empty(status, tmp_path):
    off = {"state": "off", "reason": "the local model server does not answer"}
    nothing = {"conversations": False, "activities": False, "goals": False}
    new = status.setup_answer(None, off, nothing, "")
    assert new["empty"] == {"home": True, "work": True}
    assert [step["id"] for step in new["steps"]] == ["doctor", "local_models", "allowance", "jobs", "first_conversation"]
    steps = {step["id"]: step for step in new["steps"]}
    assert steps["doctor"]["done"] is None and "ARIA_INSTANCE_PATH" in steps["doctor"]["detail"]
    assert steps["local_models"]["done"] is False and steps["local_models"]["detail"] == off["reason"]
    assert steps["first_conversation"]["done"] is False
    assert all(step["href"].startswith("/") for step in new["steps"] if step["href"])
    mounted = status.setup_answer(None, ON, nothing, str(tmp_path))["steps"][0]
    assert mounted["done"] is None and f"check --report instance/{status.DOCTOR_REPORT_NAME}" in mounted["detail"]

    everything = {"conversations": True, "activities": True, "goals": True}
    assert status.setup_answer(None, ON, everything, "")["empty"] == {"home": False, "work": False}
    # A store that could not be looked at is not called empty; a row anywhere settles it.
    assert status.setup_answer(None, ON, {"conversations": False, "activities": None, "goals": None}, "")["empty"] == \
        {"home": None, "work": None}
    assert status.setup_answer(None, ON, {"conversations": None, "activities": True, "goals": False}, "")["empty"] == \
        {"home": False, "work": True}


def test_a_store_is_looked_at_with_one_row_and_a_failure_is_unknown(status):
    from types import SimpleNamespace
    from sqlalchemy.dialects import postgresql

    class _Db:
        def __init__(self, row):
            self.row, self.sent = row, []

        async def execute(self, statement):
            self.sent.append(" ".join(str(statement.compile(dialect=postgresql.dialect())).split()))
            if isinstance(self.row, Exception):
                raise self.row
            return SimpleNamespace(first=lambda: self.row)

    held = _Db((1,))
    assert asyncio.run(status._has_rows(held, status.Goal)) is True
    assert "LIMIT" in held.sent[0] and "count(" not in held.sent[0].lower()
    assert asyncio.run(status._has_rows(_Db(None), status.Goal)) is False
    assert asyncio.run(status._has_rows(_Db(RuntimeError("no database")), status.Goal)) is None
