"""S-186: the navigation is written once, grouped, and reachable at every width.

The header of every page is drawn by base.html from NAVIGATION (src/web/app.py). No live service,
no network: the pages are rendered by Flask's test client, the API behind the proxy is recorded.
What a browser lays out at a given width is not measured here; the rules it applies are read.
"""
import importlib.util
import re

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_soul_and_swarm_pages import ROOT, dashboard  # noqa: E402, F401

WEB = ROOT / "src" / "web"
# The 43 links of the header as it was written by hand: none is lost.
BEFORE = [
    "/", "/memory-search", "/memory-library", "/memory-timeline", "/embedding-explorer", "/memory-dashboard",
    "/memories", "/memory-explorer", "/knowledge", "/knowledge-cache", "/memory-cache", "/memory-graph",
    "/working-memory", "/records", "/activities", "/thoughts", "/sentiment", "/patterns", "/sprint-board",
    "/proposals", "/creative-pulse", "/lessons", "/social", "/sources", "/rpg", "/roundtable", "/chat/",
    "/agent-manager", "/sessions", "/operations/focus/", "/skill-health", "/skill-graph", "/skill-stats",
    "/heartbeat", "/performance", "/task-queue", "/services", "/api/docs", "/models", "/model-manager",
    "/model-usage", "/security", "/soul",
]
# Pages no link led to (Review 5, finding 6).
ORPHANS = ["/operations", "/operations/cron/", "/operations/health/", "/operations/agents/", "/agents"]
# Pages that became a tab of the Models page (PKG 14-Y): the old address leads to the tab.
TABS = {"/model-manager": "/models#manage", "/models/manager": "/models#manage", "/model-usage": "/models#usage"}
# 14-W: pages folded into another one. Each leads to the page that took it in and has no link of its own.
FOLDED = {"/operations": "/", "/operations/": "/", "/services": "/architecture"}

# Addresses that one link replaced (14-X): each redirects to a tab of the page that link opens.
MERGED = {"/agent-manager": "/agents", "/operations/agents/": "/agents?tab=loaded"}


def _web_module():
    specification = importlib.util.spec_from_file_location("aria_web_navigation", WEB / "app.py")
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


LINKS = [link for _, link in _web_module().nav_links()]
PAGES = [link["href"] for link in LINKS if not link.get("disabled") and not link.get("target")]


def _header(html):
    return html[html.index("<header>"):html.index("</header>")]


def test_no_link_of_the_old_header_is_lost_and_the_operations_pages_are_linked():
    hrefs = [link["href"] for link in LINKS]
    assert len(BEFORE) == 43 and len(hrefs) == len(set(hrefs))
    gone = set(TABS) | set(FOLDED) | set(MERGED)
    assert [href for href in BEFORE + ORPHANS if href not in hrefs and href not in gone] == []
    assert [href for href in hrefs if "model" in href] == ["/models"]
    assert not set(FOLDED) & set(hrefs)
    assert [target for target in MERGED.values() if target.split("?")[0] not in hrefs] == []
    # Tickets is the main view of the work: the first link of its section.
    assert hrefs.index("/tickets") < hrefs.index("/sprint-board") < hrefs.index("/proposals")


@pytest.mark.parametrize("old", TABS)
def test_the_old_address_of_a_models_page_leads_to_its_tab(dashboard, old):
    answer = dashboard.client.get(old)
    assert answer.status_code == 301 and answer.headers["Location"].endswith(TABS[old])


@pytest.mark.parametrize("path, target", FOLDED.items())
def test_a_folded_page_leads_to_the_page_that_took_it_in(dashboard, path, target):
    answer = dashboard.client.get(path)
    assert (answer.status_code, answer.headers["Location"]) == (301, target)
    assert dashboard.client.get(target).status_code == 200


def test_the_folded_pages_have_no_link_and_the_service_controls_are_served_as_they_were(dashboard):
    labels = " ".join(link["label"] for link in LINKS)
    assert not re.search(r"Operations Hub|Services|Moltbook", labels)
    # Both templates stay in the tree; the admin block of the services page is one link under the diagram.
    assert (WEB / "templates/operations.html").is_file()
    controls = dashboard.client.get("/services/controls")
    assert controls.status_code == 200 and "Service Controls" in controls.get_data(as_text=True)
    page = dashboard.client.get("/architecture").get_data(as_text=True)
    assert page.index('id="flow"') < page.index('<a href="/services/controls">Service controls (admin)</a>')
    # The sub-pages of the hub are as they were.
    for path in ("/operations/cron/", "/operations/health/", "/operations/allowance/"):
        assert dashboard.client.get(path).status_code == 200, path


@pytest.mark.parametrize("href", PAGES)
def test_every_link_of_the_registry_opens_a_page(dashboard, href):
    assert dashboard.client.get(href).status_code == 200


def test_the_header_is_drawn_from_the_registry_and_base_html_types_no_link(dashboard):
    header = _header(dashboard.client.get("/thoughts").get_data(as_text=True))
    # The logo, then every link of the registry once, in its order.
    assert re.findall(r'<a href="([^"]+)"', header) == ["/"] + [link["href"] for link in LINKS]
    assert header.count('class="nav-dropdown"') == 5 and header.count('class="section-label"') == 11
    source = (WEB / "templates" / "base.html").read_text(encoding="utf-8")
    assert re.findall(r'href="(/[a-z][^"]*)"', _header(source)) == []


@pytest.mark.parametrize("path, current, group", [
    ("/", "/", ""),
    ("/chat/abc", "/chat/", ""),
    ("/memories", "/memories", "Memory"),
    ("/memory-search", "/memory-search", "Memory"),
    ("/knowledge-cache", "/knowledge-cache", "Memory"),
    ("/goals", "/sprint-board", "Work"),
    ("/tickets", "/tickets", "Work"),
    ("/tickets/T-abc", "/tickets", "Work"),
    ("/operations/cron/", "/operations/cron/", "Operations"),
    ("/models", "/models", "Settings"),
    ("/operations/agents/aria/prompt", "/agents", "Agents"),
    ("/swarm-recap", "", ""),
])
def test_one_link_is_marked_as_the_page_shown_and_its_group_with_it(dashboard, path, current, group):
    header = _header(dashboard.client.get(path).get_data(as_text=True))
    marked = re.findall(r'<a href="([^"]+)" class="active" aria-current="page"', header)
    groups = [label.strip() for label in re.findall(r'nav-dropdown-toggle active">([^<]+)', header)]
    assert marked == ([current] if current else [])
    assert groups == ([group] if group else [])


def test_status_and_theme_toggle_stay_in_the_header_and_the_links_collapse_below_1440_only(dashboard):
    header = _header(dashboard.client.get("/").get_data(as_text=True))
    # Outside the list that collapses into the menu button: after its last link, before the button.
    places = [header.index('id="nav-links"'), header.rindex("</a>"), header.index('class="nav-tools"'),
              header.index('id="api-status"'), header.index('id="theme-toggle"'), header.index('class="menu-toggle"')]
    assert places == sorted(places)

    css = (WEB / "static" / "css" / "base.css").read_text(encoding="utf-8")
    collapsing = [(int(width), rules) for width, rules in re.findall(r"@media \(max-width: (\d+)px\) \{(.*?)\n\}", css, re.S)
                  if ".menu-toggle" in rules]
    [(width, rules)] = collapsing                      # the width is written once
    assert width < 1440                                # at 1440 px the bar itself is shown
    assert ".api-status" not in rules and ".theme-toggle" not in rules and ".nav-tools" not in rules
    source = (WEB / "templates" / "base.html").read_text(encoding="utf-8")
    assert "@media" not in source                      # no second copy of the width in the template
