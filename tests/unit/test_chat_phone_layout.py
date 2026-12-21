"""S-182: the chat on a phone, measured in a headless browser at 390x844. No services, no network.

Same harness as tests/test_chat_activity_dom.py: the template rendered from disk, the API answered by
the test. The conversation and the session list are both longer than the screen. Runs once per theme.
"""
import asyncio
import json
from urllib.parse import urlsplit

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_chat_activity_dom import CDN_STUBS, FAKE_WEBSOCKET, ORIGIN, SESSION, STATIC, _render_chat_page

PHONE = {"width": 390, "height": 844}
HISTORY = [
    {"id": f"row-{n}", "session_id": SESSION, "role": "user" if n % 2 == 0 else "assistant",
     "content": f"message {n} " * 20, "created_at": "2026-01-01T00:00:00+00:00"}
    for n in range(80)
]
SESSIONS = {"sessions": [
    {"id": f"00000000-0000-0000-0000-{n:012d}", "title": f"Session {n}", "agent_id": "aria",
     "session_type": "interactive", "message_count": 2, "updated_at": "2026-01-01T00:00:00+00:00"}
    for n in range(60)
]}
MEASURE = """() => {
    const box = selector => {
        const element = document.querySelector(selector), rect = element.getBoundingClientRect();
        return { top: rect.top, bottom: rect.bottom, left: rect.left, right: rect.right,
                 scrollHeight: element.scrollHeight, clientHeight: element.clientHeight,
                 display: getComputedStyle(element).display };
    };
    return {
        theme: document.documentElement.getAttribute('data-theme'),
        pageScroll: document.documentElement.scrollHeight - window.innerHeight,
        container: box('.chat-container'), main: box('.chat-main'), messages: box('#chatMessages'),
        input: box('#chatInput'), send: box('#sendBtn'), list: box('#sessionList'), footer: box('body > footer'),
    };
}"""
# Jump to the end of the message list, then to its start: is the last, then the first, row in view?
REACH_BOTH_ENDS = """() => {
    const list = document.getElementById('chatMessages'), rows = list.querySelectorAll('.message');
    const inView = row => row.getBoundingClientRect().bottom > list.getBoundingClientRect().top
                       && row.getBoundingClientRect().top < list.getBoundingClientRect().bottom;
    list.style.scrollBehavior = 'auto';
    list.scrollTop = list.scrollHeight;
    const last = inView(rows[rows.length - 1]);
    list.scrollTop = 0;
    return [last, inView(rows[0])];
}"""


def _event_loop_is_open():
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


@pytest.fixture(scope="module")
def browser(request):
    """A browser of this module's own, closed when the module is done.

    The `page` fixture of pytest-playwright keeps an event loop open until the end of the run, and
    asyncio refuses to start one in every test that follows. This file runs with tests/unit, in
    front of most of them. Only where an earlier test has left that loop open is its Playwright used.
    """
    shared = request.getfixturevalue("playwright") if _event_loop_is_open() else None
    playwright = shared or sync_api.sync_playwright().start()
    try:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()
    finally:
        if not shared:
            playwright.stop()


@pytest.fixture
def page(browser):
    page = browser.new_page()
    yield page
    page.close()


def open_phone_chat(page, theme, sessions=SESSIONS, listed=60):
    html = _render_chat_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def serve(route):
        url = urlsplit(route.request.url)
        if f"{url.scheme}://{url.netloc}" != ORIGIN:
            route.fulfill(status=200, content_type="application/javascript", body=CDN_STUBS.get(url.path.rsplit("/", 1)[-1], ""))
        elif url.path == f"/chat/{SESSION}":
            route.fulfill(status=200, content_type="text/html", body=html)
        elif url.path.startswith("/static/") and (STATIC / url.path[len("/static/"):]).is_file():
            route.fulfill(path=str(STATIC / url.path[len("/static/"):]))
        elif url.path == f"/api/engine/sessions/{SESSION}/messages":
            route.fulfill(status=200, content_type="application/json", body=json.dumps(HISTORY))
        elif url.path == "/api/engine/sessions":
            route.fulfill(status=200, content_type="application/json", body=json.dumps(sessions))
        else:
            route.fulfill(status=200 if url.path.startswith("/api/") else 404, content_type="application/json", body="{}")

    page.set_viewport_size(PHONE)
    page.route("**/*", serve)
    page.add_init_script(FAKE_WEBSOCKET)
    page.add_init_script(f"localStorage.setItem('aria-theme', '{theme}')")
    page.goto(f"{ORIGIN}/chat/{SESSION}")
    page.wait_for_function("document.querySelectorAll('#chatMessages .message').length === 80")
    page.wait_for_function(f"document.querySelectorAll('#sessionList .session-item').length === {listed}")
    return errors


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_phone_composer_stays_in_view_and_both_lists_scroll(page, theme):
    errors = open_phone_chat(page, theme)
    at = page.evaluate(MEASURE)
    assert at["theme"] == theme

    # The conversation is many screens long, and the chat column still ends where its container ends.
    assert at["messages"]["scrollHeight"] > 5 * PHONE["height"]
    assert at["main"]["bottom"] <= at["container"]["bottom"] + 0.5

    # The composer is on the screen: text field and send button, whole.
    for control in (at["input"], at["send"]):
        assert 0 <= control["top"] < control["bottom"] <= PHONE["height"]
        assert 0 <= control["left"] < control["right"] <= PHONE["width"]

    # The message list is the scroller: shorter than its content, and it reaches both ends.
    assert at["messages"]["clientHeight"] < PHONE["height"]
    assert page.evaluate(REACH_BOTH_ENDS) == [True, True]

    # Nothing else scrolls: no site footer under the chat; the page moves by the header border at most.
    assert at["footer"]["display"] == "none"
    assert at["pageScroll"] <= 1

    # The session drawer opens over the chat and its list scrolls too.
    page.evaluate("toggleSidebar()")
    page.wait_for_function("document.getElementById('chatSidebar').getBoundingClientRect().left === 0")
    drawer = page.evaluate(MEASURE)["list"]
    assert drawer["clientHeight"] < drawer["scrollHeight"] and drawer["bottom"] <= PHONE["height"]
    assert page.evaluate("(list => { list.scrollTop = list.scrollHeight; return list.scrollTop > 0; })(document.getElementById('sessionList'))")
    assert errors == []


RUNNING, EMPTY, TALK = (f"00000000-0000-0000-0000-00000000000{n}" for n in "abc")


def test_a_session_whose_turn_is_running_is_listed_as_running_and_the_toggle_states_what_it_hides(page):
    """A work cycle stores its messages when its turn ends: for ten minutes it holds none."""
    listing = {"hidden_count": 37, "sessions": [
        {"id": RUNNING, "agent_id": "aria", "session_type": "cron", "message_count": 0, "turn_running": True,
         "updated_at": "2026-12-19T01:20:00+00:00"},
        {"id": EMPTY, "agent_id": "aria", "session_type": "interactive", "message_count": 0, "turn_running": False,
         "updated_at": "2026-12-19T01:10:00+00:00"},
        {"id": TALK, "title": "Talk", "agent_id": "aria", "session_type": "interactive", "message_count": 4,
         "updated_at": "2026-12-19T01:00:00+00:00"},
    ]}
    errors = open_phone_chat(page, "light", sessions=listing, listed=1)
    # Hidden by default: the 37 sessions the API left out and the scheduled one this page holds.
    assert page.locator("#hiddenSessionCount").text_content() == "(38 hidden)"

    page.evaluate("document.getElementById('showAgentSessions').click()")
    page.wait_for_function("document.querySelectorAll('#sessionList .session-item').length === 2")
    running = page.locator(f"#sessionList .session-item[data-id='{RUNNING}']")
    assert "ghost-session" not in running.get_attribute("class")
    assert running.locator(".session-type-badge.running").text_content() == "running"
    assert page.locator(f"#sessionList .session-item[data-id='{EMPTY}']").count() == 0
    assert page.locator("#hiddenSessionCount").text_content() == ""
    assert errors == []


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("width", [1280, 1920, 2560])
def test_desktop_chat_uses_the_viewport_without_clipping_the_composer(page, theme, width):
    errors = open_phone_chat(page, theme)
    page.set_viewport_size({"width": width, "height": 900})
    page.evaluate("toggleSidebar()")
    page.wait_for_function("document.getElementById('chatSidebar').getBoundingClientRect().width === 300")
    at = page.evaluate(MEASURE)

    assert at["container"]["left"] == 0
    assert at["container"]["right"] == width
    assert at["container"]["bottom"] <= 900
    assert at["pageScroll"] <= 1
    assert at["footer"]["display"] == "none"
    assert 0 < at["input"]["top"] < at["input"]["bottom"] <= 900
    assert at["send"]["right"] <= width
    assert page.evaluate(REACH_BOTH_ENDS) == [True, True]

    widths = page.evaluate("""() => ({
        main: document.querySelector('.chat-main').getBoundingClientRect().width,
        message: document.querySelector('.message').getBoundingClientRect().width,
        composer: document.querySelector('.chat-input-wrapper').getBoundingClientRect().width,
        overflow: document.documentElement.scrollWidth - innerWidth,
    })""")
    assert widths["main"] - widths["message"] <= 48
    assert widths["main"] - widths["composer"] <= 48
    assert widths["overflow"] <= 1
    assert errors == []
