"""Her own hands in the browser (aria_skills/browser/hands.py): refs, what is refused, and when a browser goes.

A stand-in answers the DevTools commands and tells the events Chrome tells; the real address check runs.
"""
import asyncio
import base64
from pathlib import Path

import pytest

import agents_sync
from aria_engine.tool_registry import ToolRegistry
from aria_models import workspace_files
from aria_skills import browser
from aria_skills.base import SkillConfig
from aria_skills.browser import cdp, hands
from aria_skills.turn_identity import begin_turn

ROOT = Path(__file__).resolve().parents[2]
SITE, INSIDE = "http://1.1.1.1/", "http://172.18.0.2:8000/api/goals"  # addresses, so nothing is looked up
FIELD, SECRET, LINK, TEXT = 11, 12, 13, 14


def _node(number, role, name, *children, **properties):
    return {"nodeId": str(number), "backendDOMNodeId": number, "role": {"value": role}, "name": {"value": name},
            "childIds": [str(child) for child in children],
            "properties": [{"name": key, "value": {"value": value}} for key, value in properties.items()]}


class FakeBrowser:
    """The commands it was sent, and what a page of its own does when it is opened or clicked."""

    def __init__(self):
        self.sent, self.closed, self.on_event, self._tasks = [], False, None, []
        self.leads_to, self.redirects_to, self.opened, self.document = "", "", 0, 100
        self.nodes = [_node(1, "RootWebArea", "Shop", FIELD, SECRET, TEXT, LINK), _node(FIELD, "textbox", "Name", focusable=True),
                      _node(SECRET, "textbox", "Password", focusable=True), _node(TEXT, "StaticText", "Read the"),
                      _node(LINK, "link", "manual", focusable=True)]

    def run(self, work):
        self._tasks.append(asyncio.ensure_future(work))

    async def close(self):
        self.closed = True

    def commands(self, method):
        return [params for name, params in self.sent if name == method]

    async def _ask(self, url, session, frame, kind="Document", method="GET"):
        """A request as the interception sees it; True when the skill lets it go."""
        number = f"r{len(self.sent)}"
        self.on_event("Fetch.requestPaused", {"requestId": number, "frameId": frame, "resourceType": kind,
                                                 "request": {"url": url, "method": method}}, "")
        for _ in range(100):
            await asyncio.sleep(0.01)
            for name, params in self.sent:
                if name.startswith("Fetch.") and params.get("requestId") == number:
                    return name == "Fetch.continueRequest"
        raise AssertionError("the request was never answered")

    async def _go(self, url, session, frame):
        for stop in filter(None, (url, self.redirects_to)):
            if not await self._ask(stop, session, frame):
                return {"errorText": "net::ERR_ABORTED"}
        self.on_event("Page.frameNavigated", {"frame": {"id": frame, "url": url}}, session)
        self.on_event("Page.frameStoppedLoading", {"frameId": frame}, session)
        return {}

    async def send(self, method, params=None, session=""):
        params = params or {}
        self.sent.append((method, params))
        frame = session.replace("s", "t")
        if method == "Target.createBrowserContext":
            return {"browserContextId": "own"}
        if method == "Target.createTarget":
            self.opened += 1
            target = f"t{self.opened}"
            self.on_event("Target.attachedToTarget", {"sessionId": f"s{self.opened}", "targetInfo": {
                "targetId": target, "type": "page", "browserContextId": "own"}}, "")
            return {"targetId": target}
        if method == "Page.navigate":
            return await self._go(params["url"], session, frame)
        if method == "Input.dispatchMouseEvent" and params["type"] == "mouseReleased" and self.leads_to:
            await self._go(self.leads_to, session, frame)
        if method == "Runtime.callFunctionOn":
            code, node = params["functionDeclaration"], int(params["objectId"])
            facts = {"file": False, "disabled": False, "readonly": False, "whole": False, "field": node != LINK, "secret": node == SECRET}
            return {"result": {"value": facts if code == hands.FACTS else True if code == hands.FOCUS else ""}}
        return {
            "Accessibility.getFullAXTree": {"nodes": self.nodes},
            "DOM.getDocument": {"root": {"nodeId": 1}}, "DOM.querySelectorAll": {"nodeIds": [2]},
            "DOM.describeNode": {"node": {"backendNodeId": SECRET}},
            "DOM.getContentQuads": {"quads": [[0, 0, 10, 0, 10, 10, 0, 10]]},
            "DOM.resolveNode": {"object": {"objectId": str(params.get("backendNodeId"))}},
            "Page.createIsolatedWorld": {"executionContextId": 1},
            "Page.captureScreenshot": {"data": base64.b64encode(b"a picture").decode()},
            "Runtime.evaluate": {"result": {"value": "Shop"}},
        }.get(method, {})


@pytest.fixture
def skill(monkeypatch):
    skill, skill.browsers = browser.BrowserSkill(SkillConfig(name="browser")), []

    async def connect(*_):
        skill.browsers.append(FakeBrowser())
        return skill.browsers[-1]

    monkeypatch.delenv("ARIA_BROWSER_LAN_CIDRS", raising=False)
    monkeypatch.setattr(cdp.Cdp, "open", connect)
    monkeypatch.setattr(hands, "_browsers", {})
    monkeypatch.setattr(hands, "_opening", asyncio.Lock())
    begin_turn("aria", "chat")
    yield skill
    begin_turn("", "")


@pytest.mark.asyncio
async def test_a_ref_names_an_element_until_the_page_changes(skill):
    seen = (await skill.open_tab(SITE)).data
    assert seen["outline"].splitlines() == ['[e1] textbox "Name"', '[e2] textbox "Password" (password field: closed to you)',
                                            "Read the manual [e3]"]
    typed = await skill.act("p1", "type", "e1", "Ada")
    chrome = skill.browsers[0]
    assert typed.data["outline"] == seen["outline"] and chrome.commands("Input.insertText") == [{"text": "Ada"}]

    chrome.leads_to = "http://1.0.0.1/next"
    after = (await skill.act("p1", "click", "manual")).data
    assert after["url"] == "http://1.0.0.1/next" and "[e4]" in after["outline"] and "[e1]" not in after["outline"]
    old = await skill.act("p1", "type", "e1", "Eve")
    assert not old.success and "Look again" in old.error and len(chrome.commands("Input.insertText")) == 1


@pytest.mark.asyncio
async def test_nothing_is_typed_into_a_password_field(skill):
    await skill.open_tab(SITE)
    for target in ("e2", "Password"):
        answer = await skill.act("p1", "type", target, "hunter2")
        assert not answer.success and "owner's" in answer.error and "hunter2" not in answer.error
    assert not skill.browsers[0].commands("Input.insertText") and not skill.browsers[0].commands("Input.dispatchKeyEvent")


@pytest.mark.asyncio
@pytest.mark.parametrize("address, said", [(INSIDE, "internal container address"), ("https://www.x.com/someone", "social network")])
async def test_a_click_does_not_lead_where_the_address_would_be_refused(skill, address, said):
    await skill.open_tab(SITE)
    chrome = skill.browsers[0]
    chrome.leads_to = address
    answer = await skill.act("p1", "click", "e3")
    assert not answer.success and said in answer.error and len(chrome.commands("Fetch.failRequest")) == 1
    assert (await skill.look("p1")).data["url"] == SITE  # the page stays and can be used


@pytest.mark.asyncio
async def test_a_redirect_and_a_request_of_the_page_do_not_reach_an_internal_address(skill, monkeypatch):
    await skill.open_tab(SITE)
    chrome = skill.browsers[0]
    assert not await chrome._ask(INSIDE, "s1", "t1", "Fetch") and await chrome._ask("http://1.1.1.1/a.js", "s1", "t1", "Script")
    chrome.redirects_to = INSIDE
    answer = await skill.open_tab("http://1.0.0.1/old")
    assert not answer.success and "internal container address" in answer.error
    assert (await skill.look("p1")).success and not (await skill.look("p2")).success


@pytest.mark.asyncio
async def test_a_page_of_the_owners_network_is_read_and_nothing_is_sent_to_it(skill, monkeypatch):
    monkeypatch.setenv("ARIA_BROWSER_LAN_CIDRS", "192.168.1.0/24")
    assert (await skill.open_tab("http://192.168.1.50:5050/proposals")).success
    chrome = skill.browsers[0]
    assert not await chrome._ask("http://192.168.1.50:5050/api/proposals/1", "s1", "t1", "Fetch", "PATCH")
    assert "sends nothing there" in (await skill.look("p1")).data["notes"][0]
    assert await chrome._ask("http://1.1.1.1/form", "s1", "t1", "Document", "POST")


@pytest.mark.asyncio
async def test_a_name_that_led_to_an_internal_address_after_all_closes_the_page(skill):
    await skill.open_tab(SITE)
    skill.browsers[0].on_event("Network.responseReceived", {"type": "Document", "frameId": "t1", "response": {
        "url": "http://changed.example/", "status": 200, "remoteIPAddress": "172.18.0.2"}}, "s1")
    await asyncio.sleep(0.05)
    assert skill.browsers[0].commands("Target.closeTarget") == [{"targetId": "t1"}]
    assert not (await skill.look("p1")).success


@pytest.mark.asyncio
async def test_a_page_that_asks_for_a_person_is_told_and_left_alone(skill):
    await skill.open_tab(SITE)
    skill.browsers[0].nodes = [_node(1, "RootWebArea", "", 2), _node(2, "button", "Verify you are human")]
    assert "not worked around" in (await skill.look("p1")).data["captcha"]
    assert not (await skill.act("p1", "click", "Verify you are human")).success
    assert not skill.browsers[0].commands("Input.dispatchMouseEvent")


@pytest.mark.asyncio
async def test_each_chat_has_its_own_browser_and_an_idle_one_goes(skill, monkeypatch):
    await skill.open_tab(SITE)
    begin_turn("creator", "chat")
    assert not (await skill.look("p1")).success
    await skill.open_tab(SITE)
    monkeypatch.setattr(hands, "MAX_BROWSERS", 2)
    begin_turn("aria", "another chat")
    refused = await skill.open_tab(SITE)
    assert not refused.success and "in use" in refused.error and len(skill.browsers) == 2

    begin_turn("aria", "chat")
    assert (await skill.close_tab("p1")).data["open"] == [] and skill.browsers[0].closed  # the last page takes its browser along
    monkeypatch.setattr(hands, "IDLE_SECONDS", 0.05)
    assert (await skill.open_tab(SITE)).success and not skill.browsers[2].closed
    await asyncio.sleep(0.3)
    assert skill.browsers[2].closed and "No page is open" in (await skill.look("p1")).error
    await skill.cleanup()
    assert all(one.closed for one in skill.browsers)


@pytest.mark.asyncio
async def test_pages_are_limited(skill, monkeypatch):
    monkeypatch.setattr(hands, "MAX_PAGES", 1)
    await skill.open_tab(SITE)
    second = await skill.open_tab(SITE)
    assert not second.success and "close_tab" in second.error and (await skill.look("p1")).success


@pytest.mark.asyncio
async def test_a_screenshot_is_a_file_the_clean_up_knows(skill, monkeypatch, tmp_path):
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(tmp_path))
    await skill.open_tab(SITE)
    answer = (await skill.look("p1", screenshot=True)).data
    path = answer["screenshot"].removeprefix("aria_memories/")
    assert (tmp_path / path).read_bytes() == b"a picture"
    assert workspace_files.machine_kind(path) == ("browser_screenshots", answer["kept_days"])


def test_an_isolated_agent_has_no_browser():
    registry = ToolRegistry()
    registry.discover_from_manifests(ROOT / "aria_skills")
    declared = agents_sync._parse_agents_md((ROOT / "aria_mind" / "AGENTS.md").read_text(encoding="utf-8"))
    held = registry.build_agent_skill_map(
        [{key: agent[key] for key in ("agent_id", "focus_type", "skills", "isolated")} for agent in declared])
    offered = {agent: {tool["function"]["name"] for tool in registry.get_tools_for_llm(skills)} for agent, skills in held.items()}
    isolated = [agent["agent_id"] for agent in declared if agent["isolated"]]
    assert isolated and "browser__act" in offered["aria"]
    assert not [name for agent in isolated for name in offered[agent] if name.startswith("browser__")]
