"""S-102: chat activity blocks in a real browser, without services or network.

Renders the chat template, serves it and the static assets from disk, stubs the
CDN libraries and the API, and replaces WebSocket with a fake so the page's own
handlers can be driven with a scripted event sequence.
"""
import json
import os
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

jinja2 = pytest.importorskip("jinja2")
sync_api = pytest.importorskip("playwright.sync_api")

REPO = Path(__file__).resolve().parent.parent
TEMPLATES = Path(os.environ.get("ARIA_WEB_TEMPLATES", REPO / "src" / "web" / "templates"))
STATIC = REPO / "src" / "web" / "static"
ORIGIN = "http://aria.test"
SESSION = "11111111-2222-3333-4444-555555555555"

CDN_STUBS = {
    "marked.min.js": """
        window.marked = {
            setOptions() {},
            parse: text => '<p>' + String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;') + '</p>',
        };
    """,
    "highlight.min.js": """
        window.hljs = {
            highlightElement() {},
            getLanguage: () => false,
            highlight: code => ({ value: code }),
            highlightAuto: code => ({ value: code }),
        };
    """,
}

FAKE_WEBSOCKET = """
    window.__sockets = [];
    window.WebSocket = class {
        constructor(url) {
            this.url = url;
            this.readyState = 1;
            window.__sockets.push(this);
            setTimeout(() => this.onopen && this.onopen({}), 0);
        }
        send() {}
        close() { this.readyState = 3; }
    };
    window.WebSocket.OPEN = 1;
"""

# Records every call the chat handlers make on the S-34 execution graph.
GRAPH_SPY = """
    () => {
        window.__graphCalls = [];
        const graph = window._execGraph;
        for (const name of ['reset', 'addUserInput', 'addLLMCall', 'addToolCall',
                            'completeToolCall', 'addFinalResponse', 'attachToMessage']) {
            const original = graph[name].bind(graph);
            graph[name] = (...args) => {
                window.__graphCalls.push([name, ...args.map(arg =>
                    arg instanceof Element ? '<element>' : typeof arg === 'number' && name === 'addFinalResponse' ? '<ms>' : arg)]);
                return original(...args);
            };
        }
    }
"""

# Direct children of each assistant bubble's body, in DOM order.
DESCRIBE_BUBBLES = """
    () => [...document.querySelectorAll('#chatMessages .message.assistant')].map(message => {
        const blocks = [];
        for (const el of message.querySelector('.message-body').children) {
            if (el.classList.contains('thinking-panel')) {
                blocks.push({ kind: 'thinking', text: el.querySelector('.thinking-content').textContent });
            } else if (el.classList.contains('tool-call-card')) {
                blocks.push({
                    kind: 'tool',
                    name: el.querySelector('.tool-name').textContent,
                    status: el.querySelector('.tool-call-status').textContent.trim(),
                    result: (el.querySelector('.tool-call-result')?.textContent || '').replace(/\\s+/g, ''),
                });
            } else if (el.classList.contains('message-content')) {
                blocks.push({ kind: 'answer', text: el.textContent.trim() });
            } else if (el.classList.contains('execution-graph-panel')) {
                blocks.push({ kind: 'graph', label: el.querySelector('.execution-graph-toggle').textContent.trim().replace(/\\s+/g, ' ') });
            } else if (!el.matches('.message-header, .message-time, .msg-context-badge, .msg-sources')) {
                blocks.push({ kind: 'other', html: el.outerHTML.slice(0, 120) });
            }
        }
        return blocks;
    })
"""


@pytest.fixture
def page():
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page()
            yield page
        finally:
            browser.close()


def _render_chat_page() -> str:
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATES)), autoescape=True)
    return env.get_template("engine_chat.html").render(
        session_id=SESSION, user_display_name="Tester", api_base_url="/api", ws_base_url="",
        ws_api_key="", api_port="8000", service_host="aria.test", litellm_port="0", build_ts=0,
        csrf_token=lambda: "", request=SimpleNamespace(path=f"/chat/{SESSION}"),
    )


def open_chat(page, history):
    """Open the chat page for SESSION with a canned message history; return page errors."""
    html = _render_chat_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def serve(route):
        url = urlsplit(route.request.url)
        name = url.path.rsplit("/", 1)[-1]
        if f"{url.scheme}://{url.netloc}" != ORIGIN:
            route.fulfill(status=200, content_type="application/javascript", body=CDN_STUBS.get(name, ""))
        elif url.path == f"/chat/{SESSION}":
            route.fulfill(status=200, content_type="text/html", body=html)
        elif url.path.startswith("/static/") and (STATIC / url.path[len("/static/"):]).is_file():
            route.fulfill(path=str(STATIC / url.path[len("/static/"):]))
        elif url.path == f"/api/engine/sessions/{SESSION}/messages":
            route.fulfill(status=200, content_type="application/json", body=json.dumps(history))
        elif url.path == f"/api/ws-token/{SESSION}":
            route.fulfill(status=200, content_type="application/json", body='{"token":"test-token"}')
        elif url.path.startswith("/api/"):
            route.fulfill(status=200, content_type="application/json", body="{}")
        else:
            route.fulfill(status=404, body="")

    page.route("**/*", serve)
    page.add_init_script(FAKE_WEBSOCKET)
    page.goto(f"{ORIGIN}/chat/{SESSION}")
    page.wait_for_function("window.__sockets.length > 0 && !!window.__sockets[0].onmessage")
    page.evaluate(GRAPH_SPY)
    return errors


def stream(page, events):
    page.evaluate(
        "events => events.forEach(e => window.__sockets.at(-1).onmessage({ data: JSON.stringify(e) }))",
        events,
    )


def bubbles(page):
    return page.evaluate(DESCRIBE_BUBBLES)


def graph_state(page):
    return page.evaluate("""() => ({
        calls: window.__graphCalls,
        nodes: window._execGraph.nodes.get().map(n => [n.id, n.label, n.level, n.color.border]),
        edges: window._execGraph.edges.get().map(e => [e.from, e.to, e.label]),
    })""")


TOOL_TURN_EVENTS = [
    {"type": "stream_start"},
    {"type": "iteration_start", "iteration": 1, "tool_calls_so_far": 0},
    {"type": "thinking", "content": "Plan: "},
    {"type": "thinking", "content": "look up x and y."},
    {"type": "content", "content": "Let me check both sources first."},
    {"type": "iteration_end", "iteration": 1, "has_tool_calls": True, "tool_count": 2},
    {"type": "tool_call", "name": "x", "arguments": "{\"q\": 1}", "id": "call_x"},
    {"type": "tool_result", "name": "x", "content": "{\"value\": 1}", "result": {"value": 1}, "status": "success",
     "error": None, "duration_ms": 12, "tool_call_id": "call_x", "id": "call_x", "success": True},
    {"type": "tool_call", "name": "y", "arguments": "{}", "id": "call_y"},
    {"type": "tool_result", "name": "y", "content": "{\"error\": \"boom\"}", "result": {"error": "boom"},
     "status": "error", "error": "boom", "duration_ms": 7, "tool_call_id": "call_y", "id": "call_y", "success": False},
    {"type": "iteration_start", "iteration": 2, "tool_calls_so_far": 2},
    {"type": "thinking", "content": "Now combine."},
    {"type": "content", "content": "Final "},
    {"type": "content", "content": "answer."},
    {"type": "iteration_end", "iteration": 2, "has_tool_calls": False, "tool_count": 0},
    {"type": "stream_end", "message_id": "m1", "finish_reason": "stop", "model": "test/model",
     "tokens_input": 10, "tokens_output": 20, "corrected_content": None},
]

TOOL_TURN_GRAPH_CALLS = [
    ["reset"],
    ["addLLMCall", 1],
    ["addToolCall", {"id": "call_x", "name": "x", "arguments": "{\"q\": 1}"}],
    ["completeToolCall", {"id": "call_x", "result": {"value": 1}, "error": None, "status": "success", "duration_ms": 12}],
    ["addToolCall", {"id": "call_y", "name": "y", "arguments": "{}"}],
    ["completeToolCall", {"id": "call_y", "result": {"error": "boom"}, "error": "boom", "status": "error", "duration_ms": 7}],
    ["addLLMCall", 2],
    ["addFinalResponse", "<ms>"],
    ["attachToMessage", "<element>"],
]


def test_activity_live_stream_keeps_blocks_separate_and_in_order(page):
    errors = open_chat(page, history=[])
    stream(page, TOOL_TURN_EVENTS)

    [blocks] = bubbles(page)
    assert blocks == [
        {"kind": "graph", "label": blocks[0].get("label")},
        {"kind": "thinking", "text": "Plan: look up x and y."},
        {"kind": "tool", "name": "x", "status": "✓ complete", "result": '{"value":1}'},
        {"kind": "tool", "name": "y", "status": "✗ error", "result": "boom"},
        {"kind": "thinking", "text": "Now combine."},
        {"kind": "answer", "text": "Final answer."},
    ]
    assert "Execution Graph — 2 LLM calls, 2 tools" in blocks[0]["label"]

    # Graph: same calls as before S-102, same nodes, edges and status colours.
    graph = graph_state(page)
    assert graph["calls"] == TOOL_TURN_GRAPH_CALLS
    assert [(n[0], n[3]) for n in graph["nodes"]] == [
        ("llm_1", "#4a9fd4"), ("tool_call_x", "#2ea86f"), ("tool_call_y", "#d44a4a"),
        ("llm_2", "#4a9fd4"), ("response", "#9b59d4"),
    ]
    assert graph["edges"] == [
        ["llm_1", "tool_call_x", "call"], ["llm_1", "tool_call_y", "call"],
        ["llm_1", "llm_2", ""], ["llm_2", "response", ""],
    ]

    # Every block collapses on its own.
    message = page.locator("#chatMessages .message.assistant")
    toggles = message.locator(".thinking-toggle")
    contents = message.locator(".thinking-content")
    assert [contents.nth(i).is_visible() for i in range(2)] == [False, False]
    toggles.nth(1).click()
    assert [contents.nth(i).is_visible() for i in range(2)] == [False, True]
    cards = message.locator(".tool-call-card")
    assert cards.nth(0).locator(".tool-call-body").is_hidden()
    cards.nth(0).locator(".tool-call-header").click()
    assert cards.nth(0).locator(".tool-call-body").is_visible()
    assert [contents.nth(i).is_visible() for i in range(2)] == [False, True]
    assert errors == []


def test_activity_live_plain_answer_has_no_panels_and_accepts_corrected_answer(page):
    errors = open_chat(page, history=[])
    stream(page, [
        {"type": "stream_start"},
        {"type": "iteration_start", "iteration": 1, "tool_calls_so_far": 0},
        {"type": "content", "content": "partial text"},
        {"type": "stream_end", "message_id": "m1", "model": "test/model", "corrected_content": "Real answer"},
    ])

    assert bubbles(page) == [[{"kind": "answer", "text": "Real answer"}]]
    assert graph_state(page)["calls"] == [["reset"], ["addLLMCall", 1]]
    assert errors == []


def _row(role, content="", **fields):
    return {"id": f"row-{_row.count}", "session_id": SESSION, "role": role, "content": content,
            "created_at": "2026-01-01T00:00:00+00:00", **fields}


def _history():
    _row.count = 0
    call = lambda name, call_id=None: {**({"id": call_id} if call_id else {}), "function": {"name": name, "arguments": "{}"}}
    tool_row = lambda call_id, name, content: _row(
        "tool", content, tool_call_id=call_id, tool_results={"tool_call_id": call_id, "name": name})
    trace = {
        "iterations": 2, "total_tools": 2, "latency_ms": 1500,
        "tools": [{"name": "x", "id": "call_x", "success": True}, {"name": "y", "id": "call_y", "success": False}],
        "nodes": [{"id": "llm_1", "label": "LLM #1"}, {"id": "tool_call_x", "label": "x"},
                  {"id": "tool_call_y", "label": "y"}, {"id": "llm_2", "label": "LLM #2"},
                  {"id": "response", "label": "Response"}],
        "edges": [{"from": "llm_1", "to": "tool_call_x"}, {"from": "llm_1", "to": "tool_call_y"},
                  {"from": "tool_call_x", "to": "llm_2"}, {"from": "tool_call_y", "to": "llm_2"},
                  {"from": "llm_2", "to": "response"}],
    }
    return [
        # 1. Streamed turn saved with step boundaries; "🌟" is one code point, two UTF-16 units.
        _row("user", "first"),
        _row("assistant", "Let me check both sources before I answer.", tool_calls=[call("x", "call_x"), call("y", "call_y")]),
        tool_row("call_x", "x", '{"turn": 1}'),
        tool_row("call_y", "y", '{"error": "boom"}'),
        _row("assistant", "OK", thinking="a🌟B", model="test/model",
             tool_calls=[call("x", "call_x"), call("y", "call_y")],
             tool_results=[{"tool_call_id": "call_x", "name": "x", "content": '{"turn": 1}', "success": True},
                           {"tool_call_id": "call_y", "name": "y", "content": '{"error": "boom"}', "success": False}],
             metadata={"exec_trace": trace, "turn_state": {"current": "finalized"},
                       "activity_steps": [{"end": 2, "first_call": 0}, {"end": 3, "first_call": 2}]}),
        # 2. Turn saved before S-102 (no boundaries): reuses call_x and has two calls without ids.
        _row("user", "second"),
        _row("assistant", "", tool_calls=[call("x", "call_x"), call("anon"), call("anon")]),
        tool_row("call_x", "x", '{"turn": 2}'),
        _row("assistant", "Legacy answer", thinking="old <b>reasoning</b>",
             tool_calls=[call("x", "call_x"), call("anon"), call("anon")],
             tool_results=[{"tool_call_id": "call_x", "name": "x", "content": '{"turn": 2}', "success": True},
                           {"name": "anon", "content": '{"n": 1}', "success": True},
                           {"name": "anon", "content": '{"n": 2}', "success": True}]),
        # 3. Boundaries that do not describe the stored thinking are ignored.
        _row("user", "third"),
        _row("assistant", "Guarded", thinking="short", metadata={
            "turn_state": {"current": "finalized"}, "activity_steps": [{"end": 99, "first_call": 0}]}),
        # 4. Turn cut off before its closing row: one call never got a result.
        _row("user", "fourth"),
        _row("assistant", "", tool_calls=[call("x", "call_x"), call("anon"), call("anon")]),
        tool_row("call_x", "x", '{"turn": 4}'),
    ]


def test_activity_reloaded_history_matches_live_order_and_falls_back_without_boundaries(page):
    errors = open_chat(page, history=_history())

    streamed, legacy, guarded, cut_off = bubbles(page)
    assert streamed == [
        {"kind": "graph", "label": "▶ Execution Graph — 2 LLM calls, 2 tools, 1.5s"},
        {"kind": "thinking", "text": "a🌟"},
        {"kind": "tool", "name": "x", "status": "✓ complete", "result": '{"turn":1}'},
        {"kind": "tool", "name": "y", "status": "✗ error", "result": '{"error":"boom"}'},
        {"kind": "thinking", "text": "B"},
        {"kind": "answer", "text": "OK"},
    ]
    assert legacy == [
        {"kind": "thinking", "text": "old <b>reasoning</b>"},
        {"kind": "tool", "name": "x", "status": "✓ complete", "result": '{"turn":2}'},
        {"kind": "tool", "name": "anon", "status": "✓ complete", "result": '{"n":1}'},
        {"kind": "tool", "name": "anon", "status": "✓ complete", "result": '{"n":2}'},
        {"kind": "answer", "text": "Legacy answer"},
    ]
    assert guarded == [{"kind": "thinking", "text": "short"}, {"kind": "answer", "text": "Guarded"}]
    assert cut_off == [
        {"kind": "tool", "name": "x", "status": "✓ complete", "result": '{"turn":4}'},
        {"kind": "tool", "name": "anon", "status": "no result", "result": ""},
        {"kind": "tool", "name": "anon", "status": "no result", "result": ""},
        {"kind": "answer", "text": ""},
    ]

    # The reloaded graph still opens and draws from the stored trace.
    graph = page.locator("#chatMessages .message.assistant").first.locator(".execution-graph-panel")
    graph.locator(".execution-graph-toggle").click()
    assert graph.locator(".execution-graph-container canvas").count() == 1
    assert errors == []


def _delegated(count, no_answer=False):
    """The turn that handed on ``count`` tasks, with later talk below it, and the snapshot of that work."""
    entries, details, calls, results = [], {}, [], []
    for at in range(count):
        def key(kind, at=at):
            return f"{kind}{at:07d}-1111-4111-8111-111111111111"
        words = "There is no answer to this: the model wrote a tool call as text." if no_answer else f"Result {at}. " + "words " * 60
        entries.append({
            "entry_id": key("a"), "agent_id": "creator" if at % 2 else "analyst", "state": "closed", "terminal_time_known": True,
            "claim_generation": key("b"), "reserved_turn_id": key("c"), "child_session_id": key("d"), "adopted": True,
            "completion": {"session_id": key("d"), "turn_id": key("c"), "assistant_message_id": key("e"), "no_answer": no_answer,
                           "outcome": "failed" if no_answer else "done", "answer": {"content": words, "content_truncated": False}}})
        details[key("a")] = {"state": "failed" if no_answer else "done", "task": f"Find date {at}"}
        calls.append({"id": f"call{at}", "function": {"name": "agent_manager__start_background_delegation",
                                                     "arguments": json.dumps({"task": f"Find date {at}", "focus": "research"})}})
        results.append({"tool_call_id": f"call{at}", "name": calls[-1]["function"]["name"], "success": True,
                        "content": json.dumps({"success": True, "data": {"entry": key("a"), "state": "queued"}})})
    talk = [{"id": f"m{at}", "role": "user" if at % 2 else "assistant", "content": f"Line {at} " + "talk " * 40,
             "created_at": f"2026-12-22T10:{at:02d}:00+00:00"} for at in range(2, 30)]
    history = [{"id": "m0", "role": "user", "content": "Find them", "created_at": "2026-12-22T10:00:00+00:00"},
               {"id": "m1", "role": "assistant", "content": "Handed on.", "created_at": "2026-12-22T10:01:00+00:00",
                "tool_calls": calls, "tool_results": results}, *talk]
    return history, {"parent_session_id": SESSION, "scope_available": True, "complete": True, "entries": entries, "details": details}


@pytest.mark.parametrize("width,height", [(1280, 800), (390, 760)])
@pytest.mark.parametrize("count", [1, 5])
def test_delegated_work_stands_at_its_turn_and_one_line_says_so_when_it_is_out_of_view(page, count, width, height):
    page.set_viewport_size({"width": width, "height": height})
    history, snapshot = _delegated(count, no_answer=True)
    page.route("**/delegation-snapshot/**", lambda route: route.fallback())
    errors = open_chat(page, history)
    page.route("**/delegation-snapshot/**", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(snapshot)))
    page.wait_for_selector("#delegationSnapshot .delegation-card", state="attached", timeout=9000)
    page.evaluate("() => { const list = document.getElementById('chatMessages'); list.style.scrollBehavior = 'auto'; list.scrollTop = list.scrollHeight; }")
    page.wait_for_selector("#delegationLine:not([hidden])")
    seen = page.evaluate("""() => {
        const line = document.getElementById('delegationLine'), block = document.getElementById('delegationSnapshot');
        return { height: line.getBoundingClientRect().height, text: line.textContent,
                 after: !!block.previousElementSibling?.querySelector('.handed-over, .tool-call-card'),
                 wide: document.documentElement.scrollWidth <= innerWidth };
    }""")
    assert seen["height"] < 32 and f"{count} ended" in seen["text"] and seen["after"] and seen["wide"]
    page.click("#delegationLine")
    page.wait_for_selector("#delegationLine", state="hidden")
    assert page.locator("#delegationSnapshot").inner_text().count("Stopped before it had an answer") == count
    if folder := os.environ.get("ARIA_SCREENSHOTS"):
        page.screenshot(path=f"{folder}/delegated-{count}-{width}.png")
    page.locator(".delegation-card-again").first.click()
    assert "Find date" in page.input_value("#chatInput")
    assert errors == []


@pytest.mark.parametrize("width", [390, 1280])
def test_a_long_title_of_the_session_list_ends_before_the_buttons_of_its_row(page, width):
    page.set_viewport_size({"width": width, "height": 800})
    open_chat(page, [])
    gap = page.evaluate("""() => {
        const list = document.querySelector('#sessionList, .session-list'); let shown = list;
        for (; shown; shown = shown.parentElement) if (getComputedStyle(shown).display === 'none') shown.style.display = 'block';
        list.innerHTML = `<div class="session-item"><div class="session-item-title"><span>${'A very long title '.repeat(20)}</span></div>
            <div class="session-item-actions"><button class="session-action-btn">a</button><button class="session-action-btn">b</button></div></div>`;
        const title = list.querySelector('.session-item-title'), box = title.getBoundingClientRect();
        const end = box.right - parseFloat(getComputedStyle(title).paddingRight);
        return { gap: list.querySelector('.session-item-actions').getBoundingClientRect().left - end,
                 dots: getComputedStyle(title).textOverflow };
    }""")
    assert gap["gap"] >= 2 and gap["dots"] == "ellipsis"
