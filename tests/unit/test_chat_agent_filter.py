"""S-297: agent filters and overlapping chat navigation in real, offline Chromium."""
import json
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from tests.test_chat_activity_dom import (
    CDN_STUBS,
    FAKE_WEBSOCKET,
    ORIGIN,
    SESSION,
    STATIC,
    _render_chat_page,
)
from tests.unit.test_chat_phone_layout import browser as browser
from tests.unit.test_chat_phone_layout import page as page

DEVOPS = "00000000-0000-0000-0000-000000000001"
ARIA = "00000000-0000-0000-0000-000000000002"
CREATED = "00000000-0000-0000-0000-000000000003"


def open_filter_chat(page):
    state = SimpleNamespace(errors=[], created=[], requests=[], details={
        DEVOPS: {"title": "Devops conversation", "agent_id": "devops", "model": "model-devops"},
        ARIA: {"title": "Aria conversation", "agent_id": "aria", "model": "model-aria"},
    })
    sessions = [
        {"id": sid, "title": detail["title"], "agent_id": detail["agent_id"],
         "session_type": "interactive", "message_count": 1, "updated_at": "2026-12-21T00:00:00Z"}
        for sid, detail in state.details.items()
    ]
    html = _render_chat_page()
    page.on("pageerror", lambda error: state.errors.append(str(error)))

    def serve(route):
        url = urlsplit(route.request.url)
        path = url.path
        if f"{url.scheme}://{url.netloc}" != ORIGIN:
            route.fulfill(content_type="application/javascript",
                          body=CDN_STUBS.get(path.rsplit("/", 1)[-1], ""))
            return
        if path == f"/chat/{SESSION}":
            route.fulfill(content_type="text/html", body=html)
            return
        if path.startswith("/static/") and (STATIC / path[len("/static/"):]).is_file():
            route.fulfill(path=str(STATIC / path[len("/static/"):]))
            return
        state.requests.append(path)
        payload = {}
        if path == "/api/engine/agents":
            payload = {"agents": [{"agent_id": "aria"}, {"agent_id": "devops"}, {"agent_id": "rpg_boss", "enabled": False}]}
        elif path == "/api/models/available":
            payload = {"models": [{"id": "model-aria", "ready": True}, {"id": "model-devops", "ready": False},
                                  {"id": "vectors", "embedding": True}]}
        elif path == "/api/engine/sessions":
            payload = {"sessions": sessions}
        elif path.startswith("/api/ws-token/"):
            payload = {"token": "test-token"}
        elif path == "/api/engine/chat/sessions" and route.request.method == "POST":
            state.created.append(route.request.post_data_json)
            payload = {"id": CREATED}
        elif path.startswith("/api/engine/sessions/"):
            sid = path.split("/")[4]
            if path.endswith("/messages"):
                payload = [] if sid == SESSION else [
                    {"role": "assistant", "content": f"History of {sid}"},
                ]
            else:
                payload = state.details.get(sid, {})
        route.fulfill(content_type="application/json", body=json.dumps(payload))

    page.route("**/*", serve)
    page.add_init_script(FAKE_WEBSOCKET)
    page.goto(f"{ORIGIN}/chat/{SESSION}")
    page.wait_for_function("""() => window.__sockets.length > 0
        && !!window.__sockets[0].onmessage
        && document.querySelectorAll('#agentSelector option').length === 3
        && document.querySelectorAll('#modelSelector option').length === 3
        && document.querySelectorAll('#sessionList .session-item').length === 2""")
    return state


def hold_next_fetch(page, path):
    """Deliver one real stubbed response only when the test releases it."""
    page.evaluate("""path => {
        const fetch = window.fetch;
        let held = false;
        window.fetch = (...args) => {
            const response = fetch(...args);
            if (held || String(args[0]).split('?')[0] !== path) return response;
            held = true;
            return response.then(value => new Promise((resolve, reject) => {
                window.__release = fail => fail
                    ? reject(new TypeError('Simulated old request disconnect'))
                    : resolve(value);
            }));
        };
    }""", path)


def begin_held_switch(page, sid):
    page.evaluate("sid => { window.__oldSwitch = switchSession(sid); }", sid)
    page.wait_for_function("typeof window.__release === 'function'")


def release_old_switch(page, fail=False):
    page.evaluate("fail => { window.__release(fail); }", fail)
    page.evaluate("window.__oldSwitch")


def assert_aria_conversation(page, state):
    page.wait_for_function(
        "window.__sockets.at(-1)?.url.includes(" + json.dumps(f"/ws/chat/{ARIA}?") + ")"
    )
    assert page.locator("#chatTitle").text_content() == "Aria conversation"
    assert page.locator("#modelSelector").input_value() == "model-aria"
    assert [text.strip() for text in page.locator("#chatMessages .message-content").all_text_contents()] == [
        f"History of {ARIA}",
    ]
    assert page.locator("#chatMessages .message-role").all_text_contents() == ["Aria"]
    assert page.locator("#agentSelector").input_value() == "aria"
    assert urlsplit(page.evaluate("window.__sockets.at(-1).url")).path == f"/ws/chat/{ARIA}"
    assert state.errors == []


def test_only_what_can_answer_is_offered(page):
    open_filter_chat(page)
    offered = page.eval_on_selector_all("#modelSelector option", "all => all.map(o => [o.value, o.disabled])")
    assert offered == [["", False], ["model-aria", False], ["model-devops", True]]
    assert page.eval_on_selector_all("#agentSelector option", "all => all.map(o => o.value)") == ["", "aria", "devops"]


@pytest.mark.parametrize("agent", ["", "devops"])
def test_filter_survives_selection_refresh_and_keeps_new_chat_owner(page, agent):
    state = open_filter_chat(page)
    page.select_option("#agentSelector", agent)
    page.locator(f".session-item[data-id='{DEVOPS}']").click()
    page.wait_for_function("document.querySelector('#chatMessages .message-role')?.textContent === 'Aria · devops'")
    assert page.locator("#agentSelector").input_value() == agent
    assert page.locator("#modelSelector").input_value() == "model-devops"

    page.evaluate("loadSessions()")
    assert page.locator("#sessionList .session-item").count() == (1 if agent else 2)
    assert page.locator("#agentSelector").input_value() == agent
    page.locator(".sidebar-new-btn").click()
    page.locator("#chatInput").fill("A new conversation")
    page.locator("#sendBtn").click()
    page.wait_for_function("location.pathname.endsWith(" + json.dumps(CREATED) + ")")
    assert state.created[0]["agent_id"] == (agent or "aria")
    assert page.locator("#agentSelector").input_value() == agent
    assert state.errors == []


@pytest.mark.parametrize("outcome", ["success", "http-error", "network-error"])
def test_old_detail_cannot_replace_new_session_or_explicit_filter(page, outcome):
    state = open_filter_chat(page)
    if outcome == "http-error":
        page.route(f"{ORIGIN}/api/engine/sessions/{DEVOPS}",
                   lambda route: route.fulfill(status=503, content_type="application/json", body="{}"))
    hold_next_fetch(page, f"/api/engine/sessions/{DEVOPS}")
    begin_held_switch(page, DEVOPS)
    page.select_option("#agentSelector", "aria")
    page.evaluate("switchSession(" + json.dumps(ARIA) + ")")
    release_old_switch(page, fail=outcome == "network-error")
    assert f"/api/engine/sessions/{DEVOPS}/messages" not in state.requests
    assert_aria_conversation(page, state)


def test_old_history_cannot_append_to_new_session_or_reconnect_it(page):
    state = open_filter_chat(page)
    hold_next_fetch(page, f"/api/engine/sessions/{DEVOPS}/messages")
    begin_held_switch(page, DEVOPS)
    page.select_option("#agentSelector", "aria")
    page.evaluate("switchSession(" + json.dumps(ARIA) + ")")
    assert_aria_conversation(page, state)
    sockets = page.evaluate("window.__sockets.length")
    release_old_switch(page)
    assert page.evaluate("window.__sockets.length") == sockets
    assert_aria_conversation(page, state)


def test_new_chat_invalidates_pending_session_detail(page):
    state = open_filter_chat(page)
    hold_next_fetch(page, f"/api/engine/sessions/{DEVOPS}")
    begin_held_switch(page, DEVOPS)
    page.locator(".sidebar-new-btn").click()
    release_old_switch(page)
    assert page.locator("#chatTitle").text_content() == "New Chat"
    assert page.locator("#agentSelector").input_value() == ""
    assert page.locator("#modelSelector").input_value() == ""
    assert page.locator("#chatMessages .message").count() == 0
    assert page.locator("#chatInput").is_enabled()
    assert page.evaluate("location.pathname") == "/chat/"
    assert f"/api/engine/sessions/{DEVOPS}/messages" not in state.requests
    assert state.errors == []


def test_returning_to_same_session_does_not_revive_its_old_detail(page):
    state = open_filter_chat(page)
    hold_next_fetch(page, f"/api/engine/sessions/{DEVOPS}")
    begin_held_switch(page, DEVOPS)
    page.evaluate("switchSession(" + json.dumps(ARIA) + ")")
    state.details[DEVOPS] = {"title": "Latest devops", "agent_id": "devops", "model": "model-aria"}
    page.evaluate("switchSession(" + json.dumps(DEVOPS) + ")")
    release_old_switch(page)
    assert page.locator("#chatTitle").text_content() == "Latest devops"
    assert page.locator("#modelSelector").input_value() == "model-aria"
    assert page.locator("#agentSelector").input_value() == ""
    assert [text.strip() for text in page.locator("#chatMessages .message-content").all_text_contents()] == [
        f"History of {DEVOPS}",
    ]
    assert page.locator("#chatMessages .message-role").all_text_contents() == ["Aria · devops"]
    assert state.errors == []
