"""The door for a code editor: who gets in, and what of a conversation reaches Aria."""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException


@pytest.fixture
def editor(monkeypatch):
    import auth
    from routers import editor

    monkeypatch.setattr(auth, "ARIA_API_KEY", "the-key")
    monkeypatch.setenv("ARIA_EDITOR_ACCESS", "true")
    return editor


def knock(editor, **headers):
    try:
        asyncio.run(editor.require_editor(SimpleNamespace(headers={name.replace("_", "-"): value for name, value in headers.items()})))
    except HTTPException as refused:
        return refused.status_code
    return 200


def test_who_gets_in(editor, monkeypatch):
    from aria_skills.turn_identity import AGENT_HEADER

    assert knock(editor, authorization="Bearer the-key") == knock(editor, x_api_key="the-key", authorization="Bearer none") == 200
    assert knock(editor) == knock(editor, authorization="Bearer wrong") == knock(editor, authorization="the-key") == 401
    assert knock(editor, authorization="Bearer the-key", origin="https://a-page.example") == 403
    assert knock(editor, **{"authorization": "Bearer the-key", AGENT_HEADER: "creator"}) == 403
    monkeypatch.setenv("ARIA_EDITOR_ACCESS", "false")
    assert knock(editor, authorization="Bearer the-key") == 404


def test_what_the_server_says_about_her_runs(editor):
    def ran(*codes):
        return editor._lab_record([{"name": "browser__open", "content": "{}"}] + [
            {"name": "sandbox__run_code", "content": '{"success": true, "data": {"exit_code": %s}}' % code} for code in codes])

    assert "untested" in ran() and "untested" in editor._lab_record(None)
    assert "2 run(s)" in ran(1, 0) and "without an error" in ran(1, 0)
    assert "not working yet" in ran(0, 1) and "not working yet" in editor._lab_record([{"name": "sandbox__run_code", "content": "refused"}])


def test_what_of_a_conversation_reaches_her(editor):
    def read(*said):
        return editor._conversation([editor.ChatMessage(role=role, content=content) for role, content in said])

    before, question, mark = read(
        ("system", "You have the tool edit_file."), ("user", "First"), ("assistant", None), ("tool", "output"), ("assistant", "Answer"),
        ("user", [{"type": "text", "text": "Second"}, {"type": "image_url", "image_url": {"url": "data:"}}]))
    assert before == [("user", "First"), ("assistant", "Answer")] and question == "Second\n[image_url left out]"
    assert mark == read(("user", "First"))[2] != read(("user", "Second"))[2]

    before, question, _ = read(*[("user", "x" * 25_000)] * 30, ("user", "file " * 30_000 + "What does it do?"))
    assert sum(len(words) for _, words in before) <= editor.HISTORY_CHARS + len(editor.CUT)
    assert question.startswith(editor.CUT) and question.endswith("What does it do?") and len(question) < 100_000

    for said in ([("system", "x")], [("user", "x"), ("assistant", "y")], [("user", "  ")]):
        with pytest.raises(HTTPException):
            read(*said)
