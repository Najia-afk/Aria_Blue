"""S-186: the navigation is written once, grouped, and reachable at every width.

The header of every page is drawn by base.html from NAVIGATION (src/web/app.py). No live service,
no network: the pages are rendered by Flask's test client, the API behind the proxy is recorded.
What a browser lays out at a given width is read from the rules it applies; the family tabs
(15-M) are measured in a headless browser at 1440 and 390 px where one is installed.
"""
import importlib.util
import re
from html import unescape
from urllib.parse import urlsplit

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_soul_and_swarm_pages import ORIGIN, ROOT, browser, dashboard, open_page  # noqa: E402, F401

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
FOLDED = {"/operations": "/", "/operations/": "/", "/services": "/architecture", "/task-queue": "/tickets"}

# Addresses that one link replaced (14-X): each redirects to a tab of the page that link opens.
MERGED = {"/agent-manager": "/agents", "/operations/agents/": "/agents"}


def _web_module():
    specification = importlib.util.spec_from_file_location("aria_web_navigation", WEB / "app.py")
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


LINKS = [link for _, link in _web_module().nav_links()]
PAGES = [link["href"] for link in LINKS if not link.get("disabled") and not link.get("target")]
# 15-M: the header shows the links of the bar and one entry for each family of a group.
BAR = [link for group, link in _web_module().nav_links() if not group]
GROUPS = {entry["label"]: entry["families"] for entry in _web_module().NAVIGATION if "families" in entry}
FAMILIES = [family for families in GROUPS.values() for family in families]
MOST_ENTRIES = 23
# What the browser lays out: the strip under the header, the page shown in it, the bar or its button.
LAID_OUT = """() => {
    const box = selector => document.querySelector(selector).getBoundingClientRect();
    const seen = element => box(element).width > 0 && getComputedStyle(document.querySelector(element)).display !== 'none';
    const row = document.querySelector('.family-tabs .container');
    const line = row.getBoundingClientRect(), shown = row.querySelector('[aria-current="page"]').getBoundingClientRect();
    return {
        header: box('header').bottom, top: box('.family-tabs').top, bottom: box('.family-tabs').bottom,
        main: box('main').top, width: box('.family-tabs').width, screen: window.innerWidth,
        beyond: row.scrollWidth - row.clientWidth,
        shownInView: shown.left >= line.left - 1 && shown.right <= line.right + 1,
        tabs: [...row.querySelectorAll('a')].map(tab => tab.textContent),
        bar: seen('#nav-links'), button: seen('.menu-toggle'), tools: box('.nav-tools').right,
        entries: document.querySelectorAll('#nav-links a').length,
    };
}"""


def _header(html):
    return html[html.index("<header>"):html.index("</header>")]


def _strip(html):
    """What base.html draws between the header and the page: the tabs of a family, or nothing."""
    return html[html.index("</header>"):html.index('<main id="main-content">')]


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
    for path in ("/operations/cron/", "/operations/health/", "/operations/allowance/", "/operations/failed-jobs/"):
        assert dashboard.client.get(path).status_code == 200, path


@pytest.mark.parametrize("href", PAGES)
def test_every_link_of_the_registry_opens_a_page(dashboard, href):
    assert dashboard.client.get(href).status_code == 200


def test_the_header_is_drawn_from_the_registry_and_base_html_types_no_link(dashboard):
    header = _header(dashboard.client.get("/thoughts").get_data(as_text=True))
    # The logo, then in the order of the registry a link of the bar, or one entry for each family: its first page under its label.
    entries = [(page["href"], entry["label"]) for item in _web_module().NAVIGATION
               for entry in item.get("families", (item,)) for page in entry.get("pages", (entry,))[:1]]
    assert re.findall(r'<a href="([^"]+)"', header) == ["/"] + [href for href, _ in entries]
    assert [unescape(label) for label in re.findall(r'<a href="[^"]+"[^>]*>([^<]+)</a>', header)] == [label for _, label in entries]
    assert len(entries) <= MOST_ENTRIES < len(LINKS)
    assert header.count('class="nav-dropdown"') == 4 and "section-label" not in header
    source = (WEB / "templates" / "base.html").read_text(encoding="utf-8")
    assert re.findall(r'href="(/[a-z][^"]*)"', _header(source) + _strip(source)) == []


@pytest.mark.parametrize("path, entry, tab, group", [
    ("/", "/", "", ""),
    ("/chat/abc", "/chat/", "", ""),
    ("/memories", "/memories", "/memories", "Memory"),
    ("/memory-search", "/memory-search", "", "Memory"),
    ("/knowledge-cache", "/memory-health", "/knowledge-cache", "Memory"),
    ("/records", "/memories", "/records", "Memory"),
    ("/goals", "/tickets", "/sprint-board", "Work"),
    ("/tickets", "/tickets", "/tickets", "Work"),
    ("/tickets/T-abc", "/tickets", "/tickets", "Work"),
    ("/operations/cron/", "/operations/cron/", "/operations/cron/", "Operations"),
    ("/architecture", "/architecture", "/architecture", "Operations"),
    ("/memory-flow", "/architecture", "/memory-flow", "Operations"),
    ("/identity-flow", "/architecture", "/identity-flow", "Operations"),
    ("/performance", "/operations/health/", "/performance", "Operations"),
    ("/skill-stats", "/skill-health", "/skill-stats", "Agents"),
    ("/models", "/models", "/models", "Agents"),
    ("/operations/allowance/", "/models", "/operations/allowance/", "Agents"),
    ("/sessions", "/sessions", "", "Agents"),
    ("/operations/agents/aria/prompt", "/agents", "", "Agents"),
    ("/swarm-recap", "", "", ""),
])
def test_one_entry_is_marked_in_the_header_with_its_group_and_one_tab_in_the_family(dashboard, path, entry, tab, group):
    """`entry`: the entry of the header that is marked; `tab`: the tab of the strip, '' where no strip is drawn."""
    page = dashboard.client.get(path).get_data(as_text=True)
    marked = re.findall(r'<a href="([^"]+)" class="active" aria-current="(page|true)"', _header(page))
    groups = [label.strip() for label in re.findall(r'nav-dropdown-toggle active"[^>]*>([^<]+)', _header(page))]
    # The entry is the page shown itself, or it stands for the family the page shown is in.
    assert marked == ([(entry, "page" if tab in ("", entry) else "true")] if entry else [])
    assert groups == ([group] if group else [])
    assert re.findall(r'<a href="([^"]+)" class="family-tab" aria-current="page">', _strip(page)) == ([tab] if tab else [])
    assert ('class="family-tabs"' in page) == bool(tab)


def test_a_page_of_a_family_shows_its_siblings_as_tabs_under_the_labels_of_the_registry(dashboard):
    [browse] = [family for family in GROUPS["Memory"] if family["label"].endswith(" Browse")]
    assert [page["href"] for page in browse["pages"]] == [
        "/memories", "/memory-explorer", "/working-memory", "/memory-browse", "/memory-library", "/records",
        "/activities", "/thoughts", "/directions"]
    [graphs] = [family for family in GROUPS["Memory"] if family["label"].endswith(" Graphs")]
    assert [page["href"] for page in graphs["pages"]] == [
        "/knowledge", "/memory-graph", "/embedding-explorer", "/memory-timeline"]
    strip = _strip(dashboard.client.get("/memory-explorer").get_data(as_text=True))
    assert f'class="family-tabs" role="navigation" aria-label="Memory: {browse["label"]}"' in strip
    assert re.findall(r'<a href="([^"]+)" class="family-tab"[^>]*>([^<]+)</a>', strip) == [
        (page["href"], page["label"]) for page in browse["pages"]]
    assert {link["href"]: link["label"] for link in LINKS}["/knowledge-cache"].endswith(" Knowledge graph queries")
    # Every entry of the menu and every family carries its icon before its name (the owner, 19 December).
    assert [link["label"] for link in LINKS if not re.match(r"\S+ \w", link["label"]) or link["label"][0].isalnum()] == []
    assert [f["label"] for families in GROUPS.values() for f in families if f["label"][0].isalnum()] == []
    # A family of one page, a link of the bar and a page no link leads to have no strip.
    for path in ("/memory-search", "/agents", "/", "/swarm-recap"):
        assert 'class="family-tabs"' not in dashboard.client.get(path).get_data(as_text=True), path


def test_agents_models_and_sessions_share_one_group_without_changing_other_groups(dashboard):
    agents = GROUPS["Agents"]
    assert [family["pages"][0]["href"] for family in agents] == [
        "/agents", "/models", "/sessions", "/operations/focus/", "/skill-health"]
    # Settings and Soul & Identity are links of the bar itself (the owner, 25 December), and every menu has its icon.
    assert [link["href"] for link in BAR] == ["/", "/chat/", "/settings", "/soul"] and "Settings" not in GROUPS
    icons = re.findall(r'data-icon="([^"]+)"', _header(dashboard.client.get("/soul").get_data(as_text=True)))
    assert len(icons) == len(GROUPS) == len(set(icons)) and not any(icon.isalnum() for icon in icons)
    header = _header(dashboard.client.get("/models").get_data(as_text=True))
    for path in ("/agents", "/models", "/sessions", "/chat/"):
        assert header.count(f'href="{path}"') == 1
        assert dashboard.client.get(path).status_code == 200
    assert [link["href"] for link in BAR].count("/chat/") == 1


@pytest.mark.parametrize("width,theme", [(1440, "dark"), (1440, "light"), (390, "dark"), (390, "light")])
def test_agents_group_keyboard_and_active_state(browser, dashboard, width, theme):
    page = browser.new_page(viewport={"width": width, "height": 900})
    try:
        open_page(page, dashboard, "/models", theme)
        if width == 390:
            page.locator(".menu-toggle").focus()
            page.keyboard.press("Enter")
            assert page.locator(".menu-toggle").get_attribute("aria-expanded") == "true"
        toggle = page.locator(".nav-dropdown-toggle", has_text="Agents")
        toggle.focus()
        assert "active" in toggle.get_attribute("class").split()
        page.keyboard.press("Enter")
        assert toggle.get_attribute("aria-expanded") == "true"
        items = toggle.locator("..").locator(".nav-dropdown-menu a")
        assert items.count() == 5
        assert [items.nth(i).get_attribute("href") for i in range(3)] == ["/agents", "/models", "/sessions"]
        assert items.nth(1).get_attribute("aria-current") == "page"
        items.first.wait_for(state="visible")
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.getAttribute('href')") == "/agents"
        page.keyboard.press("Escape")
        assert toggle.get_attribute("aria-expanded") == "false"
        assert page.evaluate("document.activeElement.textContent.trim()") == "Agents"
        items.first.wait_for(state="hidden")
        if width == 390:
            assert page.locator(".menu-toggle").get_attribute("aria-expanded") == "true"
            page.keyboard.press("Escape")
            assert page.locator(".menu-toggle").get_attribute("aria-expanded") == "false"
    finally:
        page.close()


@pytest.mark.parametrize("width", [1440, 390])
@pytest.mark.parametrize("target", ["/agents", "/models", "/sessions"])
def test_agents_links_open_their_original_pages_by_keyboard(browser, dashboard, width, target):
    page = browser.new_page(viewport={"width": width, "height": 900})
    try:
        open_page(page, dashboard, "/", "dark")
        if width == 390:
            page.locator(".menu-toggle").click()
        toggle = page.locator(".nav-dropdown-toggle", has_text="Agents")
        toggle.focus()
        page.keyboard.press("Enter")
        link = toggle.locator("..").locator(f'a[href="{target}"]')
        link.wait_for(state="visible")
        link.focus()
        page.keyboard.press("Enter")
        page.wait_for_url(f"{ORIGIN}{target}", wait_until="domcontentloaded")
        assert page.locator(f'#nav-links a[href="{target}"]').get_attribute("aria-current") == "page"
    finally:
        page.close()


def test_hovered_agents_group_reports_and_dismisses_its_state(browser, dashboard):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    try:
        open_page(page, dashboard, "/", "light")
        toggle = page.locator(".nav-dropdown-toggle", has_text="Agents")
        link = toggle.locator("..").locator('a[href="/agents"]')
        toggle.hover()
        link.wait_for(state="visible")
        assert toggle.get_attribute("aria-expanded") == "true"
        toggle.focus()
        page.keyboard.press("Escape")
        assert toggle.get_attribute("aria-expanded") == "false"
        link.wait_for(state="hidden")
        page.mouse.move(0, 0)
        toggle.hover()
        link.wait_for(state="visible")
        assert toggle.get_attribute("aria-expanded") == "true"
    finally:
        page.close()


def test_desktop_focus_still_opens_the_group_and_escape_dismisses_it(browser, dashboard):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    try:
        open_page(page, dashboard, "/", "dark")
        toggle = page.locator(".nav-dropdown-toggle", has_text="Agents")
        link = toggle.locator("..").locator('a[href="/agents"]')
        toggle.focus()
        link.wait_for(state="visible")
        assert toggle.get_attribute("aria-expanded") == "true"
        page.keyboard.press("Escape")
        link.wait_for(state="hidden")
        assert toggle.get_attribute("aria-expanded") == "false"
        page.locator('#nav-links a[href="/chat/"]').focus()
        toggle.focus()
        link.wait_for(state="visible")
        assert toggle.get_attribute("aria-expanded") == "true"
    finally:
        page.close()


def test_every_old_address_and_every_page_is_two_clicks_away_at_most(dashboard):
    def links(part):
        return re.findall(r'<a href="([^"]+)"', part)

    entries = links(_header(dashboard.client.get("/").get_data(as_text=True)))[1:]   # one click: an entry of the header
    assert len(entries) <= MOST_ENTRIES
    reached = set(entries)
    for entry in entries:                                                              # two: a tab of the page it opens
        if entry in PAGES:
            reached.update(links(_strip(dashboard.client.get(entry).get_data(as_text=True))))
    lost = []
    for old in [*BEFORE, *ORPHANS, *TABS, *FOLDED, *MERGED]:
        if old not in reached:                      # an address that moved leads to a page that is reached
            answer = dashboard.client.get(old)
            if answer.status_code != 301 or urlsplit(answer.headers["Location"]).path not in reached:
                lost.append(old)
    assert lost == []
    assert sorted(reached) == sorted(link["href"] for link in LINKS)


@pytest.mark.parametrize("width", [1440, 390])
def test_in_a_browser_the_family_tabs_lie_under_the_header_keep_the_width_and_answer_the_keyboard(browser, dashboard, width):
    [browse] = [family for family in GROUPS["Memory"] if family["label"].endswith(" Browse")]
    page = browser.new_page(viewport={"width": width, "height": 900})
    page.set_default_timeout(5000)
    try:
        open_page(page, dashboard, "/records", "dark")          # the last tab of the longest family
        laid = page.evaluate(LAID_OUT)
        assert laid["header"] <= laid["top"] + 0.5 and laid["bottom"] <= laid["main"] + 0.5
        assert laid["width"] <= laid["screen"] and laid["tools"] <= laid["screen"]
        assert laid["tabs"] == [tab["label"] for tab in browse["pages"]] and laid["shownInView"]
        assert laid["entries"] <= MOST_ENTRIES
        # At 1440 px the bar and every tab are in view; on a phone the button opens the bar and the tabs scroll sideways.
        assert (laid["bar"], laid["button"], laid["beyond"] > 0) == ((False, True, True) if width == 390 else (True, False, False))

        if laid["button"]:
            page.click(".menu-toggle")
        page.locator(".nav-dropdown-toggle", has_text="Memory").click()
        families = page.locator(".nav-dropdown.open .nav-dropdown-menu a")
        assert [label.strip() for label in families.all_text_contents()] == [family["label"] for family in GROUPS["Memory"]]
        families.last.wait_for(state="visible")                 # at 1440 px the group fades in
        assert all(families.nth(n).is_visible() for n in range(families.count()))
        assert page.locator('.nav-dropdown.open a[aria-current="true"]').text_content().strip().endswith(" Browse")
        page.keyboard.press("Escape")

        page.locator(".family-tab").first.focus()
        page.keyboard.press("Tab")
        focused = page.evaluate("[document.activeElement.getAttribute('href'), getComputedStyle(document.activeElement).outlineStyle]")
        assert focused[0] == browse["pages"][1]["href"] and focused[1] != "none"
        page.keyboard.press("Enter")
        page.wait_for_url(f"{ORIGIN}{browse['pages'][1]['href']}", wait_until="domcontentloaded")
        assert page.locator('.family-tab[aria-current="page"]').text_content().strip() == browse["pages"][1]["label"]
    finally:
        page.close()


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
