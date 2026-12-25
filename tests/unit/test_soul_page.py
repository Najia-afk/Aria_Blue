"""The page Soul & Identity: which documents the API lists and lets a reader open, and what a browser shows.

The documents are synthetic files below temporary roots.
"""
import asyncio
import copy
import json
import os
from concurrent.futures import ThreadPoolExecutor

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("flask")
pytest.importorskip("requests")

from aria_models import workspace  # noqa: E402
from document_head import date_written  # noqa: E402
from routers import admin  # noqa: E402
from tests.unit.test_soul_and_swarm_pages import browser, dashboard, open_page, page  # noqa: E402, F401


@pytest.fixture
def roots(monkeypatch, tmp_path):
    for name in ("mind", "memories", "agents", "souvenirs"):
        (tmp_path / name).mkdir()
        monkeypatch.setitem(admin._FILE_ROOTS, name, str(tmp_path / name))
    return tmp_path


def _write(root, path, text="# A document\n\nWhat it says.\n"):
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(text)


def _run(coroutine):
    """In a thread: a browser of an earlier test module may still hold the event loop of this one."""
    with ThreadPoolExecutor(1) as thread:
        return thread.submit(asyncio.run, coroutine).result()


def _listed():
    return _run(admin.list_reading())


def test_a_letter_appears_by_itself_and_plans_reports_and_logs_never_do(roots):
    shown = {
        "souvenirs/ai_puns.md": "piece", "souvenirs/letter_to_past_aria.md": "letter", "souvenirs/letters/new.md": "letter",
        "souvenirs/aria_v3_181226/SOUVENIR_181226.md": "souvenir", "souvenirs/aria_v2_150226/drafts/a_reflection_2026-02-14.md": "reflection",
        "souvenirs/aria_wishes_and_growth.md": "wish", "memories/letters/2026/the_year.md": "letter",
        "memories/memory/daily_reflection_2026-12-20.md": "diary", "mind/SOUL.md": "soul", "mind/MEMORY.md": "mind",
    }
    hidden = [
        "souvenirs/INDEX.md", "souvenirs/web_access_policy.md", "souvenirs/reply_somebody_1.md", "souvenirs/archive/kernel_architecture.md",
        "souvenirs/aria_v3_211226/sprint/E15-S302-letter_to_past.md", "souvenirs/aria_v3_211226/sprint/reflection.md",
        "souvenirs/aria_v3_100326/SP6-T2_heartbeat_reflection_dead_end.md", "souvenirs/aria_v2_110226/plans/sprint1/letter_a.md",
        "souvenirs/aria_v3_181226/SPRINT_12_BOARD.md", "memories/logs/daily_reflection_2026-12-20.md", "memories/work/letter_draft.md",
        "memories/tickets/goal-1/result.md", "mind/README.md", "agents/notes.md",
    ]
    for path in [*shown, *hidden]:
        _write(roots, path)
    _write(roots, "souvenirs/empty_story.md", "")
    answer = _listed()
    assert {item["id"]: item["kind"] for item in answer["items"]} == shown
    assert answer["total"] == len(shown)
    assert {kind["kind"] for kind in answer["kinds"] if kind["routine"]} == {"diary"}


def test_newest_first_by_the_date_the_document_names_and_a_copied_file_gets_no_invented_date(roots):
    _write(roots, "souvenirs/ai_puns.md", "# Puns\n\nA byte of humour.\n")
    _write(roots, "souvenirs/aria_v3_181226/SOUVENIR_181226.md", "\ufeff# The day\n\nIt was long. Very.\n")
    _write(roots, "souvenirs/letter_to_past_aria.md", "# Dear past\n\n**Date:** 2026-02-10 01:07 UTC\n\nHello.\n")
    _write(roots, "memories/letters/new.md", "# New\n\nHello.\n")
    os.utime(roots / "memories/letters/new.md", (1798000000, 1798000000))
    items = _listed()["items"]
    assert [(item["title"], item["summary"], item["date"]) for item in items] == [
        ("New", "Hello.", "2026-12-23T04:26:40+00:00"), ("The day", "It was long. Very.", "2026-12-18"),
        ("Dear past", "Hello.", "2026-02-10"), ("Puns", "A byte of humour.", None)]
    before = items[-1]["version"]
    os.utime(roots / "souvenirs/ai_puns.md", (1, 1))      # copied by an update: not unread again
    assert _listed()["items"][-1]["version"] == before


@pytest.mark.parametrize("path, text, found", [
    ("a/note_20260211.md", "", "2026-02-11"), ("a/x.md", "- **Created:** 2026-03-01\n", "2026-03-01"),
    ("aria_v3_250926/x.md", "", "2026-09-25"), ("x_20261399.md", "Release date: January 32, 2026", None), ("reply_1770773520.md", "", None),
])
def test_the_date_a_document_names(path, text, found):
    assert str(date_written(path, text) or None) == str(found)


def test_nothing_outside_a_root_and_no_attachment_is_listed_or_read(roots):
    from fastapi import HTTPException

    from aria_engine.chat_attachments import DIRECTORY

    _write(roots, "outside/letter_secret.md", "secret")
    _write(roots, "outside/pic.png", "secret")
    _write(roots, f"memories/{DIRECTORY}/pic.png", "secret")
    _write(roots, "memories/letters/pic.png", "picture")
    (roots / "souvenirs/letters").symlink_to(roots / "outside")
    (roots / "souvenirs/letter_link.md").symlink_to(roots / "outside/letter_secret.md")
    assert _listed()["items"] == []
    assert _run(admin.list_souvenirs_files()) == []
    for read, status in (
        (lambda: admin.read_souvenirs_file("letter_link.md"), 404), (lambda: admin.read_souvenirs_file("letters/letter_secret.md"), 404),
        (lambda: admin.read_image_file("souvenirs", "letters/pic.png"), 404), (lambda: admin.read_image_file("souvenirs", "../outside/pic.png"), 400),
        (lambda: admin.read_image_file("memories", f"{DIRECTORY}/pic.png"), 404), (lambda: admin.read_image_file("etc", "passwd"), 404),
    ):
        with pytest.raises(HTTPException) as refused:
            _run(read())
        assert refused.value.status_code == status
    picture = _run(admin.read_image_file("memories", "letters/pic.png"))
    assert picture.media_type == "image/png" and picture.headers["x-content-type-options"] == "nosniff"
    # A drawing of hers may hold a script: a browser that opens the address runs none.
    _write(roots, "memories/tickets/goal-1/chart.svg", "<svg><script>1</script></svg>")
    drawing = _run(admin.read_image_file("memories", "tickets/goal-1/chart.svg"))
    policy = drawing.headers["content-security-policy"]
    assert drawing.media_type == "image/svg+xml" and "sandbox" in policy and "default-src 'none'" in policy and "script" not in policy
    _write(roots, "memories/letters/page.html", "<script>")
    with pytest.raises(HTTPException):
        _run(admin.read_image_file("memories", "letters/page.html"))


def test_a_mind_file_is_shown_with_names_only_when_asked(roots, monkeypatch):
    monkeypatch.setenv("ARIA_OPERATOR_NAME", "Robin")
    _write(roots, "mind/USER.md", "{{ operator.name }}")
    assert _run(admin.read_mind_file("USER.md"))["content"] == "{{ operator.name }}"
    assert _run(admin.read_mind_file("USER.md", names=True))["content"] == "Robin"


def test_a_group_or_a_root_that_is_not_declared_stops_the_catalog():
    for change in (lambda reading: reading["kinds"][0].update(group="other"), lambda reading: reading["kinds"][0].update(patterns=["**/*.md"]),
                   lambda reading: reading["groups"][0].update(sections=["letter"])):
        catalog = copy.deepcopy(workspace.load_workspace())
        change(catalog["reading"])
        with pytest.raises(ValueError, match="reading"):
            workspace.check_workspace(catalog)


# ── What the browser shows ───────────────────────────────────────────────────────────────────────

ITEMS = [
    {"id": "memories/letters/year.md", "root": "memories", "path": "letters/year.md", "kind": "letter", "group": "letters", "image": False,
     "title": "The year <b>in short</b>", "summary": "It was full.", "date": "2026-12-20", "version": "a1"},
    {"id": "souvenirs/puns.md", "root": "souvenirs", "path": "puns.md", "kind": "piece", "group": "letters", "image": False,
     "title": "Puns", "summary": None, "date": None, "version": "b1"},
    {"id": "memories/memory/diary_1.md", "root": "memories", "path": "memory/diary_1.md", "kind": "diary", "group": "letters", "image": False,
     "title": "Day", "summary": None, "date": "2026-12-19", "version": "c1"},
    {"id": "mind/SOUL.md", "root": "mind", "path": "SOUL.md", "kind": "soul", "group": "who", "image": False,
     "title": "Soul", "summary": "You are.", "date": None, "version": "d1"},
]
GROUPS = [{"key": "letters", "label": "Letters and souvenirs", "what": "Hers.", "sort": "newest", "unread": True,
           "sections": ["letter", "piece", "diary"], "links": [{"label": "Results to read", "href": "/results"}]},
          {"key": "who", "label": "Who she is", "what": "Soul.", "sort": "declared", "unread": None, "links": None, "sections": None}]
KINDS = [{"kind": "letter", "group": "letters", "label": "Letters", "routine": False}, {"kind": "diary", "group": "letters", "label": "Diary", "routine": True},
         {"kind": "piece", "group": "letters", "label": "Stories", "routine": False}, {"kind": "soul", "group": "who", "label": "Soul", "routine": False}]
LETTER = ("<h1>The year</h1><p>" + "word " * 200 + "x" * 400 + "</p><img src=pic.png onerror='window.hit=1'><script>window.hit=1</script>"
          "<a href='../../out.md'>out</a><a href='old.md'>older</a><a href='javascript:window.hit=1'>bad</a>"
          "<table><tr>" + "<td>averyverylongword</td>" * 20 + "</tr></table><pre>" + "x" * 500 + "</pre>")


@pytest.fixture
def soul(dashboard):
    dashboard.api.update({
        "/admin/files/reading": {"groups": GROUPS, "kinds": KINDS, "items": ITEMS, "total": 4},
        "/admin/files/memories/letters/year.md": {"path": "letters/year.md", "content": LETTER},
        "/admin/files/souvenirs/puns.md": {"path": "puns.md", "content": "pun"},
        "/admin/files/mind/SOUL.md": {"path": "SOUL.md", "content": "soul"},
        "/admin/files/souvenirs": [{"path": "aria_v3", "type": "dir"}, {"path": "aria_v3/plan.md", "type": "file", "size": 2048, "mtime": 0},
                                   {"path": "aria_v3/dump.sql", "type": "file", "size": 5, "mtime": 0}],
        "/admin/files/memories": [{"path": "letters/year.md", "type": "file", "size": 10, "mtime": 0}], "/admin/files/mind": [], "/admin/files/agents": [],
    })
    return dashboard


def _open(page, soul, theme, width, height):
    page.set_viewport_size({"width": width, "height": height})
    # What the stub of marked escapes is the text of a document; here the markup itself is the test.
    page.add_init_script("Object.defineProperty(window, 'marked', { get: () => ({ parse: text => text }), set: () => {} })")
    seen = open_page(page, soul, "/soul", theme)
    page.wait_for_selector(".soul-doc", timeout=5000)
    return seen


BEYOND = "document.documentElement.scrollWidth - innerWidth"


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_on_a_phone_a_list_then_the_document_then_back(page, soul, theme):
    seen = _open(page, soul, theme, 390, 844)
    assert page.locator(".soul-doc strong").first.text_content() == "The year <b>in short</b>"
    assert page.locator("#soul-groups a").all_text_contents() == ["Letters and souvenirs2 unread", "Who she is", "All files"]
    assert not page.locator("#soul-reader").is_visible() and not page.get_by_text("Day", exact=True).is_visible()
    assert min(box["height"] for box in (link.bounding_box() for link in page.locator("#soul-groups a, .soul-doc:visible").all())) >= 44
    page.locator(".soul-doc").first.click()
    page.wait_for_selector("#soul-content table")
    assert page.url.endswith("/soul?group=letters&doc=memories/letters/year.md")
    assert not page.locator("#soul-list").is_visible() and page.evaluate(BEYOND) <= 0
    for wide in ("table", "pre"):       # wide things scroll inside themselves
        assert page.evaluate(f"(box => box.scrollWidth > box.clientWidth && box.clientWidth <= innerWidth)(document.querySelector('#soul-content {wide}'))")
    page.go_back()
    page.wait_for_selector("#soul-list", state="visible")
    assert page.locator(".soul-doc.unread:visible").count() == 1
    assert json.loads(page.evaluate("localStorage.getItem('aria_soul_read')")) == {"memories/letters/year.md": "a1"}
    assert seen.errors == []


def test_on_a_desktop_the_page_is_wide_and_the_document_is_sanitised_with_its_picture(page, soul):
    seen = _open(page, soul, "dark", 1500, 900)
    assert page.locator(".soul-panes").bounding_box()["width"] > 1400
    page.locator(".soul-doc").first.click()
    page.wait_for_selector("#soul-content table")
    assert page.locator("#soul-list").is_visible() and page.evaluate(BEYOND) <= 0
    assert page.locator("#soul-content").bounding_box()["width"] < 900
    assert page.locator("#soul-content img").get_attribute("src") == "/api/admin/files/image/memories/letters/pic.png"
    assert page.evaluate("window.hit") is None and page.locator("#soul-content script, #soul-content [onerror]").count() == 0
    links = {link.text_content(): link.get_attribute("href") for link in page.locator("#soul-content a").all()}
    assert links["older"] == "/soul?group=files&doc=memories/letters/old.md" and links["bad"] is None and links["out"] == "../../out.md"
    page.get_by_role("button", name="Mark as unread").click()
    assert page.locator(".soul-doc.unread:visible").count() == 2
    page.get_by_role("link", name="Who she is").click()
    page.locator(".soul-doc").click()
    page.wait_for_function("document.getElementById('soul-content').textContent === 'soul'")
    assert "/api/admin/files/mind/SOUL.md?names=true" in seen.requests and seen.errors == []


def test_the_drawings_of_a_ticket_open_and_stand_under_its_result(page, soul):
    ticket = "tickets/goal-1"
    soul.api["/admin/files/memories"] = [{"path": f"{ticket}/{name}", "type": "file", "size": 9, "mtime": 0} for name in ("chart.svg", "result.md", "shot.png")]
    soul.api[f"/admin/files/memories/{ticket}/result.md"] = {"path": f"{ticket}/result.md", "content": "<p>Done.</p><img src=shot.png>"}
    seen = _open(page, soul, "dark", 1500, 900)
    page.goto(page.url.split("/soul")[0] + f"/soul?group=files&doc=memories/{ticket}/result.md", wait_until="domcontentloaded")
    page.wait_for_selector(".soul-beside img", state="attached")
    base = f"/api/admin/files/image/memories/{ticket}"
    assert [img.get_attribute("src") for img in page.locator("#soul-content img").all()] == [f"{base}/shot.png", f"{base}/chart.svg"]
    page.locator(".soul-beside figcaption a").click()
    page.wait_for_function("document.querySelectorAll('#soul-content > img').length === 1 || document.getElementById('soul-content').textContent.includes('could not be read')")
    assert page.url.endswith(f"/soul?group=files&doc=memories/{ticket}/chart.svg") and f"{base}/chart.svg" in seen.requests


def test_all_files_can_be_searched_and_remember_what_was_open(page, soul):
    seen = _open(page, soul, "light", 1500, 900)
    page.get_by_role("link", name="All files").click()
    page.get_by_role("button", name="aria_souvenirs").click()
    page.get_by_role("button", name="aria_v3").click()
    assert page.locator("a.soul-file").all_text_contents() == ["plan.md2 KB"]
    assert page.locator(".soul-file.closed").text_content() == "dump.sql5 B"
    page.get_by_role("link", name="Who she is").click()
    page.get_by_role("link", name="All files").click()
    assert page.locator("a.soul-file").count() == 1
    page.locator(".soul-filter").fill("YEAR")
    page.wait_for_function("document.querySelectorAll('a.soul-file').length === 1 && document.querySelector('a.soul-file').textContent.includes('year')")
    assert page.locator("a.soul-file span").text_content() == "aria_memories/letters/year.md"
    assert seen.errors == []
