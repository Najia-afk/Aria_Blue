"""14-X: one Agents page. The Agent Manager is its first tab; what the pool holds now and how the
agents perform are the two others; the old addresses lead to a tab and the menu has one entry.

Rendered by Flask's test client and read from the templates: no browser, no API.
"""
import re

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_soul_and_swarm_pages import ROOT, dashboard  # noqa: E402, F401
from tests.unit.test_web_navigation import LINKS, MERGED  # noqa: E402

TEMPLATES = ROOT / "src" / "web" / "templates"
TABS = [("agents", "/agents"), ("loaded", "/agents?tab=loaded"), ("performance", "/agents?tab=performance")]
# What the three pages asked the API, by the block that asks it now.
REQUESTS = {
    "agent_manager.html": [
        "fetch(`${API}/models/db?enabled=true`)", "let url = `${API}/agents/db?`;",
        "fetch(`${API}/agents/db/${encodeURIComponent(id)}`)", "fetch(`${API}/agents/db/${editingId}`, {",
        "fetch(`${API}/agents/db`, {", "fetch(`${API}/agents/db/${id}/${endpoint}`, {method: 'POST'})",
        "fetch(`${API}/agents/db/${id}`, {method: 'DELETE'})", "fetch(`${API}/agents/db/sync`, {method: 'POST'})",
    ],
    "engine_agents_mgmt.html": [
        "const API = API_BASE_URL + '/engine';", "fetch(`${API}/agents`)", "fetch(`${API}/focus`)",
        "fetch(`${API_BASE_URL}/agents/db/${encodeURIComponent(agentId)}/${action}`, { method: 'POST' })", "fetch(`${API}/agents/${agentId}`, {",
        "fetch('/api/models/available')", "fetch('/api/skills')",
        "fetch(`/api/engine/sessions?agent_id=${encodeURIComponent(agentId)}&limit=10`)",
    ],
    "engine_agent_dashboard.html": ["fetch('/api/engine/agents/metrics')"],
}
CONTROLS = [
    'onclick="openAddModal()"', 'onclick="syncFromMd()"', 'onclick="loadAgents()"', 'id="filterType"', 'id="filterFocus"',
    'id="filterStatus"', 'id="filterEnabled"', "openEditModal('${a.agent_id}')", "toggleEnabled('${a.agent_id}', ${!a.enabled})",
    "deleteAgent('${a.agent_id}')", 'onsubmit="return saveAgent(event)"',
    'onclick="loadPoolAgents()"', "setView('card', this)", "setView('list', this)",
    "agentAction('${a.agent_id}', 'enable')", "agentAction('${a.agent_id}', 'disable')", "openPanel('${a.agent_id}')",
    'onclick="saveAgentConfig()"', 'id="poolStatus"', 'onchange="selectPoolAgent(this.value)"', 'id="poolDetailSessions"',
]


def _source(name):
    return (TEMPLATES / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("old, new", [*MERGED.items(), ("/agents/manager", "/agents"), ("/agent-dashboard", "/agents?tab=performance")])
def test_an_old_address_leads_to_its_tab(dashboard, old, new):
    answer = dashboard.client.get(old)
    assert answer.status_code == 301 and answer.headers["Location"].endswith(new)


@pytest.mark.parametrize("address, shown", [*[(address, name) for name, address in TABS], ("/agents?tab=unknown", "agents")])
def test_the_page_opens_on_the_tab_its_address_names(dashboard, address, shown):
    html = dashboard.client.get(address).get_data(as_text=True)
    assert f'id="agentsTabs" role="tablist" data-shown="{shown}"' in html
    assert re.findall(r'role="tab" data-tab="(\w+)" href="([^"]+)"', html) == TABS
    assert re.findall(r'<div data-tab-pane="(\w+)"', html) == [name for name, _ in TABS]
    # The Agent Manager is the page: its title, its action bar and its grid, as they were.
    assert '<h1 class="hero-title">🤖 Agent Manager</h1>' in html and 'id="agentsGrid" class="agents-mgmt-grid"' in html


def test_the_menu_has_one_entry_for_the_agents():
    assert [link["href"] for link in LINKS if "agent" in link["href"]] == ["/agents"]


def test_what_the_three_pages_did_is_done_by_the_one_page_with_the_same_requests(dashboard):
    html = dashboard.client.get("/agents").get_data(as_text=True)
    assert [(name, asked) for name, sent in REQUESTS.items() for asked in sent if asked not in _source(name) or asked not in html] == []
    assert [control for control in CONTROLS if control not in html] == []
    # No function of one block replaces one of another, and the page that only repeated the pool is gone.
    assert html.count("window.loadAgents") == 0 and html.count("async function loadAgents()") == 2
    assert not (TEMPLATES / "engine_agents.html").exists()


def test_a_block_asks_the_api_when_its_tab_is_first_shown():
    loaded, performance = _source("engine_agents_mgmt.html"), _source("engine_agent_dashboard.html")
    assert "window.AGENT_TABS.loaded = start;" in loaded and "DOMContentLoaded" not in loaded
    assert "window.AGENT_TABS.performance = function () {" in performance
    assert "function start() {\n        if (pollInterval) return;" in loaded and "if (polling) return;" in performance
    assert "(window.AGENT_TABS || {})[name]" in _source("agent_manager.html")


def test_the_added_blocks_keep_their_rules_to_themselves_and_write_no_answer_into_markup():
    for name, scope in (("engine_agents_mgmt.html", "#agentsLoaded "), ("engine_agent_dashboard.html", "#agentsPerformance ")):
        style = _source(name)
        style = style[style.index("<style>"):style.index("</style>")]
        assert [line.strip() for line in style.splitlines() if re.match(r"\s*[.#][\w-]", line) and scope not in line] == []
    loaded = _source("engine_agents_mgmt.html")
    added = loaded[loaded.index("// ── Pool status, last activity"):loaded.index("// ── Agent Actions")]
    assert "innerHTML" not in added and "innerHTML" not in _source("engine_agent_dashboard.html")
    assert loaded.count("innerHTML") == 7   # the pool block as it was, not one more


def test_loaded_now_draws_no_control_without_a_route_and_enables_as_the_agents_tab_does():
    """15-H: the API has no POST under /engine/agents but /delegate; an agent is enabled and disabled by its row."""
    engine = (ROOT / "src" / "api" / "routers" / "engine_agents.py").read_text(encoding="utf-8")
    rows = (ROOT / "src" / "api" / "routers" / "agents_crud.py").read_text(encoding="utf-8")
    assert re.findall(r'@router\.post\("([^"]*)"', engine) == ["/delegate"]
    assert sorted(re.findall(r'@router\.post\("[^"]*/\{agent_id\}/(\w+)"', rows)) == ["disable", "enable"]
    loaded = _source("engine_agents_mgmt.html")
    assert "${API}/agents/${agentId}/${action}" not in loaded and "'restart'" not in loaded and "↻ Restart" not in loaded
    assert re.findall(r"agentAction\('\$\{a\.agent_id\}', '(\w+)'\)", loaded) == ["enable", "disable"]
    assert "if (!resp.ok) throw new Error(`HTTP ${resp.status}`);" in loaded


def test_never_is_said_only_of_an_agent_without_any_session():
    loaded = _source("engine_agents_mgmt.html")
    label = loaded[loaded.index("function lastActiveLabel"):loaded.index("function figure(")]
    assert loaded.count("'Never'") == 1 and "return seen.known && !seen.exists ? 'Never' : NOT_AVAILABLE;" in label
    assert "[a.last_active_at, seen && seen.at]" in label and "const lastActive = lastActiveLabel(a);" in loaded
    # The newest session is read from the list routes the pages already ask: live first, then the archive.
    assert "firstSession(`/api/engine/sessions?${query}`)" in loaded
    assert "firstSession(`/api/engine/sessions/archived?${query}`)" in loaded
