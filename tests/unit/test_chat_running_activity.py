"""Running session discovery and stored transcripts in a service-free browser."""
from urllib.parse import urlsplit

from tests.test_chat_activity_dom import (
    CDN_STUBS,
    FAKE_WEBSOCKET,
    ORIGIN,
    SESSION,
    STATIC,
    _render_chat_page,
)
from tests.test_chat_activity_dom import page as page

OTHER = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def open_running_chat(page, *, kind="cron", history=None, metadata=None, archived=False):
    state = {
        "running": False,
        "history": list(history or []),
        "reads": 0,
        "sessions": [
            {"id": SESSION, "session_type": kind, "message_count": 1, "turn_running": False,
             "metadata": metadata or {}, "status": "archived" if archived else "active"},
            {"id": OTHER, "session_type": "cron", "message_count": 1, "turn_running": False},
        ],
    }
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def serve(route):
        url = urlsplit(route.request.url)
        if f"{url.scheme}://{url.netloc}" != ORIGIN:
            route.fulfill(status=200, content_type="application/javascript", body=CDN_STUBS.get(url.path.rsplit("/", 1)[-1], ""))
        elif url.path == f"/chat/{SESSION}":
            route.fulfill(status=200, content_type="text/html", body=_render_chat_page())
        elif url.path == "/static/js/utils.js":
            script = (STATIC / "js" / "utils.js").read_text()
            route.fulfill(content_type="application/javascript", body=script + """
                window.pollWhenVisible = (task, ms) => {
                    window.__chatPoll = task; window.__pollMs = ms; return 42;
                };
            """)
        elif url.path.startswith("/static/") and (STATIC / url.path[len("/static/"):]).is_file():
            route.fulfill(path=str(STATIC / url.path[len("/static/"):]))
        elif url.path == "/api/engine/sessions":
            state["sessions"][0]["turn_running"] = state["running"]
            route.fulfill(json={"sessions": state["sessions"]})
        elif url.path == f"/api/engine/sessions/{SESSION}/messages":
            state["reads"] += 1
            route.fulfill(json=state["history"])
        elif url.path == f"/api/engine/sessions/{OTHER}/messages":
            route.fulfill(json=[{"role": "user", "content": "other transcript"}])
        elif url.path == f"/api/engine/sessions/{OTHER}":
            route.fulfill(json={"title": "Other"})
        elif url.path == f"/api/ws-token/{SESSION}":
            route.fulfill(json={"token": "test-token"})
        else:
            route.fulfill(status=200 if url.path.startswith("/api/") else 404, json={})

    page.route("**/*", serve)
    page.add_init_script(FAKE_WEBSOCKET)
    page.goto(f"{ORIGIN}/chat/{SESSION}")
    page.add_style_tag(content="*, *::before, *::after { animation: none !important; transition: none !important; }")
    page.wait_for_function("document.getElementById('readOnlyBanner')")
    return state, errors


def poll(page):
    page.evaluate("() => window.__chatPoll()")


def test_manual_scheduled_disclosure_starts_visible_and_supports_keyboard(page):
    text = "WORK_CYCLE CONTRACT (synthetic fixture)\n" + "ordinary user text " * 80
    text += "\nPrevious result: fixture\nWorking memory: fixture"
    state, errors = open_running_chat(page, history=[
        {"id": "long-user", "role": "user", "content": text},
        {"id": "short-user", "role": "user", "content": "WORK_CYCLE CONTRACT"},
    ], metadata={"job_name": "Fixture Job"})
    toggle = page.locator(".scheduled-message-toggle")
    assert toggle.count() == 1
    assert toggle.text_content() == "▶Fixture Job"
    body = page.locator("#" + toggle.get_attribute("aria-controls"))
    assert body.is_visible()
    assert "Previous result: fixture" in body.text_content()
    assert "Working memory: fixture" in body.text_content()
    original_html = body.inner_html()
    assert toggle.get_attribute("aria-expanded") == "true"
    toggle.focus()
    toggle.press("Enter")
    assert body.is_hidden()
    assert toggle.get_attribute("aria-expanded") == "false"
    assert toggle.get_attribute("aria-label").startswith("Expand message")
    toggle.press("Space")
    assert body.is_visible()
    assert body.inner_html() == original_html
    assert state["history"][0]["content"] == text
    assert ("ordinary user text " * 80).strip() in body.text_content()
    assert page.locator(".message.user").nth(1).locator(".message-content").is_visible()
    assert errors == []


def test_scheduled_disclosure_threshold_counts_unicode_code_points(page):
    open_running_chat(page, history=[
        {"id": "ascii-short", "role": "user", "content": "a" * 999},
        {"id": "ascii-long", "role": "user", "content": "a" * 1000},
        {"id": "emoji-short", "role": "user", "content": "🧡" * 999},
        {"id": "emoji-long", "role": "user", "content": "🧡" * 1000},
    ])
    messages = page.locator(".message.user")
    assert messages.count() == 4
    assert [messages.nth(i).locator(".scheduled-message-toggle").count() for i in range(4)] == [0, 1, 0, 1]


def test_manual_scheduled_disclosure_retains_choice_across_refresh_and_switch(page):
    state, errors = open_running_chat(page, history=[
        {"id": "long-user", "role": "user", "content": "fixture " * 160},
        {"role": "assistant", "content": "first answer"},
    ], metadata={"job_name": "Fixture Job"})
    toggle = page.locator(".scheduled-message-toggle")
    assert toggle.get_attribute("aria-expanded") == "true"
    toggle.click()
    state["running"] = True
    poll(page)
    state["history"].append({"role": "assistant", "content": "next answer"})
    state["running"] = False
    poll(page)
    page.wait_for_function("document.querySelectorAll('.message.assistant').length === 1 && document.querySelector('.message.assistant').textContent.includes('next answer')")
    assert toggle.get_attribute("aria-expanded") == "false"
    state["history"][0]["content"] += " changed"
    page.evaluate("sid => switchSession(sid)", OTHER)
    page.evaluate("sid => switchSession(sid)", SESSION)
    toggle = page.locator(".scheduled-message-toggle")
    assert toggle.get_attribute("aria-expanded") == "false"
    toggle.click()
    assert " changed" in page.locator(".scheduled-message-panel .message-content").text_content()
    assert errors == []


def test_manual_disclosure_archive_fallback_and_escaping(page):
    name = '<img src=x onerror="window.__injected=true"> & "job"'
    text = '<script>window.__injected=true</script>\n' + "fixture " * 160
    state, errors = open_running_chat(page, history=[
        {"id": "long-user", "role": "user", "content": text},
    ], metadata={"job_name": name}, archived=True)
    toggle = page.locator(".scheduled-message-toggle")
    assert toggle.text_content() == "▶" + name
    assert toggle.get_attribute("aria-expanded") == "true"
    assert page.locator(".scheduled-message-panel img, .scheduled-message-panel script").count() == 0
    assert page.evaluate("window.__injected === undefined")
    for theme in ("light", "dark"):
        page.evaluate("theme => document.documentElement.dataset.theme = theme", theme)
        assert toggle.is_visible()
        toggle.click()
        assert page.locator(".scheduled-message-panel .message-content").is_hidden()
        toggle.click()
        assert page.locator(".scheduled-message-panel .message-content").is_visible()
    state["sessions"][0]["metadata"] = {"job_name": {"not": "a name"}}
    page.evaluate("sid => switchSession(sid)", OTHER)
    page.evaluate("async sid => { await loadSessions(); await switchSession(sid); }", SESSION)
    assert page.locator(".scheduled-message-toggle").text_content() == "▶Scheduled message"
    assert errors == []


def test_interactive_contract_text_and_external_scheduled_messages_stay_unfolded(page):
    history = [{"id": "ordinary", "role": "user", "content": "WORK_CYCLE CONTRACT " * 80}]
    state, errors = open_running_chat(page, kind="interactive", history=history,
                                      metadata={"job_name": "Not a scheduled session"})
    assert page.locator(".scheduled-message-toggle").count() == 0
    assert page.locator(".message-content").is_visible()
    state["sessions"][0]["session_type"] = "cron"
    state["history"][0]["participant_kind"] = "external_actor"
    page.evaluate("sid => switchSession(sid)", OTHER)
    page.evaluate("async sid => { await loadSessions(); await switchSession(sid); }", SESSION)
    assert page.locator(".scheduled-message-toggle").count() == 0
    assert page.locator(".message-content").is_visible()
    assert errors == []


def test_discovers_running_and_refreshes_once_on_completion(page):
    state, errors = open_running_chat(page)
    assert page.evaluate("window.__pollMs") == 20000
    state["running"] = True
    poll(page)
    notice = page.locator("#runningTurnNotice")
    assert notice.is_visible()
    assert "Aria is working" in notice.text_content()
    assert page.locator("#chatMessages .message").count() == 0

    state["history"] = [{"role": "assistant", "content": "finished"}]
    state["running"] = False
    poll(page)
    page.wait_for_function("document.querySelector('#chatMessages .message.assistant')?.textContent.includes('finished')")
    assert notice.is_hidden()
    assert page.locator("#chatMessages .message").count() == 1
    reads = state["reads"]
    poll(page)
    assert state["reads"] == reads
    assert errors == []


def test_completion_refresh_preserves_scroll_and_unchanged_dom(page):
    history = [{"role": "user", "content": f"message {i} " * 25} for i in range(50)]
    state, errors = open_running_chat(page, history=history)
    page.wait_for_function("document.querySelectorAll('#chatMessages .message').length === 50")
    state["running"] = True
    poll(page)
    page.evaluate("""() => {
        const c = document.getElementById('chatMessages');
        c.style.scrollBehavior = 'auto'; c.scrollTop = 100;
        c.querySelector('.message').dataset.preserved = 'yes';
    }""")
    state["running"] = False
    with page.expect_response(f"**/sessions/{SESSION}/messages?limit=*"):
        poll(page)
    page.wait_for_timeout(50)
    assert page.locator("#chatMessages .message").first.get_attribute("data-preserved") == "yes"
    # Chromium's native anchoring may round by two pixels when the run notice collapses.
    assert abs(page.evaluate("document.getElementById('chatMessages').scrollTop") - 100) <= 2

    state["running"] = True
    poll(page)
    state["history"].append({"role": "assistant", "content": "new final"})
    state["running"] = False
    poll(page)
    page.wait_for_function("document.querySelector('#chatMessages .message.assistant')?.textContent.includes('new final')")
    assert page.locator("#chatMessages .message").count() == 51
    assert abs(page.evaluate("document.getElementById('chatMessages').scrollTop") - 100) <= 2
    assert errors == []


def test_missing_list_entry_is_not_a_completion_but_later_false_is(page):
    state, errors = open_running_chat(page)
    state["running"] = True
    poll(page)
    sessions = state["sessions"]
    state["sessions"] = [sessions[1]]
    state["running"] = False
    reads = state["reads"]
    poll(page)
    assert state["reads"] == reads
    state["history"] = [{"role": "assistant", "content": "finished after omission"}]
    state["sessions"] = sessions
    poll(page)
    page.wait_for_function("document.querySelector('#chatMessages .message.assistant')?.textContent.includes('finished after omission')")
    assert errors == []


def test_completion_keeps_expanded_existing_activity(page):
    state, errors = open_running_chat(page, history=[{
        "role": "assistant", "content": "previous answer", "thinking": "previous reasoning",
        "metadata": {"turn_state": "completed"},
    }])
    toggle = page.locator(".thinking-toggle")
    toggle.click()
    sources = page.locator(".msg-sources").first
    sources.locator("summary").click()
    assert "expanded" in toggle.get_attribute("class")
    assert sources.evaluate("el => el.open")
    state["running"] = True
    poll(page)
    state["history"].append({"role": "assistant", "content": "next answer"})
    state["running"] = False
    poll(page)
    page.wait_for_function("document.querySelectorAll('#chatMessages .message').length === 2")
    page.wait_for_function("document.querySelectorAll('.msg-sources').length === 2")
    assert "expanded" in toggle.get_attribute("class")
    assert sources.evaluate("el => el.open")
    assert errors == []


def test_late_completion_response_cannot_replace_switched_session(page):
    state, errors = open_running_chat(page)
    state["running"] = True
    poll(page)
    page.evaluate("""sid => {
        const original = window.fetch;
        window.fetch = (...args) => {
            if (String(args[0]).includes(`/sessions/${sid}/messages`)) {
                return new Promise(resolve => {
                    window.__releaseHistory = () => resolve(new Response(JSON.stringify([{role:'assistant', content:'stale answer'}]),
                        {status:200, headers:{'Content-Type':'application/json'}}));
                });
            }
            return original(...args);
        };
    }""", SESSION)
    state["running"] = False
    poll(page)
    page.wait_for_function("!!window.__releaseHistory")
    page.evaluate("sid => switchSession(sid)", OTHER)
    page.wait_for_function("document.querySelector('#chatMessages .message')?.textContent.includes('other transcript')")
    page.evaluate("window.__releaseHistory()")
    page.wait_for_timeout(100)
    assert "stale answer" not in page.locator("#chatMessages").text_content()
    assert errors == []


def test_new_run_invalidates_an_older_completion_response(page):
    state, errors = open_running_chat(page)
    state["running"] = True
    poll(page)
    page.evaluate("""sid => {
        window.__originalFetch = window.fetch;
        window.fetch = (...args) => String(args[0]).includes(`/sessions/${sid}/messages`)
            ? new Promise(resolve => {
                window.__releaseHistory = () => resolve(new Response(JSON.stringify([{role:'assistant', content:'old run'}]),
                    {status:200, headers:{'Content-Type':'application/json'}}));
            })
            : window.__originalFetch(...args);
    }""", SESSION)
    state["running"] = False
    poll(page)
    page.wait_for_function("!!window.__releaseHistory")
    state["running"] = True
    poll(page)
    state["running"] = False
    state["history"] = [{"role": "assistant", "content": "new run"}]
    poll(page)
    page.evaluate("window.fetch = window.__originalFetch; window.__releaseHistory()")
    page.wait_for_timeout(100)
    assert "old run" not in page.locator("#chatMessages").text_content()
    poll(page)
    page.wait_for_function("document.querySelector('#chatMessages .message.assistant')?.textContent.includes('new run')")
    assert errors == []


def test_running_refresh_does_not_replace_a_live_stream(page):
    state, errors = open_running_chat(page, kind="interactive")
    page.wait_for_function("window.__sockets.length && !!window.__sockets[0].onmessage")
    state["running"] = True
    poll(page)
    page.evaluate("""() => {
        const socket = window.__sockets[0];
        socket.onmessage({data: JSON.stringify({type:'stream_start'})});
        socket.onmessage({data: JSON.stringify({type:'content', content:'live response'})});
    }""")
    page.wait_for_function("document.getElementById('chatMessages').textContent.includes('live response')")  # painted on the next frame
    state["running"] = False
    state["history"] = [{"role": "assistant", "content": "old stored response"}]
    poll(page)
    assert "live response" in page.locator("#chatMessages").text_content()
    assert "old stored response" not in page.locator("#chatMessages").text_content()
    assert errors == []


def test_stream_start_invalidates_an_inflight_completion_refresh(page):
    state, errors = open_running_chat(page, kind="interactive")
    page.wait_for_function("window.__sockets.length && !!window.__sockets[0].onmessage")
    state["running"] = True
    poll(page)
    page.evaluate("""sid => {
        const original = window.fetch;
        window.fetch = (...args) => String(args[0]).includes(`/sessions/${sid}/messages`)
            ? new Promise(resolve => {
                window.__releaseHistory = () => resolve(new Response(JSON.stringify([{role:'assistant', content:'stale answer'}]),
                    {status:200, headers:{'Content-Type':'application/json'}}));
            })
            : original(...args);
    }""", SESSION)
    state["running"] = False
    poll(page)
    page.wait_for_function("!!window.__releaseHistory")
    page.evaluate("""() => {
        const socket = window.__sockets[0];
        socket.onmessage({data: JSON.stringify({type:'stream_start'})});
        socket.onmessage({data: JSON.stringify({type:'content', content:'live response'})});
        window.__releaseHistory();
    }""")
    page.wait_for_timeout(100)
    assert "live response" in page.locator("#chatMessages").text_content()
    assert "stale answer" not in page.locator("#chatMessages").text_content()
    assert errors == []


def test_switching_away_from_a_stream_ignores_old_socket_events(page):
    _, errors = open_running_chat(page, kind="interactive")
    page.wait_for_function("window.__sockets.length && !!window.__sockets[0].onmessage")
    page.evaluate("""() => {
        window.__sockets[0].onmessage({data: JSON.stringify({type:'stream_start'})});
        window.__sockets[0].onmessage({data: JSON.stringify({type:'content', content:'old live'})});
    }""")
    page.evaluate("sid => switchSession(sid)", OTHER)
    page.wait_for_function("document.querySelector('#chatMessages .message')?.textContent.includes('other transcript')")
    page.evaluate("window.__sockets[0].onmessage({data: JSON.stringify({type:'stream_start'})})")
    assert "old live" not in page.locator("#chatMessages").text_content()
    assert page.locator("#chatMessages .message.streaming").count() == 0
    assert errors == []
