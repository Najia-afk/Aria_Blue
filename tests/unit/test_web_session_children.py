"""14-X: Agent Sessions lists the sessions of one agent, 50 a page, and both it and the chat's
session list fold under a session what it started; a scheduled session names its job.

Read from the sources and from the rendered pages: what a browser draws is not run here.
"""
import re
import uuid

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_soul_and_swarm_pages import ROOT, STANDARD, STATIC, dashboard  # noqa: E402, F401

TEMPLATES = ROOT / "src" / "web" / "templates"
SHARED = (STATIC / "js" / "session-children.js").read_text(encoding="utf-8")
CHAT = (TEMPLATES / "engine_chat.html").read_text(encoding="utf-8")
SESSIONS = (TEMPLATES / "sessions.html").read_text(encoding="utf-8")


def _between(source, start, end):
    return source[source.index(start):source.index(end)]


def test_the_children_are_read_through_the_proxy_with_the_key_every_read_has(dashboard):
    parent = str(uuid.uuid4())
    assert dashboard.client.get(f"/api/engine/sessions/children?parent={parent}").status_code == 200
    [call] = dashboard.sent
    assert call["url"].endswith("/engine/sessions/children") and call["headers"].get("X-API-Key") == STANDARD
    assert "X-Operator-Key" not in call["headers"]
    # One address, written once, and it is a read: the block sends nothing else.
    assert SHARED.count("fetch(") == 1 and "fetch(`${API_BASE_URL}/engine/sessions/children?${query}`)" in SHARED
    assert "method:" not in SHARED and "innerHTML" not in SHARED


def test_agent_sessions_lists_the_sessions_of_one_agent_fifty_a_page(dashboard):
    html = dashboard.client.get("/sessions").get_data(as_text=True)
    panel = _between(html, 'id="panel-agents"', 'id="panel-recent"')
    assert '<select id="by-agent-select">' in panel and 'id="by-agent-body"' in panel and 'id="by-agent-pagination"' in panel
    assert re.search(r'<script src="/static/js/session-children\.js\?v=[^"]*"></script>', html)
    assert "const BY_AGENT_PAGE = 50;" in html
    assert "`${API_BASE_URL}/sessions?limit=${limit}&page=${page}&agent_id=${encodeURIComponent(agent)}&include_cron_events=true`" in html
    pager = _between(html, "byAgentPager = new AriaPagination('by-agent-pagination', {", "// /sessions?tab=agents&agent=<id>")
    assert "onPageChange: (page, limit) => loadByAgent(page, limit)," in pager and "limit: BY_AGENT_PAGE" in pager


def test_a_sub_session_is_folded_under_its_parent_with_a_count_or_leads_to_it():
    assert "${children.length} sub-session${children.length === 1 ? '' : 's'}" in SHARED and "list.hidden = true;" in SHARED
    assert "session.parent_session_id || (session.metadata && session.metadata.started_by_session)" in SHARED
    assert "session.job_name || (session.metadata && session.metadata.job_name)" in SHARED
    by_agent = _between(SESSIONS, "// SESSIONS OF ONE AGENT", "// RECENT SESSIONS TAB")
    chat = _between(CHAT, "// ── Sub-sessions: what a session started", "// Session types treated as")
    for page, draw in ((by_agent, "AriaSessionChildren.fold(children, subSessionLine)"), (chat, "AriaSessionChildren.fold(children, drawSubSession)")):
        assert draw in page and "AriaSessionChildren.jobName(" in page and "AriaSessionChildren.parentId(" in page
        assert "folded.add(child.session_id)" in page and "!folded.has(s.id)" in page   # not listed twice
        assert "`/chat/${encodeURIComponent(parent)}`" in page                           # the way to a parent not shown
        assert "innerHTML" not in page
    assert "sub-sessions: ${NOT_AVAILABLE}" in by_agent


def test_the_chat_list_asks_for_the_children_of_what_it_shows_and_opens_one_as_any_session():
    assert re.search(r'<script src="/static/js/session-children\.js\?v=\{\{ build_ts \}\}"></script>', CHAT)
    drawn = _between(CHAT, "    function renderSessionList(sessions) {", "    // ── Sub-sessions: what a session started")
    assert "sessions = withoutFoldedSubSessions(sessions);" in drawn and "showSubSessions(container, sessions);" in drawn
    assert "subSessionsAsked.clear();\n            filterSessions();" in CHAT          # asked again when the list is read again
    assert "!subSessionsAsked.has(id)" in CHAT and "AriaSessionChildren.read(ids)" in CHAT
    assert "item.addEventListener('click', () => switchSession(child.session_id));" in CHAT
    assert "const sessMeta = allSessions.find(s => s.id === sid) || knownSubSession(sid);" in CHAT
