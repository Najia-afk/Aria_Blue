"""The browser skill fetches public web pages only (it sits on the internal network)."""
import pytest

from aria_skills.base import SkillConfig
from aria_skills.browser import BrowserSkill, internal_url_reason


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "http://docker-socket-proxy:2375/containers/aria-api/json",
    "http://aria-api:8000/api/goals",
    "http://localhost:5050/",
    "http://127.0.0.1:8000/",
    "http://2130706433/",
    "http://[::1]/",
    "http://192.168.1.50:9999/",
    "http://10.0.0.5/",
    "http://169.254.169.254/latest/meta-data/",
    "http://100.100.100.100/",
    "http://host.docker.internal:11434/",
    "http://nas.local/",
    "file:///etc/passwd",
    "ftp://example.org/",
    "not a url",
])
async def test_internal_and_non_web_addresses_are_refused(url):
    assert await internal_url_reason(url)


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["https://93.184.216.34/", "http://1.1.1.1/dns-query"])
async def test_public_addresses_are_allowed(url):
    assert await internal_url_reason(url) is None


@pytest.mark.asyncio
async def test_every_browser_tool_refuses_before_contacting_the_browser():
    skill = BrowserSkill(SkillConfig(name="browser", config={}))
    skill._client = object()  # any use of it would raise

    for call in (skill.navigate, skill.snapshot, skill.screenshot, skill.scrape):
        result = await call(url="http://docker-socket-proxy:2375/version")
        assert not result.success and "internal address" in result.error
