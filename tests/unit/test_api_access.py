"""What Aria may call of the API beyond her tools (aria_models/api_access.yaml): each entry exists, the rest is refused."""
import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from aria_skills.api_client import AriaAPIClient, endpoint_access
from aria_skills.base import SkillConfig

ROOT = Path(__file__).resolve().parents[2]


def _client():
    return AriaAPIClient(SkillConfig(name="api_client", config={}))


def test_every_open_route_exists():
    api = (ROOT / "docs/reference/api.md").read_text(encoding="utf-8")
    served = set(re.findall(r"^\| (GET|POST|PUT|PATCH|DELETE) \| `([^`]+)`", api, re.M))
    named = {(method, path) for method, paths in endpoint_access.rules()["open"].items() for path in paths}
    assert len(named) > 50 and named - served == set()


@pytest.mark.parametrize("method, path, words", [
    ("GET", "/engine/chat/sessions/1/export", "private"),
    ("GET", "/export", "private chats"),
    ("POST", "/soul/SOUL.md", "never written"),
    ("DELETE", "/engine/cron/work_cycle", "schedule__switch_job"),
    ("DELETE", "/engine/quota-block/x", "limit"),
    ("PATCH", "/memory-scope/semantic/1", "owner's"),
    ("GET", "/social/telegram", "owner's chat"),
    ("POST", "/admin/services/aria-api/restart", "Propose"),
    ("POST", "/models/reload", "Propose"),
    ("DELETE", "/activities/1", "not rewritten"),
    ("GET", "/something/new", "not on the list"),
    ("GET", "/skills/../export", "plainly"),
    ("GET", "/skills/a%2F..%2Fb/health", "plainly"),
    ("GET", "/flow?minutes=5", "params"),
])
def test_what_is_not_hers_is_refused_with_the_way_that_is(method, path, words):
    client = _client()
    client._request_with_retry = lambda *_args, **_kwargs: pytest.fail("a request was sent")
    answer = asyncio.run(client.call_endpoint(method, path))
    assert not answer.success and words in answer.error


def test_an_open_route_is_called_and_a_long_answer_is_shortened():
    sent = []

    async def request(method, path, **kwargs):
        sent.append((method, path, kwargs))
        return SimpleNamespace(text="x" * 30000 if path == "/flow" else "short", json=lambda: {"runs": 3})

    client = _client()
    client._request_with_retry = request
    answer = asyncio.run(client.call_endpoint("get", "/api/engine/cron/work_cycle/history", {"limit": 3}))
    assert answer.data == {"runs": 3} and sent == [("GET", "/engine/cron/work_cycle/history", {"params": {"limit": 3}})]
    assert asyncio.run(client.call_endpoint("GET", "/flow")).data["shortened"] is True
    found = asyncio.run(client.find_endpoint("how do my agents do")).data["endpoints"]
    assert found[0]["path"].startswith("/engine/agents/metrics")
