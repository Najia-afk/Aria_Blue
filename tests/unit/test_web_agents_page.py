"""One Agents page: a card for each agent, with a tag when the running Aria has it loaded and what it did.
The old addresses lead to it and the menu has one entry.
"""
import re

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
pytest.importorskip("requests")

from tests.unit.test_chat_phone_layout import browser as browser  # noqa: E402
from tests.unit.test_dashboard_numbers import open_page, settle, viewer  # noqa: E402, F401
from tests.unit.test_soul_and_swarm_pages import ROOT, dashboard  # noqa: E402, F401
from tests.unit.test_web_navigation import LINKS, MERGED  # noqa: E402

AGENTS_API = {
    "/agents/db": [
        {"agent_id": "analyst", "display_name": "Analyst", "agent_type": "sub_agent", "model": "litellm/m", "enabled": True,
         "temperature": 0.0, "max_tokens": 100, "timeout_seconds": 600, "skills": ["llm", "gone"], "capabilities": []},
        {"agent_id": "new", "display_name": "New", "agent_type": "agent", "model": "litellm/m", "enabled": True,
         "temperature": 0.7, "max_tokens": 100, "timeout_seconds": 600, "skills": [], "capabilities": []}],
    "/engine/agents": {"agents": [{"agent_id": "analyst", "enabled": True}]},
    "/engine/agents/metrics": {"total_messages": 12, "total_errors": 1, "agents": [
        {"agent_id": "analyst", "messages_processed": 12, "avg_latency_ms": 2500, "error_count": 1,
         "last_active_at": "2026-06-15T09:15:00Z"}]},
    "/engine/focus": [{"focus_id": "data", "display_name": "Data", "enabled": True}],
    "/skills": {"skills": [{"skill_name": "llm"}, {"skill_name": "browser"}]},
    "/models/db": [{"id": "m", "name": "M"}], "/modules": {"modules": []},
}


@pytest.mark.parametrize("old, new", [*MERGED.items(), ("/agents/manager", "/agents"), ("/agent-dashboard", "/agents")])
def test_an_old_address_leads_to_the_page(dashboard, old, new):
    answer = dashboard.client.get(old)
    assert answer.status_code == 301 and answer.headers["Location"].endswith(new)


def test_the_menu_has_one_entry_for_the_agents():
    assert [link["href"] for link in LINKS if "agent" in link["href"]] == ["/agents"]


def test_a_card_says_whether_the_agent_is_loaded_and_what_it_did_also_on_a_phone(viewer, dashboard):
    viewer.set_viewport_size({"width": 390, "height": 900})
    dashboard.api.update(AGENTS_API)
    seen = open_page(viewer, dashboard, "/agents")
    settle(viewer, "document.querySelectorAll('.agent-card').length === 2")

    analyst, new = (viewer.locator(".agent-card").nth(place) for place in (0, 1))
    assert "loaded" in analyst.text_content() and "loaded" not in new.text_content()
    assert "12 messages · 2.5 s an answer · 1 errors" in analyst.text_content()
    assert viewer.locator("#agentTotals").text_content() == "12 messages · 1 errors"
    assert [analyst.locator("a").nth(place).get_attribute("href") for place in (0, 1)] == [
        "/sessions?agent=analyst", "/operations/agents/analyst/prompt"]
    assert viewer.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert seen.errors == []


def test_the_form_keeps_what_it_does_not_know_and_ticks_the_skills(viewer, dashboard):
    dashboard.api.update({**AGENTS_API, "/agents/db/analyst": AGENTS_API["/agents/db"][0]})
    open_page(viewer, dashboard, "/agents")
    settle(viewer, "document.querySelectorAll('.agent-card').length === 2")

    viewer.locator(".agent-card").first.get_by_text("Edit").click()
    viewer.wait_for_function("document.getElementById('fId').value === 'analyst'")
    assert (viewer.input_value("#fModel"), viewer.input_value("#fTemp")) == ("litellm/m", "0")
    assert viewer.locator("#fSkillsList input:checked").evaluate_all("all => all.map(box => box.value)") == ["llm"]
    viewer.locator("#fSkillsList input[value=browser]").check()
    viewer.locator("#fSkillsList input[value=llm]").uncheck()
    assert viewer.input_value("#fSkills") == "gone, browser"


def test_an_agent_is_enabled_and_disabled_by_its_row():
    """15-H: the API has no POST under /engine/agents but /delegate."""
    engine = (ROOT / "src" / "api" / "routers" / "engine_agents.py").read_text(encoding="utf-8")
    rows = (ROOT / "src" / "api" / "routers" / "agents_crud.py").read_text(encoding="utf-8")
    assert re.findall(r'@router\.post\("([^"]*)"', engine) == ["/delegate"]
    assert sorted(re.findall(r'@router\.post\("[^"]*/\{agent_id\}/(\w+)"', rows)) == ["disable", "enable"]
