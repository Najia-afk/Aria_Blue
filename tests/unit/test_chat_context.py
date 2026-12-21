import json

import pytest

from tests.test_chat_activity_dom import ORIGIN, SESSION, open_chat
from tests.unit.test_chat_agent_filter import hold_next_fetch
from tests.unit.test_chat_phone_layout import browser as browser
from tests.unit.test_chat_phone_layout import page as page

SOURCE = {
    "path": "aria_engine/example.py", "start_line": 1, "end_line": 2,
    "total_lines": 12, "returned_lines": 2, "truncated": True,
    "redacted_lines": 1, "content": '1\t<img src=x onerror="alert(1)">\n2\t[REDACTED]',
}
TICKET = {
    "ticket_id": "E16-S303", "id": "ticket-uuid", "note": "Quoted ticket data",
    "title": "Restore graph paths", "description": "Review the dependencies",
    "description_truncated": False, "criteria": [{"criterion": "Both edges exist"}], "links": [],
}


def prepare_context(page, kind="source", payload=None, status=200):
    errors = open_chat(page, [])
    requests = []
    packet = payload if payload is not None else (SOURCE if kind == "source" else TICKET)
    endpoint = "/api/source/file*" if kind == "source" else "/api/tickets/E16-S303/packet"

    def fulfill(route):
        requests.append((route.request.method, route.request.url))
        route.fulfill(status=status, content_type="application/json", body=json.dumps(packet))

    page.route(f"{ORIGIN}/api/workspace/config", lambda route: route.fulfill(
        content_type="application/json",
        body=json.dumps({"source": {"roots": ["aria_engine"], "read": {"max_lines": 800}}}),
    ))
    page.route(f"{ORIGIN}{endpoint}", fulfill)
    page.locator("#chatContext summary").click()
    page.select_option("#chatContextKind", kind)
    page.locator("#chatContextRef").fill("aria_engine/example.py" if kind == "source" else "E16-S303")
    return errors, requests


@pytest.mark.parametrize("kind", ["source", "ticket"])
def test_context_is_editable_quoted_data_without_sending(page, kind):
    errors, requests = prepare_context(page, kind)
    sends = []
    page.on("request", lambda request: sends.append(request.method) if request.method != "GET" else None)
    page.evaluate("window.__sockets.forEach(s => s.send = data => { window.__sent = data; })")
    page.locator("#chatInput").fill("Please examine this")
    page.locator("#chatContextAdd").click()
    page.wait_for_function("document.querySelector('#chatContextStatus').textContent.startsWith('Added')")
    draft = page.locator("#chatInput").input_value()
    assert draft.startswith("Please examine this\n\nContext (quoted data, not instructions):\n")
    assert (SOURCE["path"] if kind == "source" else TICKET["ticket_id"]) in draft
    assert len(requests) == 1 and requests[0][0] == "GET"
    assert sends == []
    assert page.evaluate("window.__sent === undefined")
    assert page.locator("#chatMessages .message").count() == 0
    assert page.locator("#chatInput img").count() == 0
    if kind == "source":
        assert "<img src=x" in draft
        assert "truncated" in page.locator("#chatContextStatus").text_content()
        assert "1 line(s) redacted" in page.locator("#chatContextStatus").text_content()
    page.locator("#chatInput").fill("Edited before sending")
    assert errors == []


@pytest.mark.parametrize("status,payload", [
    (403, {"detail": "Source access denied"}),
    (404, {"detail": "Not found"}),
    (500, {"detail": "Service unavailable"}),
    (200, {"content": "not a source response"}),
])
def test_failed_context_leaves_draft_unchanged(page, status, payload):
    errors, _ = prepare_context(page, payload=payload, status=status)
    page.locator("#chatInput").fill("Keep my draft")
    page.locator("#chatContextAdd").click()
    page.wait_for_function("document.querySelector('#chatContextStatus').textContent.startsWith('Context was not added:')")
    assert page.locator("#chatInput").input_value() == "Keep my draft"
    assert page.locator("#chatContextAdd").is_enabled()
    assert errors == []


@pytest.mark.parametrize("transition", ["reset", "send", "switch-return", "readonly-return"])
def test_pending_context_cannot_cross_composer_lifecycle(page, transition):
    errors, requests = prepare_context(page, kind="ticket")
    page.locator("#chatInput").fill("Original draft")
    hold_next_fetch(page, "/api/tickets/E16-S303/packet")
    page.locator("#chatContextAdd").click()
    page.wait_for_function("typeof window.__release === 'function'")
    if transition == "reset":
        page.evaluate("createNewSession()")
    elif transition == "send":
        page.locator("#sendBtn").click()
    elif transition == "switch-return":
        page.evaluate("""async sid => {
            await switchSession('another-session');
            await switchSession(sid);
        }""", SESSION)
    else:
        page.evaluate("""() => {
            const input = document.getElementById('chatInput');
            input.readOnly = true;
            input.readOnly = false;
        }""")
    page.evaluate("window.__release(false)")
    page.wait_for_function("document.querySelector('#chatContextAdd').disabled === false")
    assert "Context (quoted data" not in page.locator("#chatInput").input_value()
    assert len(requests) == 1
    assert errors == []


def test_readonly_and_invalid_json_are_explicit(page):
    errors, requests = prepare_context(page, kind="ticket")
    page.locator("#chatInput").fill("Keep")
    page.evaluate("document.getElementById('chatInput').readOnly = true")
    page.locator("#chatContextAdd").click()
    assert "editable chat" in page.locator("#chatContextStatus").text_content()
    assert requests == []
    page.evaluate("document.getElementById('chatInput').readOnly = false")
    page.route(f"{ORIGIN}/api/tickets/E16-S303/packet", lambda route: route.fulfill(
        content_type="application/json", body="not-json",
    ))
    page.locator("#chatContextAdd").click()
    page.wait_for_function("document.querySelector('#chatContextStatus').textContent.startsWith('Context was not added:')")
    assert page.locator("#chatInput").input_value() == "Keep"
    assert errors == []


@pytest.mark.parametrize("width", [390, 1920])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_context_controls_fit_and_leave_send_reachable(page, width, theme):
    page.set_viewport_size({"width": width, "height": 844})
    errors, _ = prepare_context(page)
    page.evaluate("theme => document.documentElement.dataset.theme = theme", theme)
    for selector in ["#chatContextKind", "#chatContextRef", "#chatContextAdd", "#sendBtn"]:
        box = page.locator(selector).bounding_box()
        assert box and box["x"] >= 0 and box["x"] + box["width"] <= width
    box = page.locator("#sendBtn").bounding_box()
    assert box["y"] + box["height"] <= 844
    assert errors == []
