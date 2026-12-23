"""Real browser regressions for preview, explicit send and session changes."""
import json
from io import BytesIO

import pytest

Image = pytest.importorskip("PIL.Image")
from tests.test_chat_activity_dom import ORIGIN, SESSION, open_chat, stream  # noqa: E402
from tests.unit.test_chat_agent_filter import hold_next_fetch  # noqa: E402
from tests.unit.test_chat_phone_layout import browser as browser  # noqa: E402
from tests.unit.test_chat_phone_layout import page as page  # noqa: E402

ITEM = {
    "id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", "name": "note.txt",
    "mime": "text/plain", "size": 5, "outcome": "complete", "details": [],
    "preview": "hello", "pages": None,
}


def prepare(page):
    errors = open_chat(page, [])
    requests = []
    def handle(route):
        requests.append((route.request.method, route.request.url))
        if route.request.url.endswith("/capabilities"):
            result = {"limits": {"max_files": 5, "max_file_bytes": 1000, "max_send_bytes": 2000},
                      "ocr_available": True}
        elif route.request.url.endswith("/validate"):
            result = {"attachments": [ITEM]}
        else:
            result = ITEM if route.request.method == "POST" else {"removed": True}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(result))
    page.route(f"{ORIGIN}/api/engine/chat/**/attachments**", handle)
    page.evaluate("""() => {
        window.__sent = [];
        window.WebSocket.prototype.send = data => window.__sent.push(JSON.parse(data));
    }""")
    # Capabilities were requested during navigation, before the specialized route.
    page.reload()
    page.wait_for_function("document.getElementById('chatFiles').disabled === false")
    page.evaluate("""() => {
        window.__sent = [];
        window.WebSocket.prototype.send = data => window.__sent.push(JSON.parse(data));
    }""")
    return errors, requests


def pick(page):
    page.locator("#chatFiles").set_input_files({
        "name": "note.txt", "mimeType": "text/plain", "buffer": b"hello",
    })
    page.wait_for_function("document.querySelector('#chatAttachmentTray').textContent.includes('note.txt')")


def test_preview_is_not_a_model_call_and_send_waits_for_ack(page):
    errors, requests = prepare(page)
    pick(page)
    assert page.evaluate("window.__sent.length") == 0
    assert "hello" in page.locator("#chatAttachmentTray").text_content()
    assert any(method == "POST" and url.endswith("/attachments") for method, url in requests)
    page.locator("#sendBtn").click()
    page.wait_for_function("window.__sent.some(x => x.type === 'message')")
    message = page.evaluate("window.__sent.find(x => x.type === 'message')")
    assert message["attachment_ids"] == [ITEM["id"]]
    assert page.locator("#chatAttachmentTray").count() and "note.txt" in page.locator("#chatAttachmentTray").text_content()
    stream(page, [{"type": "attachments_accepted", "client_message_id": message["client_message_id"]}])
    assert "note.txt" not in page.locator("#chatAttachmentTray").text_content()
    assert errors == []


def test_remove_and_session_reset_discard_draft(page):
    errors, requests = prepare(page)
    pick(page)
    page.locator("#chatAttachmentTray button").click()
    page.wait_for_function("!document.querySelector('#chatAttachmentTray').textContent.includes('note.txt')")
    assert any(method == "DELETE" for method, _ in requests)
    pick(page)
    page.evaluate("createNewSession()")
    assert "note.txt" not in page.locator("#chatAttachmentTray").text_content()
    assert page.evaluate("window.__sent.length") == 0
    assert errors == []


def test_history_renders_safe_owned_attachment_links(page):
    history = [{"id": "m1", "role": "user", "content": "earlier", "metadata": {"attachments": [ITEM]}}]
    errors = open_chat(page, history)
    link = page.locator("#chatMessages a").filter(has_text="note.txt")
    assert link.count() == 1
    assert f"/{SESSION}/attachments/{ITEM['id']}" in link.get_attribute("href")
    assert errors == []


def test_failed_stream_retains_text_and_attachment_for_retry(page):
    errors, _ = prepare(page)
    pick(page)
    page.locator("#chatInput").fill("keep my draft")
    page.locator("#sendBtn").click()
    page.wait_for_function("window.__sent.some(x => x.type === 'message')")
    stream(page, [{"type": "stream_start"}, {"type": "error", "message": "provider failed"}])
    assert page.locator("#chatInput").input_value() == "keep my draft"
    assert "note.txt" in page.locator("#chatAttachmentTray").text_content()
    assert page.locator("#sendBtn").is_enabled()
    first_id = page.evaluate("window.__sent.find(x => x.type === 'message').client_message_id")
    page.locator("#sendBtn").click()
    page.wait_for_function("window.__sent.filter(x => x.type === 'message').length === 2")
    assert page.evaluate("window.__sent.filter(x => x.type === 'message')[1].client_message_id") == first_id
    assert errors == []


def test_transient_readonly_cancels_pending_send_validation(page):
    errors, _ = prepare(page)
    pick(page)
    hold_next_fetch(page, f"/api/engine/chat/sessions/{SESSION}/attachments/validate")
    page.locator("#sendBtn").click()
    page.wait_for_function("typeof window.__release === 'function'")
    page.evaluate("""() => {
        const input = document.getElementById('chatInput');
        input.readOnly = true;
        input.readOnly = false;
    }""")
    page.evaluate("window.__release(false)")
    page.wait_for_timeout(100)
    assert page.evaluate("window.__sent.length") == 0
    assert "note.txt" in page.locator("#chatAttachmentTray").text_content()
    assert errors == []


def test_socket_send_failure_keeps_draft_editable(page):
    errors, _ = prepare(page)
    pick(page)
    page.locator("#chatInput").fill("keep my draft")
    page.evaluate("() => { window.WebSocket.prototype.send = () => { throw new Error('socket unavailable'); }; }")
    page.locator("#sendBtn").click()
    page.wait_for_function("document.querySelector('#chatAttachmentStatus').textContent.includes('remain')")
    assert page.locator("#chatInput").input_value() == "keep my draft"
    assert "note.txt" in page.locator("#chatAttachmentTray").text_content()
    assert page.locator("#sendBtn").is_enabled()
    assert errors == []


def test_five_image_previews_leave_phone_composer_reachable(page):
    page.set_viewport_size({"width": 390, "height": 844})
    errors, _ = prepare(page)
    buffer = BytesIO()
    Image.new("RGB", (180, 120), "white").save(buffer, format="PNG")
    image = buffer.getvalue()
    name = "long-name-" + "x" * 220 + ".png"
    counter = 0

    def uploaded(route):
        nonlocal counter
        counter += 1
        route.fulfill(status=201, content_type="application/json", body=json.dumps({
            **ITEM, "id": f"aaaaaaaa-bbbb-cccc-dddd-{counter:012d}",
            "name": name, "mime": "image/png", "size": len(image), "preview": "",
        }))

    page.route(f"{ORIGIN}/api/engine/chat/sessions/{SESSION}/attachments", uploaded)
    page.locator("#chatFiles").set_input_files([
        {"name": name, "mimeType": "image/png", "buffer": image} for _ in range(5)
    ])
    page.wait_for_function("document.querySelectorAll('.chat-attachment-item').length === 5")
    tray = page.locator("#chatAttachmentTray")
    assert tray.bounding_box()["height"] <= 844 / 3
    assert tray.evaluate("node => node.scrollHeight > node.clientHeight")
    for selector in ("#chatInput", "#sendBtn"):
        bounds = page.locator(selector).bounding_box()
        assert bounds["y"] >= 0 and bounds["y"] + bounds["height"] <= 844
        assert bounds["x"] >= 0 and bounds["x"] + bounds["width"] <= 390
    assert errors == []


def test_invalid_upload_response_never_adds_a_sendable_attachment(page):
    errors, _ = prepare(page)
    page.route(f"{ORIGIN}/api/engine/chat/sessions/{SESSION}/attachments",
               lambda route: route.fulfill(status=201, content_type="application/json",
                                           body=json.dumps({"id": ITEM["id"]})))
    page.locator("#chatFiles").set_input_files({
        "name": "note.txt", "mimeType": "text/plain", "buffer": b"hello",
    })
    page.wait_for_function(
        "document.getElementById('chatAttachmentStatus').textContent.includes('Invalid attachment preview')"
    )
    assert not page.locator("#chatAttachmentTray .chat-attachment-item").count()
    assert page.evaluate("window.__sent.length") == 0
    assert errors == []


def test_files_do_not_wait_in_the_queue_and_stay_in_the_composer(page):
    errors, _ = prepare(page)
    pick(page)
    stream(page, [{"type": "stream_start"}])
    page.locator("#chatInput").fill("look at this file")
    page.locator("#sendBtn").click()
    assert "stay here" in page.locator("#chatQueueNote").text_content()
    assert page.locator("#chatInput").input_value() == "look at this file"
    assert "note.txt" in page.locator("#chatAttachmentTray").text_content()
    assert page.locator("#chatQueue").is_hidden() and page.evaluate("window.__sent.length") == 0
    stream(page, [{"type": "stream_end"}])
    page.locator("#sendBtn").click()
    page.wait_for_function("window.__sent.some(x => x.type === 'message' && x.attachment_ids)")
    assert page.locator("#chatQueueNote").text_content() == ""
    assert errors == []
