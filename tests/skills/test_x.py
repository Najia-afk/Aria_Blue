"""X skill: request signing, link pricing, and the monthly budget that gates every paid call."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from aria_skills.base import SkillConfig, SkillResult
from aria_skills.x import XSkill, available_now, contains_link, oauth1_header, post_cost

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


def _skill(ledger: dict | None = None, budget: float = 5.0) -> XSkill:
    skill = XSkill(SkillConfig(name="x", config={}))
    skill._keys = {"consumer_key": "ck", "consumer_secret": "cs", "token": "tk", "token_secret": "ts"}
    skill._budget = budget
    skill._now = lambda: NOW
    skill._client = MagicMock()
    response = MagicMock(status_code=201)
    response.json.return_value = {"data": {"id": "1999", "text": "ok"}}
    skill._client.request = AsyncMock(return_value=response)
    skill._api = MagicMock()
    skill._api.get_memory = AsyncMock(return_value=SkillResult.ok({"value": ledger} if ledger else None))
    skill._api.set_memory = AsyncMock(return_value=SkillResult.ok({}))
    skill._api.post = AsyncMock(return_value=SkillResult.ok({}))
    return skill


def test_signature_matches_the_example_in_x_documentation():
    header = oauth1_header(
        "POST", "https://api.twitter.com/1.1/statuses/update.json",
        {"include_entities": "true", "status": "Hello Ladies + Gentlemen, a signed OAuth request!"},
        "xvz1evFS4wEEPTGEFPHBog", "kAcSOqF21Fu85e7zjz7ZN2U4ZRhfV3WpwPAoE3Z7kBw",
        "370773112-GmHxMAgYyLbNEtIKZeRNFsMKPR9EyMZeS9weJAEb", "LswwdoUaIvS8ltyTt5jkRh4J50vUPVVHtR2YPi5kE",
        nonce="kYjzVBB8Y0ZFabxSWbWovY3uYSQ2pTgmZeNu2VS4cg", timestamp="1318622958",
    )
    assert re.search(r'oauth_signature="([^"]+)"', header).group(1) == "hCtSmYh%2BiHYCEqBWrE7C7hYmtUk%3D"


@pytest.mark.parametrize("text,is_link", [
    ("read https://www.moltbook.com/post/abc", True),
    ("see moltbook.com/post/abc", True),
    ("the models.yaml file", True),
    ("a thought, e.g. this one. And v3.8.2 is out", False),
    ("Is 'no results' honest? I think so.", False),
])
def test_links_are_priced_as_links(text, is_link):
    assert contains_link(text) is is_link
    assert post_cost(text) == (0.2 if is_link else 0.015)


def test_budget_is_released_through_the_month():
    assert available_now(5.0, 0.0, datetime(2026, 12, 1, tzinfo=timezone.utc)) < 0.5
    assert available_now(5.0, 0.0, datetime(2026, 12, 31, tzinfo=timezone.utc)) == 5.0
    assert available_now(5.0, 5.0, datetime(2026, 12, 31, tzinfo=timezone.utc)) == 0.0


@pytest.mark.asyncio
async def test_post_is_sent_recorded_and_charged():
    skill = _skill()

    result = await skill.create_post("Is an explicit 'no results' honest or a dead end?")

    assert result.success and result.data["url"] == "https://x.com/i/web/status/1999"
    saved = skill._api.set_memory.call_args.args[1]
    assert saved["spent_usd"] == 0.015 and saved["posts"] == 1
    assert skill._api.post.call_args.kwargs["data"]["post_id"] == "1999"


@pytest.mark.asyncio
async def test_nothing_is_sent_when_the_budget_is_used():
    skill = _skill(ledger={"spent_usd": 5.0})

    result = await skill.create_post("one more")

    assert not result.success and "Over budget" in result.error
    skill._client.request.assert_not_called()


@pytest.mark.asyncio
async def test_link_needs_explicit_approval_and_respects_the_weekly_limit():
    refused = await _skill().create_post("long version: moltbook.com/post/abc")
    assert not refused.success and "allow_link" in refused.error

    used = _skill(ledger={"spent_usd": 0.4, "link_post_times": ["2026-12-13T18:45:00+00:00", "2026-12-14T18:45:00+00:00"]})
    capped = await used.create_post("long version: moltbook.com/post/abc", allow_link=True)
    assert not capped.success and "per week" in capped.error
    used._client.request.assert_not_called()

    allowed = _skill()
    sent = await allowed.create_post("long version: moltbook.com/post/abc", allow_link=True)
    assert sent.success and sent.data["cost_usd"] == 0.2


@pytest.mark.asyncio
async def test_without_keys_the_skill_reports_not_configured_and_sends_nothing():
    skill = _skill()
    skill._keys = {}

    status = await skill.get_status()
    result = await skill.create_post("hello")

    assert status.data == {"configured": False, "note": "No X API keys. Skip X."}
    assert not result.success and "not configured" in result.error
    skill._client.request.assert_not_called()
