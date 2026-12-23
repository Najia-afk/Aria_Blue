"""browser__search: open interfaces are asked side by side, and one that is silent costs only itself."""
import asyncio
import json

import httpx
import pytest

from aria_skills.browser import open_search

ANSWERS = {
    "en.wikipedia.org": {"query": {"search": [{"title": "Winter", "pageid": 7, "snippet": "<span>Cold</span> &amp; snow", "timestamp": "2026-01-02T00:00:00Z"}]}},
    "api.crossref.org": {"message": {"items": [{"title": ["Snow <i>cover</i>"], "URL": "https://doi.org/1", "issued": {"date-parts": [[2025, 3]]}}]}},
    "hn.algolia.com": {"hits": [{"title": "Local models", "objectID": "9", "points": 5, "created_at": "2026-02-03T01:02:03Z"}]},
}


def _transport(news=None, seen=None):
    def answer(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if request.url.host == "api.gdeltproject.org":
            return news.pop(0)
        return httpx.Response(200, json=ANSWERS[request.url.host])
    return httpx.MockTransport(answer)


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch):
    async def at_once(_seconds):
        return None
    monkeypatch.setattr(open_search.asyncio, "sleep", at_once)


def _ask(*args, **kwargs):
    return asyncio.run(open_search.search(*args, **kwargs))


def test_all_asks_encyclopedia_and_news_and_waits_once_when_told_to_slow_down():
    seen = []
    news = [httpx.Response(429), httpx.Response(200, text=json.dumps({"articles": [
        {"title": "Snow in the Alps", "url": "https://news.example/a", "domain": "news.example", "seendate": "20261222T101500Z"}]}))]
    found = _ask("winter snow in Switzerland", transport=_transport(news, seen))
    assert [(row["source"], row["title"], row["date"]) for row in found["results"]] == [
        ("encyclopedia", "Winter", "2026-01-02"), ("news", "Snow in the Alps", "2026-12-22")]
    assert found["results"][0]["text"] == "Cold & snow" and found["results"][0]["url"] == "https://en.wikipedia.org/?curid=7"
    assert "no_answer" not in found and all("AriaBlue" in request.headers["User-Agent"] for request in seen)


def test_a_source_that_is_silent_is_named_and_the_others_stay():
    found = _ask("winter", transport=_transport([httpx.Response(200, text="Your query was too short")]))
    assert [row["source"] for row in found["results"]] == ["encyclopedia"] and "too short" in found["no_answer"]["news"]


def test_science_and_tech_are_asked_by_name():
    assert _ask("snow", where="science", transport=_transport())["results"][0] == {
        "source": "science", "title": "Snow cover", "url": "https://doi.org/1", "text": "", "date": "2025-3"}
    assert _ask("models", where="tech", transport=_transport())["results"][0]["url"] == "https://news.ycombinator.com/item?id=9"
    with pytest.raises(ValueError, match="where"):
        _ask("x", where="google")
