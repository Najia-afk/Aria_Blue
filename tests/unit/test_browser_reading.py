"""browser__snapshot: what a reader sees of a page, in one request, and a refusal that is called one."""
import asyncio
from types import SimpleNamespace

import pytest

from aria_skills import browser
from aria_skills.base import SkillConfig

NEWS = """<html><head><title>News &amp; views</title><script>var x = "hidden";</script></head><body>
<nav><a href="/menu">A long menu entry nobody wants to read</a></nav><h1>Today</h1>
<h2><a href="/story/1">The central bank keeps its key rate at zero</a></h2><a href="/s">Short</a>
<p>The decision was <b>expected</b>.</p></body></html>"""


def _skill(monkeypatch, body, status=200, served="200"):
    skill, asked = browser.BrowserSkill(SkillConfig(name="browser")), []

    async def post(path, json):
        asked.append((path, json))
        return SimpleNamespace(status_code=status, text=body, headers={"X-Response-Code": served})

    async def allowed(url):
        return None

    monkeypatch.setattr(browser, "internal_url_reason", allowed)
    skill._client = SimpleNamespace(post=post)
    return skill, asked


def test_a_page_is_read_with_one_request_and_without_its_menu(monkeypatch):
    skill, asked = _skill(monkeypatch, NEWS)
    page = asyncio.run(skill.snapshot("https://news.example/today")).data
    assert [path for path, _ in asked] == ["/content"]
    assert page["title"] == "News & views" and page["headings"] == ["Today", "The central bank keeps its key rate at zero"]
    assert page["stories"] == [{"text": "The central bank keeps its key rate at zero", "url": "https://news.example/story/1"}]
    assert "The decision was expected." in page["text"] and "hidden" not in page["text"] and "menu" not in page["text"]


@pytest.mark.parametrize("body,served,said", [
    ("<title>Just a moment...</title><p>Checking</p>", "200", "does not serve automated readers"),
    ("<title>Blocked</title><p>Whoa there</p>", "403", "answered HTTP 403"),
    ("<html></html>", "200", "no readable text")])
def test_a_page_that_was_not_served_is_a_failure(monkeypatch, body, served, said):
    skill, _ = _skill(monkeypatch, body, served=served)
    result = asyncio.run(skill.snapshot("https://closed.example/"))
    assert not result.success and said in result.error
