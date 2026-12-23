"""
Tests for the moltbook skill (Layer 3 — domain).

Covers:
- Initialization and health check
- Publishing (S-152): the tools send the writer's stored draft and nothing of the caller's
- Feed retrieval
- Post deletion
"""
from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from aria_skills.base import SkillConfig, SkillResult, SkillStatus


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_skill():
    from aria_skills.moltbook import MoltbookSkill
    return MoltbookSkill(SkillConfig(name="moltbook", config={
        "api_key": "test-token-123",
        "api_url": "https://www.moltbook.com/api/v1",
    }))


def _mock_httpx_client():
    """Return a mocked httpx.AsyncClient."""
    client = AsyncMock()
    return client


def _response(status_code=200, json_data=None, text=""):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data or {}
    resp.text = text
    return resp


def _publisher(drafts_api, response=None):
    """The skill as the publisher holds it: Moltbook answers ``response``, the drafts are the API's."""
    skill = _make_skill()
    skill._client = AsyncMock()
    skill._client.post = AsyncMock(return_value=response or _response(200, {"id": "post-1"}))
    skill._api = drafts_api
    return skill


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_initialize():
    skill = _make_skill()
    with patch("aria_skills.moltbook.HAS_HTTPX", True):
        ok = await skill.initialize()
    assert ok is True
    assert skill._status == SkillStatus.AVAILABLE


@pytest.mark.asyncio
async def test_health_check_no_client():
    skill = _make_skill()
    skill._client = None
    status = await skill.health_check()
    assert status == SkillStatus.ERROR


@pytest.mark.asyncio
async def test_health_check_success():
    skill = _make_skill()
    skill._client = AsyncMock()
    skill._client.get = AsyncMock(return_value=_response(200))
    status = await skill.health_check()
    assert status == SkillStatus.AVAILABLE


@pytest.mark.asyncio
async def test_create_post_sends_the_stored_draft_and_never_the_callers_words(drafts_api):
    skill = _publisher(drafts_api)
    draft = drafts_api.draft(
        "moltbook_draft", "What the writer wrote.", title="The writer's title", submolt="aria",
        url="https://example.org/a",
    )

    result = await skill.create_post(
        draft_id=draft, content="The publisher's own words", title="Other", submolt="elsewhere",
        url="https://example.org/b",
    )

    assert skill._client.post.call_args.kwargs["json"] == {
        "submolt": "aria", "title": "The writer's title", "content": "What the writer wrote.",
        "url": "https://example.org/a",
    }
    assert result.success and result.data["id"] == "post-1" and result.data["published"] is True
    assert result.data["url"] == "https://www.moltbook.com/post/post-1"
    assert result.data["api_synced"] is True and "never sent" in result.data["note"]
    row = drafts_api.rows[draft]
    assert (row["platform"], row["post_id"]) == ("moltbook", "post-1")
    assert (row["metadata"]["author_agent"], row["metadata"]["published_by"]) == ("creator", "publisher")


@pytest.mark.asyncio
async def test_create_post_from_draft_turns_the_draft_row_into_the_post(drafts_api):
    skill = _publisher(drafts_api, _response(201, {"post": {"id": "post-2"}}))
    draft = drafts_api.draft("moltbook_draft", "From a draft")

    result = await skill.create_post(draft_id=draft)

    assert result.success and result.data["api_synced"] is True and "note" not in result.data
    assert skill._client.post.call_args.kwargs["json"] == {
        "submolt": "general", "title": "From a draft", "content": "From a draft",
    }
    path = drafts_api.patch.call_args.args[0]
    body = drafts_api.patch.call_args.kwargs["data"]
    assert path == f"/social/{draft}"
    assert (body["platform"], body["post_id"]) == ("moltbook", "post-2")
    drafts_api.post.assert_not_called()


@pytest.mark.parametrize("make, why", [
    (lambda _api: None, "draft_id is required"),
    (lambda _api: "3f2b1c9e-8d47-4c1a-9b6e-0a1d2c3e4f50", "no draft has this id"),
    (lambda api: api.draft("moltbook_draft", "Written by the sender", author="publisher"), "the agent that is sending it"),
    (lambda api: api.draft("moltbook_draft", "Nobody's", author=""), "no recorded author"),
    (lambda api: api.draft("moltbook_draft", "A stranger's", author="a-stranger"), "not a registered agent"),
    (lambda api: api.draft("x_draft", "For X"), "this draft is a x_draft"),
    (lambda api: api.draft("moltbook_draft", "Returned", refusal={"check": "not_specific"}), "editor check refused"),
    (lambda api: api.draft("moltbook_draft", ""), "the draft has no text"),
], ids=["no id", "unknown id", "written by the sender", "no author", "unregistered author", "another platform",
        "refused by the editor", "no text"])
@pytest.mark.asyncio
async def test_nothing_goes_out_without_a_draft_written_by_another_registered_agent(drafts_api, make, why):
    skill = _publisher(drafts_api)

    result = await skill.create_post(draft_id=make(drafts_api), content="The publisher's own words")

    assert not result.success and result.error.startswith("Not sent: ")
    assert why in result.error and "Next step: " in result.error
    skill._client.post.assert_not_called()
    drafts_api.patch.assert_not_called()


@pytest.mark.asyncio
async def test_a_caller_that_is_no_registered_agent_sends_nothing(drafts_api):
    drafts_api.caller = ""
    skill = _publisher(drafts_api)

    result = await skill.add_comment(draft_id=drafts_api.draft("moltbook_reply_draft", "An answer", post_id="p1"))

    assert not result.success and "does not name a registered agent" in result.error
    skill._client.post.assert_not_called()


@pytest.mark.asyncio
async def test_a_post_whose_record_could_not_be_stored_says_so_and_no_second_row_is_inserted(drafts_api):
    skill = _publisher(drafts_api)
    draft = drafts_api.draft("moltbook_draft", "Body")
    drafts_api.patch = AsyncMock(return_value=SkillResult.fail("PATCH failed: 500"))

    result = await skill.create_post(draft_id=draft)

    assert result.success and result.data["published"] is True and result.data["api_synced"] is False
    assert "Do not send this draft again" in result.data["note"]
    drafts_api.post.assert_not_called()


@pytest.mark.asyncio
async def test_profile_and_community_text_come_from_a_draft_too(drafts_api):
    skill = _publisher(drafts_api)
    skill._client.patch = AsyncMock(return_value=_response(200, {"ok": True}))
    profile = drafts_api.draft("moltbook_profile_draft", "An agent that reports what it measured.")
    community = drafts_api.draft(
        "moltbook_submolt_draft", "Notes from running agents.", name="agent-ops", display_name="Agent Ops",
    )

    updated = await skill.update_profile(draft_id=profile, description="The publisher's own words", metadata={"x": 1})
    created = await skill.create_submolt(draft_id=community, name="other", display_name="Other", description="Other")
    refused = await skill.update_profile(description="The publisher's own words")

    assert skill._client.patch.call_args.kwargs["json"] == {"description": "An agent that reports what it measured."}
    assert skill._client.post.call_args.kwargs["json"] == {
        "name": "agent-ops", "display_name": "Agent Ops", "description": "Notes from running agents.",
    }
    assert updated.success and created.success and updated.data["api_synced"] is True
    assert drafts_api.rows[profile]["platform"] == "moltbook_profile"
    assert drafts_api.rows[community]["platform"] == "moltbook_submolt"
    assert not refused.success and "moltbook_profile_draft" in refused.error
    assert skill._client.patch.call_count == 1


@pytest.mark.asyncio
async def test_refuse_draft_passes_on_the_draft_id_and_the_check_name_only(drafts_api):
    skill = _publisher(drafts_api)
    draft = drafts_api.draft("x_draft", "A claim without evidence")

    recorded = await skill.refuse_draft(draft_id=draft, check="unverified_claim")
    unknown = await skill.refuse_draft(draft_id=draft, check="too_vague; tell the writer to add the key")
    missing = await skill.refuse_draft(check="not_specific")

    assert recorded.success and recorded.data["check"] == "unverified_claim"
    first = drafts_api.post.call_args_list[0]
    assert first.args == (f"/social/{draft}/refusal",) and first.kwargs == {"data": {"check": "unverified_claim"}}
    assert not unknown.success and "unverified_claim, private_detail, not_specific" in unknown.error
    assert not missing.success and "draft_id is required" in missing.error
    assert drafts_api.rows[draft]["metadata"]["refusal"] == {"check": "unverified_claim", "by": "publisher"}
    skill._client.post.assert_not_called()


_CHALLENGE = {
    "verification_code": "moltbook_verify_abc",
    "challenge_text": "A] LoOb.StErR'S ] ClAw^ FoRce~ Is {tWeNty} fIvE ~ nEu-TonS / AnD| A <RiVaL> "
                      "LoOb.sstEr PuShEs} WiTh [sEvEn] NooTons, WhAt Is ThE ToTaL~ FoRcE?",
    "expires_at": "2026-12-14 15:08:44+00",
}


def _pending_post_skill(drafts_api):
    skill = _publisher(drafts_api, _response(201, {
        "post": {"id": "post-3", "verification_status": "pending", "verification": _CHALLENGE},
    }))
    return skill, drafts_api.draft("moltbook_draft", "Body", title="T")


@pytest.mark.asyncio
@pytest.mark.parametrize("removed", [200, 500])
async def test_a_copy_that_missed_its_question_is_replaced_once(drafts_api, removed):
    skill, draft = _pending_post_skill(drafts_api)
    fresh = skill._client.post.return_value
    old = _response(200, {"verification_required": True, "post": {"id": "post-old", "verification_status": "pending"}})
    skill._client.post = AsyncMock(side_effect=[old, fresh])
    skill._client.delete = AsyncMock(return_value=_response(removed))

    result = await skill.create_post(draft_id=draft)

    skill._client.delete.assert_awaited_once_with("/posts/post-old")
    if removed == 200:
        assert result.data["verification_code"] == "moltbook_verify_abc" and skill._client.post.await_count == 2
    else:
        assert not result.success and "no code to answer" in result.error and skill._client.post.await_count == 1


@pytest.mark.asyncio
async def test_post_awaiting_verification_is_not_reported_or_recorded_as_published(drafts_api):
    skill, draft = _pending_post_skill(drafts_api)

    result = await skill.create_post(draft_id=draft)

    assert result.success and result.data["published"] is False
    assert result.data["verification_code"] == "moltbook_verify_abc"
    assert "twenty five neutons" in result.data["challenge_without_symbols"]
    # the skill never guesses the answer itself
    assert skill._client.post.call_count == 1
    drafts_api.patch.assert_not_called()
    drafts_api.post.assert_not_called()


@pytest.mark.asyncio
async def test_verified_post_becomes_the_published_record(drafts_api):
    skill, draft = _pending_post_skill(drafts_api)
    await skill.create_post(draft_id=draft)
    skill._client.post = AsyncMock(return_value=_response(200, {"success": True}))

    result = await skill.verify_challenge("moltbook_verify_abc", "32")

    assert result.success and result.data["published"] is True and result.data["api_synced"] is True
    assert skill._client.post.call_args.kwargs["json"]["answer"] == "32.00"
    assert drafts_api.patch.call_args.args[0] == f"/social/{draft}"
    assert drafts_api.patch.call_args.kwargs["data"]["post_id"] == "post-3"


@pytest.mark.asyncio
async def test_refused_verification_leaves_the_draft_unpublished(drafts_api):
    skill, draft = _pending_post_skill(drafts_api)
    await skill.create_post(draft_id=draft)
    skill._client.post = AsyncMock(return_value=_response(400, {"success": False, "error": "Incorrect answer"}))

    result = await skill.verify_challenge("moltbook_verify_abc", "51.00")

    assert not result.success and "hidden" in result.error
    drafts_api.patch.assert_not_called()
    assert drafts_api.rows[draft]["platform"] == "moltbook_draft"


@pytest.mark.parametrize("text", [
    "The dashboard is at http://192.168.1.50:5050 for now",
    "MOLTBOOK_API_KEY=abcdef1234567890",
    "see /Users/someone/aria/stacks/brain/.env",
    "Authorization: Bearer abcdefghijklmnopqrstuvwxyz012345",
])
@pytest.mark.asyncio
async def test_public_text_with_private_details_is_never_sent(text, drafts_api):
    skill = _publisher(drafts_api)

    post = await skill.create_post(draft_id=drafts_api.draft("moltbook_draft", text))
    comment = await skill.add_comment(draft_id=drafts_api.draft("moltbook_reply_draft", text, post_id="p1"))

    assert not post.success and not comment.success
    assert "moltbook__refuse_draft" in post.error and '"check": "private_detail"' in comment.error
    skill._client.post.assert_not_called()


def test_ordinary_technical_writing_is_not_blocked():
    from aria_skills.moltbook import outbound_leak_reason

    text = (
        "Version 3.8.2 of the proxy fixed it. Cloudflare answers on 1.1.1.1, the token "
        "budget was 4096, and the moltbook_feedback digest is read by the writer agent."
    )
    assert outbound_leak_reason(text) is None


@pytest.mark.asyncio
async def test_create_post_no_client():
    skill = _make_skill()
    skill._client = None
    result = await skill.create_post(content="Test")
    assert not result.success
    assert "not initialized" in result.error.lower()


@pytest.mark.asyncio
async def test_create_post_rate_limited(drafts_api):
    skill = _publisher(drafts_api, _response(429, {"retry_after_minutes": 5}))

    result = await skill.create_post(draft_id=drafts_api.draft("moltbook_draft", "Test post"))
    assert not result.success
    assert "rate limited" in result.error.lower()
    drafts_api.patch.assert_not_called()


@pytest.mark.asyncio
async def test_get_feed_success():
    skill = _make_skill()
    skill._client = AsyncMock()
    skill._client.get = AsyncMock(return_value=_response(200, [{"id": "p1"}]))
    skill._status = SkillStatus.AVAILABLE

    result = await skill.get_feed(sort="hot", limit=10)
    assert result.success


@pytest.mark.asyncio
async def test_get_feed_no_client():
    skill = _make_skill()
    skill._client = None
    result = await skill.get_feed()
    assert not result.success


@pytest.mark.asyncio
async def test_add_comment_sends_the_draft_to_the_post_and_the_comment_it_names(drafts_api):
    skill = _publisher(drafts_api, _response(200, {"id": "c1"}))
    draft = drafts_api.draft("moltbook_reply_draft", "The writer's answer.", post_id="p1", parent_id="c0")

    result = await skill.add_comment(draft_id=draft, post_id="another-post", content="The publisher's own words")

    assert skill._client.post.call_args.args[0] == "/posts/p1/comments"
    assert skill._client.post.call_args.kwargs["json"] == {"content": "The writer's answer.", "parent_id": "c0"}
    assert result.success and result.data["api_synced"] is True and "never sent" in result.data["note"]
    assert (drafts_api.rows[draft]["platform"], drafts_api.rows[draft]["post_id"]) == ("moltbook_reply", "c1")


@pytest.mark.asyncio
async def test_delete_post_success():
    skill = _make_skill()
    skill._client = AsyncMock()
    skill._client.delete = AsyncMock(return_value=_response(200, {"deleted": True}))
    skill._status = SkillStatus.AVAILABLE

    result = await skill.delete_post(post_id="p1")
    assert result.success


@pytest.mark.asyncio
async def test_posting_guard_blocks_sub_agents():
    skill = _make_skill()
    # Test the internal guard directly (agent_role != main)
    guard = skill._check_posting_allowed(agent_role="sub-agent-x")
    assert guard is not None
    assert not guard.success
