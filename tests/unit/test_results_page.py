"""The page of finished results: what the API lists, and what a browser shows and keeps as read.

The documents are synthetic files below a temporary root; the tickets are plain objects.
"""
import asyncio
import json
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

pytest.importorskip("flask")
pytest.importorskip("requests")

from tests.unit.test_soul_and_swarm_pages import browser, dashboard, open_page, page  # noqa: E402, F401

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def results(monkeypatch, tmp_path):
    """The router with real models and a storage root of its own; other tests leave a stub of the database."""
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    for name in ("routers.results", "routers.tickets", "routers.goals", "ticket_evidence", "ticket_mirror", "tickets_migrate", "deps"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    from routers import artifacts
    from routers import results as router

    monkeypatch.setattr(artifacts, "ARIA_MEMORIES_PATH", tmp_path)
    monkeypatch.setattr(router.workspace_history, "last_authors", lambda root, paths: dict.fromkeys(paths, "creator"))
    return router


def _write(root, path, text):
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(text)


def _ticket(name, days, **more):
    return SimpleNamespace(id=uuid.uuid4(), ticket_id=name, title=f"Title of {name}", met_by="aria", assigned_to=None,
                           completed_at=NOW - timedelta(days=days), **more)


def _listed(router, tickets, events=(), checks=(), **query):
    class Db:
        async def execute(self, statement):
            sql, answer = str(statement), MagicMock()
            answer.scalars.return_value.all.return_value = tickets
            answer.all.return_value = list(events) if "ticket_events.event" in sql else list(checks)
            return answer

    request = SimpleNamespace(headers={})
    query = {"kind": None, "limit": 30, "offset": 0, **query}
    return asyncio.run(router.list_results(request, db=Db(), **query))


def test_only_declared_results_are_listed_one_for_each_ticket_newest_first(results, tmp_path):
    own, named, logged, bare = _ticket("goal-1", 1), _ticket("goal-2", 2), _ticket("goal-3", 3), _ticket("goal-4", 4)
    _write(tmp_path, "tickets/goal-1-an-older-title/result.md", "# The vote\n\n**Date:** today\n\nFour proposals, in **one** page. More.\n")
    _write(tmp_path, "tickets/goal-1-an-older-title/notes.md", "# Working notes")
    _write(tmp_path, "research/first.md", "# First try")
    _write(tmp_path, "research/last.md", "No heading here, only a sentence that says it.\n")
    _write(tmp_path, "logs/work_cycle_2026-12-20_0100.json", "{}")
    _write(tmp_path, "logs/report.md", "# A log is no result")
    _write(tmp_path, "letters/hello.md", "# A letter")
    _write(tmp_path, "research/world_2026-12-21.md", "# World\n\nIt rained. https://example.org/rain\n")
    _write(tmp_path, "research/world_2026-12-20.md", "# World\n\nSomebody said so.\n")          # names no source
    events = [(named.id, NOW - timedelta(hours=3), {"path": "research/first.md", "agent": "analyst"}),
              (named.id, NOW - timedelta(hours=1), {"artifacts": ["research/last.md", "work/code.py"], "agent": "creator"}),
              (logged.id, NOW, {"path": "logs/report.md", "agent": "aria"})]
    tickets = [own, named, logged, bare]

    answer = _listed(results, tickets, events)
    by_path = {item["path"]: item for item in answer["items"]}
    # A letter is no result: it is on the page Soul & Identity.
    assert set(by_path) == {"tickets/goal-1-an-older-title/result.md", "research/last.md",
                            "research/world_2026-12-21.md"} and answer["total"] == 3
    assert [item["date"] for item in answer["items"]] == sorted((item["date"] for item in answer["items"]), reverse=True)
    vote = by_path["tickets/goal-1-an-older-title/result.md"]
    assert (vote["title"], vote["summary"], vote["ticket_id"], vote["agent"]) == (
        "The vote", "Four proposals, in one page.", "goal-1", "aria")
    last = by_path["research/last.md"]
    assert (last["title"], last["summary"], last["agent"]) == (
        "Title of goal-2", "No heading here, only a sentence that says it.", "creator")
    news = by_path["research/world_2026-12-21.md"]
    assert news["agent"] == "creator" and news["ticket_id"] is None
    assert [item["kind"] for item in _listed(results, tickets, events, kind="news")["items"]] == ["news"]
    assert len(_listed(results, tickets, events, limit=1, offset=1)["items"]) == 1


ITEMS = [
    {"kind": "ticket", "path": "tickets/goal-1-vote/result.md", "title": "The next vote <b>in one page</b>", "summary": "Four proposals.",
     "ticket_id": "goal-1", "ticket_title": "Explain the vote", "agent": "creator", "date": "2026-12-22T10:00:00+00:00", "version": 5},
    {"kind": "news", "path": "research/world_2026-12-20.md", "title": "The world", "summary": None,
     "ticket_id": None, "ticket_title": None, "agent": "aria", "date": "2026-12-20T10:00:00+00:00", "version": 7},
]


def test_the_page_shows_the_results_opens_one_sanitised_and_remembers_what_was_read(page, dashboard, monkeypatch):
    monkeypatch.setenv("USER_DISPLAY_NAME", "Robin <i>")
    dashboard.api["/results"] = {"items": ITEMS, "total": 2, "limit": 30, "offset": 0, "kinds": ["ticket", "news"]}
    dashboard.api["/artifacts/tickets/goal-1-vote/result.md"] = {
        "content": "# The vote\n\n<img src=x onerror=\"window.hit=1\"><script>window.hit=1</script>[source](https://example.org) [bad](javascript:hit)"}
    seen = open_page(page, dashboard, "/results", "dark")
    page.wait_for_selector(".result")
    assert page.locator("h1").text_content() == "📖 For Robin <i>"
    assert page.locator(".result.unread").count() == 2
    assert page.locator(".result-title").all_text_contents() == ["The next vote <b>in one page</b>", "The world"]
    assert page.locator('.result a[href="/tickets/goal-1"]').text_content() == "Ticket: Explain the vote"

    page.locator(".result-title").first.click()
    page.wait_for_selector("#result-text a")
    assert page.evaluate("window.hit") is None and page.locator("#result-text script").count() == 0
    assert page.locator("#result-text [onerror]").count() == 0
    assert not page.locator("#result-text a[href^='javascript']").count()
    page.locator("#result-dialog button").click()
    assert page.locator(".result.unread").count() == 1
    assert json.loads(page.evaluate("localStorage.getItem('aria_results_read')")) == {"tickets/goal-1-vote/result.md": 5}

    page.locator("#results-unread").check()
    assert page.locator(".result-title").all_text_contents() == ["The world"]
    page.locator("#results-all-read").click()
    assert page.locator(".result").count() == 0 and "0 unread" in page.locator("#results-status").text_content()
    dashboard.api["/results"]["items"] = [{**ITEMS[0], "version": 6}, ITEMS[1]]     # written again: unread again
    page.reload()
    page.wait_for_selector(".result")
    assert page.locator(".result.unread").count() == 1
    assert seen.errors == []


def test_the_page_is_in_the_work_menu_and_names_nobody_without_the_setting(dashboard, monkeypatch):
    monkeypatch.delenv("USER_DISPLAY_NAME", raising=False)
    html = dashboard.client.get("/results").get_data(as_text=True)
    assert "<h1>📖 Results to read</h1>" in html
    assert re.search(r'href="/results"[^>]*>\s*📖 Results to read', html)
