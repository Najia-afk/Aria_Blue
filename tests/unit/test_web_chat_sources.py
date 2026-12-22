"""S-190: the "Sources" drawer of a chat answer, built from the recall log, and the link to one item.

No services, no browser: the drawer's script is run by Node with a document of the test's own (the
test is skipped where there is no Node), and the two pages are read from disk.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[2] / "src" / "web"
SCRIPT = WEB / "static" / "js" / "recall-sources.js"
CHAT = (WEB / "templates" / "engine_chat.html").read_text(encoding="utf-8")
SEARCH = (WEB / "templates" / "memory_search.html").read_text(encoding="utf-8")
NODE = shutil.which("node") or next(
    (path for path in ("/opt/homebrew/bin/node", "/usr/local/bin/node", "/usr/bin/node") if Path(path).is_file()), None)

# A document that keeps what is appended, and a description of an element as tag, text and links.
FAKE_DOCUMENT = """
    class El {
        constructor(tag) { this.tag = tag; this.children = []; this.className = ''; }
        set textContent(text) { this.children = [String(text)]; }
        append(...parts) { this.children.push(...parts); }
        set innerHTML(markup) { throw new Error('markup parsed: ' + markup); }
    }
    globalThis.document = { createElement: tag => new El(tag) };
    const text = el => el.children.map(part => typeof part === 'string' ? part : text(part)).join('');
    const all = (el, tag) => el.children.flatMap(part =>
        typeof part === 'string' ? [] : [...(part.tag === tag ? [part] : []), ...all(part, tag)]);
    const described = el => ({ tag: el.tag, summary: text(all(el, 'summary')[0]), text: text(el),
                               links: all(el, 'a').map(a => [text(a), a.href, a.target]) });
"""
ENTRIES = [  # as GET /recall-log answers them: newest first
    {"created_at": "2026-12-19T10:05:00.200000+00:00", "kind": "archive", "outcome": "nothing_found",
     "query_from": "message", "items": []},
    {"created_at": "2026-12-19T10:05:00.100000+00:00", "kind": "semantic", "outcome": "sent", "query_from": "message",
     "items": [{"id": "aaaa", "similarity": 0.8125, "replaces": "bbbb"}, {"id": "<img src=x onerror=alert(1)>"}]},
    {"created_at": "2026-12-19T10:00:00+00:00", "kind": "semantic", "outcome": "off_by_policy", "items": []},
    {"created_at": "2026-12-19T09:00:00+00:00", "kind": "archive", "outcome": "sent", "items": [{"id": "cccc"}]},
]


def _node(expression):
    if not NODE:
        pytest.skip("no Node on this machine")
    program = f"{FAKE_DOCUMENT}\nconst S = require({json.dumps(str(SCRIPT))}); const E = {json.dumps(ENTRIES)};\n" \
              f"console.log(JSON.stringify({expression}));"
    done = subprocess.run([NODE, "-e", program], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_time_windows_select_rows_without_proving_turn_attribution():
    kinds = "rows => rows.map(row => row.kind + ':' + row.outcome)"
    first, second, live, cut = _node(f"""[
        S.turnRows(E, null, '2026-12-19T10:00:00Z', true), S.turnRows(E, '2026-12-19T10:00:00Z', '2026-12-19T10:06:00Z', false),
        S.turnRows(E, '2026-12-19T10:06:00Z', null, false), S.turnRows(E, '2026-12-19T10:00:00Z', '2026-12-19T10:06:00Z', true),
    ].map({kinds})""")
    assert first == ["archive:sent", "semantic:off_by_policy"]
    assert second == ["semantic:sent", "archive:nothing_found"]
    assert live == []
    assert cut == ["semantic:off_by_policy", "semantic:sent", "archive:nothing_found"]  # the first row shown is included


def test_the_drawer_counts_the_items_and_links_each_to_the_item_panel_as_text():
    drawer = _node("described(S.drawer(S.turnRows(E, '2026-12-19T10:00:00Z', null, false), 30))")
    assert drawer["tag"] == "details" and drawer["summary"] == "Recall matches (time-based, unverified): 2"
    assert drawer["links"] == [
        ["aaaa", "/memory-search?type=semantic_memory&id=aaaa", "_blank"],
        ["bbbb", "/memory-search?type=semantic_memory&id=bbbb", "_blank"],
        ["<img src=x onerror=alert(1)>", "/memory-search?type=semantic_memory&id=%3Cimg%20src%3Dx%20onerror%3Dalert(1)%3E", "_blank"],
    ]
    assert "Semantic memories: sent, asked with the message" in drawer["text"]
    assert "Matched by time, not verified as sources for this answer." in drawer["text"]
    assert "similarity 0.813 · replaces bbbb" in drawer["text"] and "similarity not available" in drawer["text"]
    assert "Archived conversations: nothing found" in drawer["text"] and "A row is kept 30 days." in drawer["text"]
    assert _node("S.itemHref('archive', 'cccc')") == "/memory-search?type=archived_conversation&id=cccc"


def test_no_time_matches_and_unread_log_are_not_claimed_as_turn_attribution():
    unread, unlogged = _node("[described(S.drawer(null)), described(S.drawer([], 30))]")
    assert unread["summary"] == "Recall matches (time-based, unverified): not available" and "could not be read" in unread["text"]
    assert unlogged["summary"] == "Recall matches (time-based, unverified): none found"
    assert "No loaded recall log rows matched this time window." in unlogged["text"]
    assert "A row is kept 30 days." in unlogged["text"]


def test_the_chat_page_asks_the_drawer_for_stored_and_streamed_answers_and_the_script_parses_no_markup():
    assert '<script src="/static/js/recall-sources.js?v=' in CHAT
    assert "RecallSources.ofHistory(sid, answers," in CHAT and "RecallSources.ofAnswer(sessionId, _elBeforeClear)" in CHAT
    script = SCRIPT.read_text(encoding="utf-8")
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script
    assert "/api/recall-log?session_id=" in script


def test_memory_search_opens_the_item_a_link_names():
    assert "new URLSearchParams(window.location.search)" in SEARCH
    assert "openItem({ type, id, title: `Item ${id}` }, null)" in SEARCH
    assert "if (opener) opener.closest('.result-card')" in SEARCH
