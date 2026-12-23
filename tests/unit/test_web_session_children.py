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
        assert "innerHTML" not in page
    assert "`/chat/${encodeURIComponent(parent)}`" in by_agent                           # the way to a parent not shown
    assert "sub-sessions: ${NOT_AVAILABLE}" in by_agent


def test_the_chat_list_asks_for_the_children_of_what_it_shows_and_opens_one_as_any_session():
    assert re.search(r'<script src="/static/js/session-children\.js\?v=\{\{ build_ts \}\}"></script>', CHAT)
    drawn = _between(CHAT, "    function renderSessionList(sessions) {", "    // ── Sub-sessions: what a session started")
    assert "sessions = withoutFoldedSubSessions(sessions);" in drawn and "showSubSessions(container, sessions);" in drawn
    assert "subSessionsAsked.clear();\n            filterSessions();" in CHAT          # asked again when the list is read again
    assert "!subSessionsAsked.has(id)" in CHAT and "AriaSessionChildren.read(ids)" in CHAT
    assert "item.addEventListener('click', () => switchSession(child.session_id));" in CHAT
    assert "const sessMeta = allSessions.find(s => s.id === sid) || knownSubSession(sid);" in CHAT


def test_a_sub_session_shown_on_its_own_says_what_started_it_and_the_line_opens_the_parent():
    block = _between(CHAT, "// ── The session that started another", "// After the list is drawn")
    # In the row, under its badges; the title of the parent, and its job when the parent is scheduled.
    assert "if (parent) meta.after(startedByLink(parent, 'started by', 'session-started-by'));" in CHAT and "↑ parent" not in CHAT
    assert "const job = parent && parent.session_type === 'cron' ? AriaSessionChildren.jobName(parent) : '';" in block
    assert "return `${lead} ${title}${job ? ` · ${job}` : ''}`;" in block
    link = _between(block, "function startedByLink(", "function showStartedBy(")
    assert "link.href = `/chat/${encodeURIComponent(parentId)}`;" in link and "switchSession(parentId);" in link
    # A parent the list does not hold is read once, from the route the chat already asks for one session.
    assert block.count("fetch(") == 2 and block.count("fetch(`/api/engine/sessions/${encodeURIComponent(") == 2
    assert "if (!parentReads[parentId]) {" in block and "method:" not in block and "innerHTML" not in block


def test_in_a_session_another_started_the_task_is_not_shown_as_written_by_the_operator(dashboard):
    block = _between(CHAT, "// ── The session that started another", "// After the list is drawn")
    # The label of a message of role user: the agent of the parent session, or words that say as much.
    assert "return agent || 'the agent that started this session';" in block
    assert "if (role !== 'user' || !sessionStarter) return;" in block and "if (label) label.textContent = starterName();" in block
    drawn = CHAT[CHAT.index("    function createMessageElement(role, content, opts = {}) {"):]
    assert "        if (!externalParticipant && !serverNotice) labelStarterMessage(msg, role);\n        return msg;\n    }\n" in drawn[:drawn.index("\n    function ", 10)]
    assert "? userDisplayName" in drawn                                    # every other session: as it was
    # One line above the conversation leads to the parent; it is set whenever a session is opened.
    assert "line.replaceChildren(...(parentId ? [startedByLink(parentId, 'Started by', '')] : []));" in block
    assert "chatMessages.parentNode.insertBefore(line, chatMessages);" in block
    opened = CHAT[CHAT.index("    async function loadSession("):]
    assert "showSessionStarter(sid, sessMeta);" in opened[:opened.index("fetch(messagesUrl(sid))")]
    assert dashboard.client.get("/chat/").status_code == 200


def test_the_private_box_has_a_line_of_its_own_and_its_words_are_whole():
    row = _between(CHAT, '<div class="sidebar-search-row">', '<label id="privateNextLabel"')
    label = _between(CHAT, '<label id="privateNextLabel"', '<div class="sidebar-filters">')
    # Under the row of the search field and the New button, not inside it.
    assert row.count("<div") == row.count("</div>") and 'onclick="createNewSession()"' in row
    assert 'title="The next chat is not kept: its messages are deleted when it ends"' in label
    assert '<input type="checkbox" id="privateNext" onchange="createNewSession()"> 🔒 Private session (not kept)' in label
    assert "nowrap" not in label and "nowrap" not in _between(CHAT, ".sidebar-private-next {", ".sidebar-filters {")


def test_the_chat_list_can_be_grouped_by_job_or_by_agent_from_what_it_already_holds(dashboard):
    html = dashboard.client.get("/chat/").get_data(as_text=True)
    choice = html[html.index('<select id="sessionGroupBy"'):]
    choice = choice[:choice.index("</select>")]
    assert re.findall(r'<option value="(\w+)">(\w+)</option>', choice) == [("time", "Time"), ("job", "Job"), ("agent", "Agent")]
    # The filters that were there are there, as they were.
    for kept in ('id="agentSelector" aria-label="Filter sessions by agent" class="sidebar-select" onchange="filterSessions()"',
                 'id="showAgentSessions" onchange="loadSessions()"', 'id="showArchivedSessions" onchange="filterSessions()"'):
        assert kept in html
    block = _between(CHAT, "// ── Group by:", "// ── The session that started another")
    assert "fetch(" not in block and "innerHTML" not in block        # no request; a name is written as text
    assert "localStorage.getItem(GROUP_BY_KEY)" in block and "localStorage.setItem(GROUP_BY_KEY, sessionGrouping)" in block
    assert "Array.from(select.options).map(option => option.value)" in block   # the choices are typed once, in the select
    assert "const NOT_SCHEDULED = 'Not scheduled';" in block
    assert "const name = sessionGrouping === 'job' ? jobOfSession(s) : (s.agent_id || 'main');" in block
    assert "header.textContent = `${items.hidden ? '▸' : '▾'} ${name} (${rows.length})`;" in block
    assert "sessionGrouping === 'job' && name !== NOT_SCHEDULED && !rows.some(s => s.id === sessionId)" in block
    # By time, the default, the list is drawn by the lines that drew it before; sub-sessions fold in every grouping.
    drawn = _between(CHAT, "    function renderSessionList(sessions) {", "    // ── Sub-sessions: what a session started")
    assert "let sessionGrouping = 'time';" in CHAT
    assert "const named = sessionGrouping === 'time' ? null : namedGroups(sessions);" in drawn
    assert 'html += `<div class="session-group-header">${groupName}</div>`;' in drawn and drawn.count("innerHTML") == 2
    assert drawn.index("if (named) named.draw(container);") < drawn.index("showSubSessions(container, sessions);")
