"""The browser opens the public web, the dashboard and the LAN, never other containers."""
import pytest

from aria_skills.base import SkillConfig
from aria_skills.browser import BrowserSkill, internal_url_reason


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "http://docker-socket-proxy:2375/containers/aria-api/json",   # Docker service names
    "http://aria-api:8000/api/goals",
    "http://litellm:4000/",
    "http://localhost:5050/",
    "http://127.0.0.1:8000/",
    "http://2130706433/",                                          # 127.0.0.1 as an integer
    "http://[::1]/",
    "http://172.18.0.2:8000/api/goals",                            # a container by address
    "http://[::ffff:172.18.0.2]/",
    "http://169.254.169.254/latest/meta-data/",
    "http://100.100.100.100/",
    "file:///etc/passwd",
    "ftp://example.org/",
    "not a url",
])
async def test_container_internal_and_non_web_addresses_are_refused(url):
    assert await internal_url_reason(url)


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "https://93.184.216.34/",
    "http://1.1.1.1/dns-query",
])
async def test_public_web_is_allowed(url):
    assert await internal_url_reason(url) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "http://192.168.1.50:5050/sprint-board",
    "http://192.168.65.254:5050/chat/",
    "http://10.0.0.5/",
])
async def test_private_lan_is_refused_by_default(url):
    assert await internal_url_reason(url)


@pytest.mark.asyncio
async def test_lan_ranges_are_configurable(monkeypatch):
    monkeypatch.setenv("ARIA_BROWSER_LAN_CIDRS", "192.168.1.0/24")

    assert await internal_url_reason("http://192.168.1.50/") is None
    assert await internal_url_reason("http://10.0.0.5/")
    assert await internal_url_reason("http://192.168.65.254:5050/")


@pytest.mark.asyncio
async def test_every_browser_tool_refuses_before_contacting_the_browser():
    skill = BrowserSkill(SkillConfig(name="browser", config={}))
    skill._client = object()  # any use of it would raise

    for call in (skill.navigate, skill.snapshot, skill.screenshot, skill.scrape, skill.open_tab):
        result = await call(url="http://docker-socket-proxy:2375/version")
        assert not result.success and "internal container address" in result.error
