"""X skill: token renewal, link pricing, the monthly budget that gates every paid call,
and what is sent: the writer's stored draft, never the caller's words (S-152)."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from aria_engine.x_budget import cycle_month
from aria_skills.base import SkillConfig, SkillResult
from aria_skills.x import XSkill, available_now, contains_link, post_cost
from tests.skills.drafts_api import DraftsApi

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
    skill._api.get_social_posts = AsyncMock(return_value=SkillResult.ok({"items": []}))
    # The drafts the writer saved: the API answers the tool with their stored values.
    skill.drafts = DraftsApi()
    skill._api.get, skill._api.patch = skill.drafts.get, skill.drafts.patch
    return skill


def _post(skill: XSkill, text: str, **metadata) -> str:
    """The id of an x_draft the writer saved."""
    return skill.drafts.draft("x_draft", text, **metadata)


def _answer(skill: XSkill, text: str, post_id: str = "123456") -> str:
    """The id of an x_reply_draft the writer saved for the post ``post_id``."""
    return skill.drafts.draft("x_reply_draft", text, post_id=post_id)


@pytest.mark.asyncio
async def test_expired_token_is_renewed_and_the_rotated_pair_is_saved(tmp_path):
    skill = _skill()
    skill._token_file = tmp_path / "x_oauth.json"
    skill._tokens = {"access_token": "old", "refresh_token": "refresh-1", "expires_at": time.time() - 5,
                     "user": {"id": "42", "username": "aria"}}
    renewed = MagicMock(status_code=200)
    renewed.json.return_value = {"access_token": "new", "refresh_token": "refresh-2", "expires_in": 7200}
    skill._client.post = AsyncMock(return_value=renewed)

    result = await skill.create_post(draft_id=_post(skill, "A short thought"))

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

    result = await skill.create_post(draft_id=_post(skill, "A short thought"))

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


def test_budget_is_released_from_the_12th_to_the_12th():
    assert available_now(5.0, 0.0, datetime(2026, 12, 12, tzinfo=timezone.utc)) < 0.5
    assert available_now(5.0, 0.0, datetime(2027, 1, 11, 23, tzinfo=timezone.utc)) == 5.0
    assert available_now(5.0, 5.0, datetime(2027, 1, 11, tzinfo=timezone.utc)) == 0.0


@pytest.mark.parametrize("day, month", [
    ((2026, 12, 11), "2026-11"), ((2026, 12, 12), "2026-12"), ((2027, 1, 11), "2026-12"), ((2027, 1, 12), "2027-01"),
])
def test_the_counter_is_named_by_the_month_its_cycle_started_in(day, month):
    assert cycle_month(datetime(*day, tzinfo=timezone.utc)) == month


def _published(cost: float, at: str, **row) -> dict:
    return {"posted_at": at, "metadata": {"status": "published", "cost_usd": cost}, **row}


@pytest.mark.asyncio
async def test_a_counter_reset_to_zero_is_raised_to_what_the_published_posts_cost():
    skill = _skill(ledger={"spent_usd": 0.0, "posts": 0, "mentions_read": 0})
    rows = {"x": [
        _published(0.2, "2026-12-14T17:28:43+00:00"),
        _published(0.015, "2026-12-14T18:37:19+00:00"),
        _published(0.2, "2026-12-11T10:00:00+00:00"),  # the cycle before
        {"posted_at": "2026-12-14T10:00:00+00:00", "metadata": {"simulated": True}},
    ], "x_reply": [_published(0.015, "2026-12-14T19:00:00+00:00")]}
    skill._api.get_social_posts = AsyncMock(side_effect=lambda platform, limit: SkillResult.ok({"items": rows[platform]}))

    status = (await skill.get_status()).data

    assert (status["spent_usd"], status["posts"], status["replies"], status["link_posts"]) == (0.23, 2, 1, 1)
    assert status["link_posts_left_this_week"] == 1 and status["posted_today"] is False


@pytest.mark.asyncio
async def test_nothing_is_sent_when_the_published_posts_cannot_be_read():
    skill = _skill()
    skill._api.get_social_posts = AsyncMock(return_value=SkillResult.fail("API unavailable"))

    result = await skill.create_post(draft_id=_post(skill, "A thought"))

    assert not result.success
    skill._client.request.assert_not_called()


@pytest.mark.asyncio
async def test_a_post_x_did_not_answer_for_is_counted_and_not_to_be_repeated():
    skill = _skill()
    skill._client.request = AsyncMock(side_effect=httpx.ReadTimeout("slow"))

    result = await skill.create_post(draft_id=_post(skill, "A thought"))

    assert not result.success and "Do not send this draft again" in result.error
    assert json.loads(skill._api.set_memory.call_args.args[1])["spent_usd"] == 0.015


@pytest.mark.asyncio
async def test_post_is_sent_recorded_and_charged():
    skill = _skill()

    draft = _post(skill, "Is an explicit 'no results' honest or a dead end?")

    result = await skill.create_post(draft_id=draft, text="The publisher's own words")

    assert result.success and result.data["url"] == "https://x.com/i/web/status/1999"
    assert skill._client.request.call_args.kwargs["json"] == {"text": "Is an explicit 'no results' honest or a dead end?"}
    assert result.data["api_synced"] is True and "never sent" in result.data["note"]
    saved = json.loads(skill._api.set_memory.call_args.args[1])
    assert saved["spent_usd"] == 0.015 and saved["posts"] == 1
    row = skill.drafts.rows[draft]
    assert (row["platform"], row["post_id"], row["metadata"]["published_by"]) == ("x", "1999", "publisher")
    skill._api.post.assert_not_called()

    # the next call sees what the first one spent
    status = await skill.get_status()
    assert status.data["spent_usd"] == 0.015 and status.data["posts"] == 1


@pytest.mark.asyncio
async def test_spending_stops_when_a_cost_cannot_be_recorded():
    skill = _skill()
    skill._api.set_memory = AsyncMock(return_value=SkillResult.fail("API unavailable"))

    first = await skill.create_post(draft_id=_post(skill, "This one is sent and paid"))
    second = await skill.create_post(draft_id=_post(skill, "This one must not be sent"))

    assert first.success
    assert not second.success and "could not be recorded" in second.error
    assert skill._client.request.call_count == 1


@pytest.mark.asyncio
async def test_withheld_budget_is_not_treated_as_an_empty_ledger():
    skill = _skill()
    skill._api.get_memory = AsyncMock(return_value=SkillResult.ok({"withheld": {"internal": 1}}))

    result = await skill.create_post(draft_id=_post(skill, "A thought"))

    assert not result.success and "budget record could not be read" in result.error
    skill._client.request.assert_not_called()
    skill._api.set_memory.assert_not_called()


@pytest.mark.asyncio
async def test_writers_draft_becomes_the_published_record():
    skill = _skill()
    thought, real_answer = _post(skill, "A thought"), _answer(skill, "A real answer")

    post = await skill.create_post(draft_id=thought)
    answer = await skill.reply(draft_id=real_answer, post_id="999", text="The publisher's own words")

    assert post.success and answer.success
    assert skill._client.request.call_args.kwargs["json"] == {
        "text": "A real answer", "reply": {"in_reply_to_tweet_id": "123456"},
    }
    first, second = skill._api.patch.call_args_list
    assert first.args[0] == f"/social/{thought}" and first.kwargs["data"]["platform"] == "x"
    assert second.args[0] == f"/social/{real_answer}" and second.kwargs["data"]["platform"] == "x_reply"
    assert second.kwargs["data"]["metadata"]["in_reply_to"] == "123456"
    skill._api.post.assert_not_called()


@pytest.mark.parametrize("make, why", [
    (lambda _skill: None, "draft_id is required"),
    (lambda skill: skill.drafts.draft("x_draft", "Written by the sender", author="publisher"), "the agent that is sending it"),
    (lambda skill: skill.drafts.draft("x_draft", "Nobody's", author=""), "no recorded author"),
    (lambda skill: skill.drafts.draft("x_draft", "Returned", refusal={"check": "not_specific"}), "editor check refused"),
    (lambda skill: _answer(skill, "An answer"), "this draft is a x_reply_draft"),
], ids=["no id", "written by the sender", "no author", "refused by the editor", "another platform"])
@pytest.mark.asyncio
async def test_nothing_is_sent_or_charged_without_a_draft_written_by_another_agent(make, why):
    skill = _skill()

    result = await skill.create_post(draft_id=make(skill), text="The publisher's own words")

    assert not result.success and result.error.startswith("Not sent: ")
    assert why in result.error and "Next step: " in result.error
    skill._client.request.assert_not_called()
    skill._api.set_memory.assert_not_called()


@pytest.mark.asyncio
async def test_an_answer_whose_draft_names_no_numeric_post_is_not_sent():
    skill = _skill()

    result = await skill.reply(draft_id=_answer(skill, "An answer", post_id="the-latest-one"), post_id="123456")

    assert not result.success and "not the numeric id" in result.error and "Next step: " in result.error
    skill._client.request.assert_not_called()


@pytest.mark.asyncio
async def test_a_sent_post_whose_record_could_not_be_stored_says_so():
    skill = _skill()
    draft = _post(skill, "A thought")
    skill._api.patch = AsyncMock(return_value=SkillResult.fail("PATCH failed: 500"))

    result = await skill.create_post(draft_id=draft)

    assert result.success and result.data["published"] is True and result.data["api_synced"] is False
    assert "Do not send this draft again" in result.data["note"]
    skill._api.post.assert_not_called()


@pytest.mark.asyncio
async def test_status_says_when_today_s_post_is_already_out():
    skill = _skill()
    assert (await skill.get_status()).data["posted_today"] is False

    await skill.create_post(draft_id=_post(skill, "Today's thought"))
    assert (await skill.get_status()).data["posted_today"] is True

    await skill.reply(draft_id=_answer(skill, "An answer"))  # answers do not use up the daily post
    saved = json.loads(skill._api.set_memory.call_args.args[1])
    assert saved["posts"] == 1 and saved["replies"] == 1 and saved["budget_usd"] == 5.0


@pytest.mark.asyncio
async def test_nothing_is_sent_when_the_budget_is_used():
    skill = _skill(ledger={"spent_usd": 5.0})

    result = await skill.create_post(draft_id=_post(skill, "one more"))

    assert not result.success and "Over budget" in result.error
    skill._client.request.assert_not_called()


@pytest.mark.asyncio
async def test_link_needs_explicit_approval_and_respects_the_weekly_limit():
    text = "long version: moltbook.com/post/abc"
    unapproved = _skill()
    refused = await unapproved.create_post(draft_id=_post(unapproved, text))
    assert not refused.success and "allow_link" in refused.error

    used = _skill(ledger={"spent_usd": 0.4, "link_post_times": ["2026-12-13T18:45:00+00:00", "2026-12-14T18:45:00+00:00"]})
    capped = await used.create_post(draft_id=_post(used, text), allow_link=True)
    assert not capped.success and "per week" in capped.error
    used._client.request.assert_not_called()

    allowed = _skill()
    sent = await allowed.create_post(draft_id=_post(allowed, text), allow_link=True)
    assert sent.success and sent.data["cost_usd"] == 0.2


@pytest.mark.asyncio
@pytest.mark.parametrize("plan, allow_link, sent_text", [
    ("link", True, "A question. https://www.moltbook.com/post/abc"),
    ("link", False, "A question."),
    ("plain", True, "A question."),
])
async def test_the_link_of_a_link_post_is_the_stored_url_and_only_when_planned_and_allowed(plan, allow_link, sent_text):
    skill = _skill()
    skill.drafts.link_url = "https://www.moltbook.com/post/abc"

    result = await skill.create_post(draft_id=_post(skill, "A question.", plan=plan), allow_link=allow_link)

    assert result.success and skill._client.request.call_args.kwargs["json"] == {"text": sent_text}


@pytest.mark.asyncio
async def test_without_app_credentials_or_authorization_nothing_is_sent(tmp_path):
    skill = _skill()
    skill._client_id = ""
    assert (await skill.get_status()).data["configured"] is False
    assert "not configured" in (await skill.create_post(draft_id=_post(skill, "hello"))).error

    skill._client_id = "client-id"
    skill._tokens = {}
    skill._token_file = tmp_path / "missing.json"
    status = await skill.get_status()
    assert status.data["configured"] is True and status.data["usable"] is False
    assert "not connected" in (await skill.create_post(draft_id=_post(skill, "hello"))).error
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
