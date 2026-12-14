"""X skill: token renewal, link pricing, and the monthly budget that gates every paid call."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from aria_skills.base import SkillConfig, SkillResult
from aria_skills.x import XSkill, available_now, contains_link, post_cost

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


def _skill(ledger: dict | None = None, budget: float = 5.0) -> XSkill:
    skill = XSkill(SkillConfig(name="x", config={}))
    skill._client_id, skill._client_secret = "client-id", "client-secret"
    skill._tokens = {"access_token": "access-1", "refresh_token": "refresh-1", "expires_at": time.time() + 3600}
    skill._budget = budget
    skill._now = lambda: NOW
    skill._client = MagicMock()
    response = MagicMock(status_code=201)
    response.json.return_value = {"data": {"id": "1999", "text": "ok"}}
    skill._client.request = AsyncMock(return_value=response)
    skill._api = MagicMock()
    # The memory API stores and returns text: a structured value is refused.
    stored = {"value": json.dumps(ledger)} if ledger else None

    async def set_memory(key, value, category="general"):
        if not isinstance(value, str):
            return SkillResult.fail("422: value must be a string")
        stored_now = {"value": value}
        skill._api.get_memory = AsyncMock(return_value=SkillResult.ok(stored_now))
        return SkillResult.ok({"key": key, "upserted": True})

    skill._api.get_memory = AsyncMock(return_value=SkillResult.ok(stored))
    skill._api.set_memory = AsyncMock(side_effect=set_memory)
    skill._api.post = AsyncMock(return_value=SkillResult.ok({}))
    return skill


@pytest.mark.asyncio
async def test_expired_token_is_renewed_and_the_rotated_pair_is_saved(tmp_path):
    skill = _skill()
    skill._token_file = tmp_path / "x_oauth.json"
    skill._tokens = {"access_token": "old", "refresh_token": "refresh-1", "expires_at": time.time() - 5,
                     "user": {"id": "42", "username": "aria"}}
    renewed = MagicMock(status_code=200)
    renewed.json.return_value = {"access_token": "new", "refresh_token": "refresh-2", "expires_in": 7200}
    skill._client.post = AsyncMock(return_value=renewed)

    result = await skill.create_post("A short thought")

    assert result.success
    refresh_call = skill._client.post.call_args
    assert refresh_call.args[0].endswith("/oauth2/token")
    assert refresh_call.kwargs["data"]["refresh_token"] == "refresh-1"
    assert skill._client.request.call_args.kwargs["headers"] == {"Authorization": "Bearer new"}
    saved = json.loads(skill._token_file.read_text())
    assert (saved["access_token"], saved["refresh_token"], saved["user"]["id"]) == ("new", "refresh-2", "42")
    assert oct(skill._token_file.stat().st_mode & 0o777) == "0o600"


@pytest.mark.asyncio
async def test_refused_renewal_sends_nothing_and_charges_nothing(tmp_path):
    skill = _skill()
    skill._token_file = tmp_path / "x_oauth.json"
    skill._tokens = {"access_token": "old", "refresh_token": "revoked", "expires_at": 0}
    skill._client.post = AsyncMock(return_value=MagicMock(status_code=400))

    result = await skill.create_post("A short thought")

    assert not result.success and "reconnect" in result.error
    skill._client.request.assert_not_called()
    skill._api.set_memory.assert_not_called()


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
    saved = json.loads(skill._api.set_memory.call_args.args[1])
    assert saved["spent_usd"] == 0.015 and saved["posts"] == 1
    assert skill._api.post.call_args.kwargs["data"]["post_id"] == "1999"

    # the next call sees what the first one spent
    status = await skill.get_status()
    assert status.data["spent_usd"] == 0.015 and status.data["posts"] == 1


@pytest.mark.asyncio
async def test_spending_stops_when_a_cost_cannot_be_recorded():
    skill = _skill()
    skill._api.set_memory = AsyncMock(return_value=SkillResult.fail("API unavailable"))

    first = await skill.create_post("This one is sent and paid")
    second = await skill.create_post("This one must not be sent")

    assert first.success
    assert not second.success and "could not be recorded" in second.error
    assert skill._client.request.call_count == 1


@pytest.mark.asyncio
async def test_writers_draft_becomes_the_published_record():
    skill = _skill()
    skill._api.patch = AsyncMock(return_value=SkillResult.ok({"id": "draft-4"}))

    post = await skill.create_post("A thought", draft_id="draft-4")
    answer = await skill.reply("123456", "A real answer", draft_id="draft-5")

    assert post.success and answer.success
    first, second = skill._api.patch.call_args_list
    assert first.args[0] == "/social/draft-4" and first.kwargs["data"]["platform"] == "x"
    assert second.args[0] == "/social/draft-5" and second.kwargs["data"]["platform"] == "x_reply"
    assert second.kwargs["data"]["metadata"]["in_reply_to"] == "123456"
    skill._api.post.assert_not_called()


@pytest.mark.asyncio
async def test_search_is_charged_per_post_returned():
    skill = _skill()
    found = MagicMock(status_code=200)
    found.json.return_value = {"data": [
        {"id": str(i), "author_id": "9", "text": f"post {i}", "public_metrics": {"like_count": i, "reply_count": 0}}
        for i in range(10)
    ]}
    skill._client.request = AsyncMock(return_value=found)

    result = await skill.search_recent("agent memory")

    assert result.success and len(result.data["posts"]) == 10
    params = skill._client.request.call_args.kwargs["params"]
    assert params["query"] == "(agent memory) -is:retweet -is:reply lang:en" and params["max_results"] == 10
    assert "expansions" not in params  # user objects are billed separately
    saved = json.loads(skill._api.set_memory.call_args.args[1])
    assert saved["spent_usd"] == 0.05 and saved["posts_read"] == 10 and saved["budget_usd"] == 5.0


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
async def test_without_app_credentials_or_authorization_nothing_is_sent(tmp_path):
    skill = _skill()
    skill._client_id = ""
    assert (await skill.get_status()).data["configured"] is False
    assert "not configured" in (await skill.create_post("hello")).error

    skill._client_id = "client-id"
    skill._tokens = {}
    skill._token_file = tmp_path / "missing.json"
    status = await skill.get_status()
    assert status.data["configured"] is True and status.data["usable"] is False
    assert "not connected" in (await skill.create_post("hello")).error
    skill._client.request.assert_not_called()


def test_authorize_link_asks_for_a_renewable_read_write_grant():
    import base64
    import hashlib
    import importlib.util
    from pathlib import Path
    from urllib.parse import parse_qs, urlparse

    path = Path(__file__).resolve().parents[2] / "scripts" / "x_authorize.py"
    spec = importlib.util.spec_from_file_location("x_authorize", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    verifier, challenge = module.pkce_pair()
    query = parse_qs(urlparse(module.authorize_url("client-id", "state-1", challenge)).query)

    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    assert challenge == expected and query["code_challenge_method"] == ["S256"]
    assert query["redirect_uri"] == ["http://127.0.0.1:8765/callback"]
    assert set(query["scope"][0].split()) == {"tweet.read", "tweet.write", "users.read", "offline.access"}
