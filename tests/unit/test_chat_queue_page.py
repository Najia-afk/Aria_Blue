"""The chat page while a turn runs: what is written meanwhile is never lost, and the turn is seen at work.

The template in a real browser. The API and the socket are played by the test: the API holds the
transcript, the socket stores a message and starts a turn, or refuses it when one is running.
"""
import json
from urllib.parse import parse_qs, urlsplit

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_chat_activity_dom import CDN_STUBS, ORIGIN, SESSION, STATIC, _render_chat_page  # noqa: E402
from tests.unit.test_chat_phone_layout import browser as browser  # noqa: E402
from tests.unit.test_chat_phone_layout import page as page  # noqa: E402

CHILD = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
OTHER = "99999999-8888-4777-8666-555555555555"
SOCKET = """
    window.__sent = [];
    window.WebSocket = class {
        constructor() {
            this.readyState = 0;
            window.__socket = this;
            setTimeout(() => {
                if (window.__down) { this.drop(); return; }
                this.readyState = 1; this.onopen && this.onopen({});
            }, 0);
        }
        send(raw) {
            const message = JSON.parse(raw);
            if (message.type === 'message') { window.__sent.push(message); window.__arrived && window.__arrived(message); }
        }
        say(event) { this.onmessage({ data: JSON.stringify(event) }); }
        drop() { this.readyState = 3; this.onclose && this.onclose({ code: 1006, target: this }); }
        close() { this.readyState = 3; }
    };
    window.WebSocket.OPEN = 1;
"""


def row(number, role, content="", **fields):
    return {"id": f"row-{number}", "role": role, "content": content, "created_at": f"2026-01-01T00:00:{number:02d}+00:00", **fields}


class Chat:
    """The API as the page sees it."""

    def __init__(self, page, privacy="normal"):
        self.page, self.privacy = page, privacy
        self.running, self.children, self.errors = True, [], []
        self.rows = [row(1, "user", "started elsewhere")]
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        page.route("**/*", self.serve)
        page.add_init_script(SOCKET)
        page.goto(f"{ORIGIN}/chat/{SESSION}")
        page.wait_for_function("window.__socket && window.__socket.readyState === 1")

    def session(self, sid=SESSION):
        mine = sid == SESSION
        return {"id": sid, "title": "Chat", "agent_id": "aria", "session_type": "interactive", "privacy_mode": self.privacy,
                "message_count": len(self.rows) if mine else 1, "turn_running": mine and self.running,
                "turn_seconds": 127 if mine and self.running else None, "updated_at": "2026-01-01T00:00:00+00:00"}

    def serve(self, route):
        url = urlsplit(route.request.url)
        if url.path.startswith("/chat/"):
            route.fulfill(content_type="text/html", body=_render_chat_page())
        elif url.path.startswith("/static/vendor/js/"):
            route.fulfill(content_type="application/javascript", body=CDN_STUBS.get(url.path.rsplit("/", 1)[-1], ""))
        elif url.path.startswith("/static/") and (STATIC / url.path[len("/static/"):]).is_file():
            route.fulfill(path=str(STATIC / url.path[len("/static/"):]))
        elif url.path.startswith("/api/ws-token/"):
            route.fulfill(json={"token": "test-token"})
        elif url.path == "/api/engine/sessions":
            route.fulfill(json={"sessions": [self.session(), self.session(OTHER)]})
        elif url.path == "/api/engine/sessions/children":
            asked = parse_qs(url.query).get("parent", [])
            route.fulfill(json={"children": self.children if SESSION in asked else [], "truncated": False})
        elif url.path.endswith("/messages"):
            route.fulfill(json=self.rows if SESSION in url.path else [])
        elif url.path == f"/api/engine/sessions/{SESSION}":
            route.fulfill(json=self.session())
        else:
            route.fulfill(status=200 if url.path.startswith("/api/") else 404, json={})

    def write(self, text):
        self.page.locator("#chatInput").fill(text)
        self.page.locator("#chatInput").press("Enter")

    def end_turn(self, *rows):
        self.rows += rows
        self.running = False
        self.page.evaluate("loadSessions()")

    def sent(self):
        return self.page.evaluate("window.__sent.map(message => message.content)")

    def queued(self):
        return self.page.locator(".chat-queue-text").all_text_contents()

    def stored_queue(self):
        return self.page.evaluate("JSON.stringify(sessionStorage)")


def answer_turn(chat, text):
    """The server takes the message on its way and answers it."""
    message = chat.page.evaluate("window.__sent.at(-1)")
    chat.rows += [row(len(chat.rows) + 1, "user", message["content"], client_message_id=message["client_message_id"]),
                  row(len(chat.rows) + 2, "assistant", text)]
    chat.page.evaluate("""text => {
        window.__socket.say({type: 'stream_start'});
        window.__socket.say({type: 'content', content: text});
        window.__socket.say({type: 'stream_end'});
    }""", text)


def test_messages_written_during_a_turn_started_elsewhere_wait_and_are_sent_once_each(page):
    chat = Chat(page)
    page.wait_for_function("document.getElementById('runningTurnNotice').textContent.includes('Aria is working')")
    chat.write("first <b>message</b>")
    chat.write("second message")
    assert chat.queued() == ["first <b>message</b>", "second message"]
    assert page.locator(".chat-queue-state").all_text_contents() == ["Queued", "Queued"]
    assert page.locator("#chatInput").input_value() == "" and chat.sent() == []

    page.locator(".chat-queue-item").nth(1).get_by_text("Edit").click()
    page.locator(".chat-queue-edit").fill("second, edited")
    page.locator(".chat-queue-edit").press("Enter")
    chat.write("third, taken back")
    page.locator(".chat-queue-item").nth(2).get_by_text("Remove").click()

    chat.end_turn(row(2, "assistant", "done elsewhere"))
    page.wait_for_function("window.__sent.length === 1")
    assert "done elsewhere" in page.locator("#chatMessages").text_content()
    assert chat.queued() == ["second, edited"]
    answer_turn(chat, "answer one")
    page.wait_for_function("window.__sent.length === 2")
    answer_turn(chat, "answer two")
    page.wait_for_function("document.getElementById('chatQueue').hidden")
    page.wait_for_timeout(100)
    assert chat.sent() == ["first <b>message</b>", "second, edited"]
    assert page.locator("#chatMessages .message.user .message-content").all_text_contents()[1:] == ["first <b>message</b>", "second, edited"]
    assert chat.errors == []


@pytest.mark.parametrize("event", [
    {"type": "error", "code": "session_busy", "message": "A turn is already running in this session."},
    {"type": "error", "message": "A turn is already active or uncertain in this session."},
])
def test_a_refusal_as_busy_puts_the_message_back_and_a_real_failure_offers_retry(page, event):
    chat = Chat(page)
    chat.end_turn()
    page.wait_for_function("!document.getElementById('runningTurnNotice').classList.contains('running')")
    chat.write("keep me")
    page.wait_for_function("window.__sent.length === 1")
    chat.running = True   # a turn began elsewhere a moment before
    page.evaluate("event => window.__socket.say(event)", event)
    assert chat.queued() == ["keep me"]
    assert page.locator("#chatMessages .message.system").count() == 0

    chat.end_turn(row(2, "assistant", "done elsewhere"))
    page.wait_for_function("window.__sent.length === 2")
    page.evaluate("window.__socket.say({type: 'error', message: 'The session has ended.'})")
    assert page.locator(".chat-queue-state").text_content() == "Not sent: The session has ended."
    assert chat.queued() == ["keep me"]
    page.get_by_text("Retry", exact=True).click()
    page.wait_for_function("window.__sent.length === 3")
    assert len(set(page.evaluate("window.__sent.map(message => message.client_message_id)"))) == 1
    assert chat.errors == []


def test_the_queue_survives_a_reload_and_another_session_and_an_uncertain_send_is_not_repeated(page):
    chat = Chat(page)
    chat.end_turn()
    page.wait_for_function("!document.getElementById('runningTurnNotice').classList.contains('running')")
    chat.write("on its way")
    page.wait_for_function("window.__sent.length === 1")
    chat.write("behind it")
    # The server stored the first one; the page is reloaded before it says so.
    sent = page.evaluate("window.__sent[0]")
    chat.rows += [row(2, "user", "on its way", client_message_id=sent["client_message_id"])]
    chat.running = True
    page.reload()
    page.wait_for_function("document.querySelectorAll('.chat-queue-item').length === 1")
    assert chat.queued() == ["behind it"]
    page.evaluate("sid => switchSession(sid)", OTHER)
    assert chat.queued() == []
    page.evaluate("sid => switchSession(sid)", SESSION)
    assert chat.queued() == ["behind it"]
    chat.end_turn(row(3, "assistant", "answer"))
    page.wait_for_function("window.__sent.length === 1")
    assert chat.sent() == ["behind it"]
    assert page.locator("#chatMessages .message.user .message-content").all_text_contents().count("on its way") == 1
    assert chat.errors == []


def test_without_a_connection_the_message_stays_visible_and_goes_out_later(page):
    chat = Chat(page)
    chat.end_turn()
    page.wait_for_function("!document.getElementById('runningTurnNotice').classList.contains('running')")
    page.evaluate("() => { window.__down = true; window.__socket.drop(); }")
    assert page.locator("#statusText").text_content() == "Idle"
    chat.write("while offline")
    assert chat.queued() == ["while offline"]
    chat.end_turn(row(2, "assistant", "a stored answer"))   # the transcript is drawn again
    page.wait_for_timeout(100)
    assert chat.queued() == ["while offline"]
    page.evaluate("window.__down = false")
    page.wait_for_function("window.__sent.length === 1", timeout=10000)
    assert chat.errors == []


def test_a_private_queue_is_not_written_down_and_goes_with_the_session(page):
    chat = Chat(page, privacy="private")
    chat.write("a private thought")
    assert chat.queued() == ["a private thought"]
    page.wait_for_timeout(100)
    assert "private thought" not in chat.stored_queue()
    page.on("dialog", lambda dialog: dialog.accept())
    page.evaluate("endPrivateSession()")
    assert chat.queued() == []
    assert chat.errors == []


def test_a_running_turn_fills_in_names_its_helpers_and_keeps_the_readers_place(page):
    call = lambda number, name, **arguments: {"id": f"call-{number}", "function": {"name": name, "arguments": json.dumps(arguments)}}
    chat = Chat(page)
    chat.children = [{"session_id": CHILD, "parent_session_id": SESSION, "agent_id": "analyst", "session_type": "scoped",
                      "title": "Agent: research — Read <i>it</i>", "message_count": 1, "archived": False,
                      "turn_running": True, "turn_seconds": 5}]
    chat.rows += [row(2, "assistant", tool_calls=[
        call(1, "browser__snapshot"), call(2, "agent_manager__spawn_focused_agent", focus="research", task="Read <i>it</i>")])]
    page.wait_for_function("document.querySelectorAll('.tool-call-card').length === 2", timeout=15000)
    states = page.locator(".tool-call-status")
    assert [text.strip() for text in states.all_text_contents()] == ["running", "running"]
    line = page.locator("#runningTurnNotice")
    assert line.text_content().startswith("Aria is working2m ") and line.get_attribute("role") == "status"
    assert line.locator("[aria-hidden=true]").text_content().startswith("2m ")
    helper = page.locator(".handed-over")
    assert helper.locator(".agent-badge").text_content() == "analyst"
    assert helper.locator("a").text_content() == "Agent: research — Read <i>it</i>"
    assert helper.locator("a").get_attribute("href") == f"/chat/{CHILD}"
    assert helper.locator(".handed-over-state").text_content() == "running"
    assert "1 running" in page.locator(f"[data-parent='{SESSION}']").text_content()

    # The reader opens a card, writes, and more of the turn is stored.
    page.locator(".tool-call-header").first.click()
    page.locator("#chatInput").fill("half a thought")
    chat.rows += [row(3, "tool", '{"title": "Example"}', tool_call_id="call-1")]
    page.wait_for_function("document.querySelector('.tool-call-status').textContent.includes('complete')", timeout=15000)
    assert "expanded" in page.locator(".tool-call-card").first.get_attribute("class")
    assert page.locator("#chatInput").input_value() == "half a thought"

    # The turn ends without an answer to the second call.
    chat.children[0].update(turn_running=False, turn_seconds=None)
    chat.end_turn()
    page.wait_for_function("document.querySelectorAll('.tool-call-status')[1].textContent === 'no result'")
    page.wait_for_function("document.querySelector('.handed-over-state').textContent === 'no result'", timeout=15000)
    assert line.text_content() == ""
    assert chat.errors == []


def test_stop_ends_the_answer_written_here_and_what_was_queued_follows(page):
    chat = Chat(page)
    chat.end_turn()
    page.wait_for_function("!document.getElementById('runningTurnNotice').classList.contains('running')")
    chat.write("a long task")
    page.wait_for_function("window.__sent.length === 1")
    page.evaluate("""() => {
        window.__socket.say({type: 'stream_start'});
        window.__socket.say({type: 'content', content: 'partial'});
        window.__socket.say({type: 'tool_call', id: 'x', name: 'browser__snapshot', arguments: {}});
    }""")
    assert page.locator("#sendBtn").is_enabled()
    chat.write("the next one")
    assert chat.queued() == ["the next one"] and len(chat.sent()) == 1
    page.locator("#stopBtn").click()
    assert "partial" in page.locator("#chatMessages").text_content()
    assert page.locator(".tool-call-status").text_content() == "no result"
    page.wait_for_function("window.__sent.length === 2")
    assert chat.sent() == ["a long task", "the next one"]
    assert chat.errors == []


def test_a_streamed_answer_is_followed_and_finished_blocks_keep_their_nodes(page):
    chat = Chat(page)
    chat.end_turn()
    page.route("**/static/vendor/js/*", lambda route: route.fulfill(path=str(STATIC / urlsplit(route.request.url).path[len("/static/"):])))
    page.reload()
    page.wait_for_function("window.__socket && window.__socket.readyState === 1 && document.querySelector('#chatMessages .message')")
    measured = page.evaluate("""async () => {
        const box = document.getElementById('chatMessages');
        const frame = () => new Promise(requestAnimationFrame);
        window.__socket.say({type: 'stream_start'});
        window.__socket.say({type: 'content', content: 'First paragraph.\\n\\n```python\\n'});
        await frame(); await frame();
        const first = document.querySelector('.message.streaming p');
        let behind = 0;
        for (let i = 0; i < 120; i++) {
            window.__socket.say({type: 'content', content: `line_${i} = ${i}\\n`});
            await frame(); await frame();
            behind = Math.max(behind, box.scrollHeight - box.scrollTop - box.clientHeight);
        }
        window.__socket.say({type: 'content', content: '```\\n'});
        window.__socket.say({type: 'stream_end'});
        return {behind, kept: first.isConnected, lines: document.querySelector('.message.assistant code').textContent.split('\\n').length};
    }""")
    assert measured["kept"] and measured["behind"] < 100 and measured["lines"] == 121
    assert chat.errors == []
