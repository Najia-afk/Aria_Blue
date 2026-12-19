# S-182: Chat on a phone — the composer is clipped and the conversation does not scroll
**Epic:** E13 — Sprint 12 | **Priority:** P0 | **Points:** 2 | **Phase:** 4
**Status:** Ready, not implemented (written 2026-12-18)

## What this changes for Aria
- None of her tools, arguments, answers or prompts change. No API route, skill, prompt or job is touched: one template and one new test file.
- Najia can read her messages and answer her from a phone. Chat is the channel through which the operator answers her (`council/COUNCIL-1-aria.md`, track 8).
- The chat page she may open with her browser tool is laid out exactly as before at widths above 768 px (same rectangles before and after at 1440×900 and at 769×800). At 768 px and below, the site footer no longer shows under the chat.
- Nothing is withdrawn.

Baseline for every line number and BEFORE block: tag `pre-s12-programme` (commit `a5456c1`). Source: `reviews/REVIEW-5-ux.md`, finding 1 (R5-1), measured again on 2026-12-18 with the test of Fix 3.

**Assumption (RESOLUTION section 6, B-110): Safari on iPhone, both themes.** Safari was not run: the Playwright of the host venv has Chromium only, and no package may be installed. Every number below comes from headless Chromium with a 390×844 viewport (an iPhone 14 in portrait, in CSS pixels). The cause is a rule of the flexbox specification, not a behaviour of one browser.

**Where the brief and the source differ.** The brief of this ticket says "the session list does not scroll". At the tag the session list scrolls (614 px high, 3,455 px of content, `overflow-y: auto`). The list that does not scroll is the message list, as R5-1 says. The fix repairs the message list; the test pins both lists.

## Problem
Measured at the tag with 80 messages and 60 sessions at 390×844; the dark and the light theme give the same numbers.
1. **The composer is off the screen and cannot be reached.** `.chat-container` is 780 px high (from 65 to 845) and clips its content (`src/web/templates/engine_chat.html:8-13`, `overflow: hidden` at `:12`). `.chat-main` inside it is 15,028 px high (`:15-20`). The text field `#chatInput` starts at 15,025 px, which is 14,181 px below the bottom of the screen.
2. **The message list does not scroll.** `.chat-messages` has `overflow-y: auto` (`:72-77`), but it is as high as its content (client height 14,893, scroll height 14,893), so there is nothing to scroll.
3. **Scrolling the page does not help.** The page moves by 222 px: the site footer with its margin, 221 px (`src/web/templates/base.html:515-532`), and the 1 px noted under "Not changed". The text field is then at 14,803 px.
4. Above 768 px none of this happens: at 1440×900 and at 769×800 `.chat-main` is as high as its container.

## Root Cause
- At 768 px and below the container becomes a column (`engine_chat.html:1005-1006`: `.chat-container { flex-direction: column; }`) and the session drawer leaves the flow (`position: fixed`, `:1011-1020`). `.chat-main` is then the only flex item and the main axis is vertical.
- `.chat-main` has `flex: 1` and `min-width: 0` (`:16`, `:19`) and no `min-height`. The initial `min-height: auto` of a flex item means "not smaller than its content" along the main axis (CSS Flexible Box Layout 1, section 4.5). The content of `.chat-main` is the chat header, every message and the composer, so the item takes the height of the whole conversation and overflows the 780 px container, which clips it.
- `.chat-messages` (`flex: 1; overflow-y: auto`) never overflows, because its parent gives it all the height it asks for.
- In the row layout the vertical axis is the cross axis: the item is stretched to the container's height and the minimum does not apply. Line 19 already sets `min-width: 0` for the row layout; the column layout needs the same for the height.
- The session list is not affected: in the phone layout the drawer has a height of its own (`top: 64px; bottom: 0`, `:1013-1015`) and `.session-list` is `flex: 1; overflow-y: auto` inside it (`:777-781`).

## Fix
All CSS of the chat is in the `<style>` block of the template (`engine_chat.html:6-1043`, inside `{% block extra_css %}`), so it is loaded on the chat page only. No markup and no script changes.

### 1. `src/web/templates/engine_chat.html`: the chat column may shrink
**BEFORE** (lines 15-20)
```css
.chat-main {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-width: 0;
}
```
**AFTER**
```css
.chat-main {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-width: 0;
    /* S-182: in the phone layout this is a column item; without this it grows to the height
       of the whole conversation and pushes the composer out of the clipped container. */
    min-height: 0;
}
```

### 2. `src/web/templates/engine_chat.html`: on a phone only the two lists scroll
**BEFORE** (lines 1005-1007)
```css
@media (max-width: 768px) {
    .chat-container { flex-direction: column; }
    .chat-messages { padding: 12px; }
```
**AFTER**
```css
@media (max-width: 768px) {
    .chat-container { flex-direction: column; }
    /* S-182: on a phone only the two lists scroll. The site footer made the page scroll under
       the chat, and at the end of a list the gesture moved the page instead of the list. */
    body > footer { display: none; }
    .chat-messages, .session-list { overscroll-behavior: contain; }
    .chat-messages { padding: 12px; }
```

Why each line:
- `min-height: 0` goes into the base rule beside `min-width: 0`. In the row layout it changes nothing (cross axis); the measurements at 1440×900 and 769×800 are identical before and after.
- `body > footer { display: none; }` removes the 221 px by which the page scrolled under the chat (review 5, proposed ticket 1: "drop footer on chat"). The rule sits in the chat template, so no other page loses its footer, and screens wider than 768 px keep it.
- `overscroll-behavior: contain` keeps a gesture that reaches the end of a list inside that list. Safari supports it from version 16; an older Safari ignores the line and behaves as today.
- Already right for Safari and kept: `100dvh` after the `100vh` fallback (`:10-11`), `env(safe-area-inset-bottom)` under the composer and the drawer (`:500`, `:1008`, `:1019`), 16 px text in the fields so that Safari does not zoom on focus (`:1041`), `viewport-fit=cover` (`base.html:5`).

After the fix, same content and viewport: `.chat-main` 65 to 845; message list 119 to 764 (645 px) over 14,893 px of content; text field 777 to 827; send button 783 to 827; the page moves by 1 px; the session list is unchanged (230 to 844).

### 3. Test: the measurement, without a phone
**NEW FILE `tests/test_chat_phone_layout.py`**
```python
"""S-182: the chat on a phone, measured in a headless browser at 390x844. No services, no network.

Same harness as test_chat_activity_dom.py: the template rendered from disk, the API answered by the
test. The conversation and the session list are both longer than the screen. Runs once per theme.
"""
import json
from urllib.parse import urlsplit

import pytest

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


def open_phone_chat(page, theme):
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
            route.fulfill(status=200, content_type="application/json", body=json.dumps(SESSIONS))
        else:
            route.fulfill(status=200 if url.path.startswith("/api/") else 404, content_type="application/json", body="{}")

    page.set_viewport_size(PHONE)
    page.route("**/*", serve)
    page.add_init_script(FAKE_WEBSOCKET)
    page.add_init_script(f"localStorage.setItem('aria-theme', '{theme}')")
    page.goto(f"{ORIGIN}/chat/{SESSION}")
    page.wait_for_function("document.querySelectorAll('#chatMessages .message').length === 80")
    page.wait_for_function("document.querySelectorAll('#sessionList .session-item').length === 60")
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
```
Checked on a copy of the tag: without the fix both cases fail at `at["main"]["bottom"] <= …` (15093.19 against 845.5); with Fix 1 alone they fail at the footer assertion; with Fix 1 and 2 both pass. The drawer assertions pass at the tag too: they pin what the brief asked about and guard the drawer when this layout is touched again. The file imports its harness from `tests/test_chat_activity_dom.py`, which skips the whole module when Playwright is not installed.

### Not changed, on purpose
- **One pixel.** The site header is 65 px high (a 64 px row, `src/web/static/css/base.css:105`, plus a 1 px border, `:95`) and the container subtracts 64 (`engine_chat.html:10-11`), so the page can still move by 1 px. The test allows exactly that.
- **The on-screen keyboard.** It cannot be measured here. iOS brings the focused field above the keyboard by itself. Keeping the chat header in view while typing needs the `visualViewport` API and a real device: a follow-up if Najia sees the need.
- **The drawer** stays open after a session is tapped (`switchSession`, `:2364-2417`), has no backdrop, and its buttons are 22 px: S-191.
- **A phone held sideways** is wider than 768 px and gets the desktop layout, in which the page scrolls by the footer and by 33 px of page padding (review 5, "Chat", first point): S-186 and S-191.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ❌ | Presentation only: seven CSS lines in one template. No route, no skill, no query. |
| 2 | .env for secrets | ❌ | No secret, no key and no setting. Nothing is added to the page source except CSS. |
| 3 | models.yaml single source of truth | ❌ | No model involved. |
| 4 | Docker-first | ✅ | The template is bind-mounted into `aria-web` (`stacks/brain/docker-compose.yml:462`) and re-read when it changes (`src/web/app.py:22-24`). Tests run in the host venv with explicit paths. No compose file changes. |
| 5 | aria_memories only writable path | ❌ | Nothing is written. |
| 6 | No soul modification | ❌ | No file under `aria_mind/` is touched. |

Page rules of the security seat for this wave: no `innerHTML`, no new field, no key, no host name and no URL are added; the change is CSS and applies to both themes alike (it sets no colour).

## Dependencies
- None blocks this ticket.
- S-185 and S-183 edit the script part of the same template and none of these CSS lines. After this ticket every line of `engine_chat.html` below line 19 sits 3 lines lower and every line below line 1006 sits 7 lines lower; those tickets match by exact text.

## Verification
```bash
cd ~/aria
# 1. The measurement at 390x844, once per theme (host venv, explicit path).
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x .venv/bin/python -m pytest tests/test_chat_phone_layout.py
# EXPECTED last line: 2 passed
# 2. The existing chat page tests still pass (same template, desktop viewport).
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x .venv/bin/python -m pytest tests/test_chat_activity_dom.py
# EXPECTED last line: 3 passed
# 3. The three rules are in the template, once each.
grep -c -E "^    min-height: 0;$|body > footer \{ display: none; \}|overscroll-behavior: contain;" src/web/templates/engine_chat.html
# EXPECTED: 3
# 4. Nothing else changed.
git status --short src/web tests
# EXPECTED:  M src/web/templates/engine_chat.html
#           ?? tests/test_chat_phone_layout.py
```
Do not run these two files in one pytest call with `tests/test_streaming_activity.py`: the browser fixture keeps an event loop open and that file's `asyncio.run` then fails (true at the tag as well). After the merge Najia can confirm on her phone: open `/chat/` in a long conversation; the text field sits above Safari's bar, the conversation scrolls, ☰ opens the session list and it scrolls. This is a confirmation, not a gate.

## Rollback
Remove the seven added lines (the reverse of Fix 1 and Fix 2) and delete `tests/test_chat_phone_layout.py`, or revert this ticket's commit. No restart is needed in either direction: `aria-web` reads the template from disk (`src/web/app.py:22-24`) and sends pages with `no-store` (`:72-76`). Nothing is stored.

## Prompt for Agent
You implement S-182 in your clone of the Aria repository. Change one template and add one test file; restart nothing.

**Read first**
- `src/web/templates/engine_chat.html` lines 1-20 (container and chat column), 72-77 (message list), 498-504 (composer), 632-641 and 777-781 (drawer and session list), 1004-1043 (phone rules), 1046-1157 (markup).
- `tests/test_chat_activity_dom.py` lines 1-56 and 101-137 (the harness the new test imports).

**Steps**
1. Apply Fix 1: add the comment and `min-height: 0;` to `.chat-main` (lines 15-20), by exact text.
2. Apply Fix 2: add the comment and the two rules after line 1006, by exact text.
3. Create `tests/test_chat_phone_layout.py` exactly as given.
4. Run Verification 1 to 4 and compare with the expected output. Report the diff.

**Constraints that apply:** CSS only, in `engine_chat.html`; no markup, no script, no colour, no other template, no file under `src/web/static/`. No key, host name or URL. (4) Tests in the host venv with the explicit paths above; never `pytest tests/`; do not start the web application, do not open the live dashboard, no request to `localhost:5050` or `localhost:8000`; no docker command. Never read `stacks/brain/.env`.

**Deploy (owner's action):** the template is live when the live tree is fast-forwarded; batch 4 restarts `aria-web` once for the other tickets of the batch. No job check is needed for this ticket: it touches neither the API nor the engine.
