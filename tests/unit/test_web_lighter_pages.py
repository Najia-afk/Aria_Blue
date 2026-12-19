"""S-192: pages poll through one poller that slows down in a hidden tab, and ask for a page of rows.

Read from the sources and from the rendered page: which timer a page starts and what it asks the
API for. What a browser does with the poller is not run here.
"""
import re

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_soul_and_swarm_pages import ROOT, STANDARD, STATIC, dashboard  # noqa: E402, F401

TEMPLATES = ROOT / "src" / "web" / "templates"
# The pages Review 5 lists as polling with the tab open.
POLLING = ["engine_agents.html", "engine_agents_mgmt.html", "memory_graph.html", "skill_graph.html", "sentiment.html",
           "working_memory.html", "memory_cache.html", "model_usage.html", "sessions.html", "models.html",
           "operations.html", "engine_health.html", "index.html", "heartbeat.html", "sprint_board.html"]
# Timers that stay as they were: the chat's socket ping and its local list filter, and the board
# refresh that already skips a hidden tab.
OWN_TIMERS = {"engine_chat.html": 2, "sprint_board.html": 1}


def _source(name):
    return (TEMPLATES / name).read_text(encoding="utf-8")


def test_every_polling_page_polls_through_the_one_poller():
    timers = {page.name: page.read_text(encoding="utf-8").count("setInterval(") for page in TEMPLATES.glob("*.html")}
    assert {name: count for name, count in timers.items() if count} == OWN_TIMERS
    assert [name for name in POLLING if "pollWhenVisible(" not in _source(name)] == []
    # A page that stops its polling stops it through the poller too.
    assert "stopPolling(refreshInterval)" in _source("engine_health.html")


def test_the_poller_is_written_once_and_slows_down_in_a_hidden_tab():
    utils = (STATIC / "js" / "utils.js").read_text(encoding="utf-8")
    assert utils.count("function pollWhenVisible(") == 1 and utils.count("setInterval(") == 1
    [every] = re.findall(r"const HIDDEN_POLL_EVERY = (\d+);", utils)
    assert int(every) > 1 and "document.hidden && ++poll.missed < HIDDEN_POLL_EVERY" in utils
    assert "addEventListener('visibilitychange'" in utils


def test_the_sentiment_page_asks_for_its_large_answer_less_often_than_for_its_score():
    page = _source("sentiment.html")
    [history] = re.findall(r"const HISTORY_POLL_MS = ([\d_]+);", page)
    assert "pollWhenVisible(loadScore, 30_000);" in page and "pollWhenVisible(loadSentiment, HISTORY_POLL_MS);" in page
    assert int(history.replace("_", "")) > 30_000


def test_the_memory_library_asks_for_one_page_of_rows(dashboard):
    html = dashboard.client.get("/memory-library").get_data(as_text=True)
    assert "new URLSearchParams({limit: libraryState.pageSize, page," in html and "/files/memories?${query}" in html
    # The whole tree is no longer fetched and cut in the page.
    assert "files.slice(" not in html and "/files/memories`)" not in html
    # The page of files goes through the proxy with the standard key.
    assert dashboard.client.get("/api/files/memories?limit=40&page=2&q=notes&collection=memory").status_code == 200
    [call] = dashboard.sent
    assert call["url"].endswith("/files/memories") and call["headers"].get("X-API-Key") == STANDARD
