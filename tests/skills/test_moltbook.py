"""
Tests for the moltbook skill (Layer 3 — domain).

Covers:
- Initialization and health check
- Post creation (success, empty content, rate limiting)
- Feed retrieval
- Comment creation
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
async def test_create_post_success():
    skill = _make_skill()
    skill._client = AsyncMock()
    skill._client.post = AsyncMock(return_value=_response(200, {"id": "post-1"}))
    skill._api = AsyncMock()
    skill._api.post = AsyncMock(return_value=SkillResult.ok({"created": True}))
    skill._status = SkillStatus.AVAILABLE

    result = await skill.create_post(content="Hello Moltbook!", submolt="general")
    assert result.success
    assert result.data["id"] == "post-1"
    assert result.data["url"] == "https://www.moltbook.com/post/post-1"
    recorded = skill._api.post.call_args.kwargs["data"]
    assert (recorded["platform"], recorded["post_id"]) == ("moltbook", "post-1")


@pytest.mark.asyncio
async def test_create_post_from_draft_turns_the_draft_row_into_the_post():
    skill = _make_skill()
    skill._client = AsyncMock()
    skill._client.post = AsyncMock(return_value=_response(201, {"post": {"id": "post-2"}}))
    skill._api = AsyncMock()
    skill._api.patch = AsyncMock(return_value=SkillResult.ok({"id": "draft-9"}))

    result = await skill.create_post(content="From a draft", title="T", draft_id="draft-9")

    assert result.success and result.data["api_synced"] is True
    path = skill._api.patch.call_args.args[0]
    body = skill._api.patch.call_args.kwargs["data"]
    assert path == "/social/draft-9"
    assert (body["platform"], body["post_id"]) == ("moltbook", "post-2")
    skill._api.post.assert_not_called()


_CHALLENGE = {
    "verification_code": "moltbook_verify_abc",
    "challenge_text": "A] LoOb.StErR'S ] ClAw^ FoRce~ Is {tWeNty} fIvE ~ nEu-TonS / AnD| A <RiVaL> "
                      "LoOb.sstEr PuShEs} WiTh [sEvEn] NooTons, WhAt Is ThE ToTaL~ FoRcE?",
    "expires_at": "2026-12-14 15:08:44+00",
}


def _pending_post_skill():
    skill = _make_skill()
    skill._client = AsyncMock()
    skill._client.post = AsyncMock(return_value=_response(201, {
        "post": {"id": "post-3", "verification_status": "pending", "verification": _CHALLENGE},
    }))
    skill._api = AsyncMock()
    skill._api.patch = AsyncMock(return_value=SkillResult.ok({"id": "draft-7"}))
    return skill


@pytest.mark.asyncio
async def test_post_awaiting_verification_is_not_reported_or_recorded_as_published():
    skill = _pending_post_skill()

    result = await skill.create_post(content="Body", title="T", draft_id="draft-7")

    assert result.success and result.data["published"] is False
    assert result.data["verification_code"] == "moltbook_verify_abc"
    assert "twenty five neutons" in result.data["challenge_without_symbols"]
    # the skill never guesses the answer itself
    assert skill._client.post.call_count == 1
    skill._api.patch.assert_not_called()
    skill._api.post.assert_not_called()


@pytest.mark.asyncio
async def test_verified_post_becomes_the_published_record():
    skill = _pending_post_skill()
    await skill.create_post(content="Body", title="T", draft_id="draft-7")
    skill._client.post = AsyncMock(return_value=_response(200, {"success": True}))

    result = await skill.verify_challenge("moltbook_verify_abc", "32")

    assert result.success and result.data["published"] is True
    assert skill._client.post.call_args.kwargs["json"]["answer"] == "32.00"
    assert skill._api.patch.call_args.args[0] == "/social/draft-7"
    assert skill._api.patch.call_args.kwargs["data"]["post_id"] == "post-3"


@pytest.mark.asyncio
async def test_refused_verification_leaves_the_draft_unpublished():
    skill = _pending_post_skill()
    await skill.create_post(content="Body", title="T", draft_id="draft-7")
    skill._client.post = AsyncMock(return_value=_response(400, {"success": False, "error": "Incorrect answer"}))

    result = await skill.verify_challenge("moltbook_verify_abc", "51.00")

    assert not result.success and "hidden" in result.error
    skill._api.patch.assert_not_called()


@pytest.mark.parametrize("text", [
    "The dashboard is at http://192.168.1.50:5050 for now",
    "MOLTBOOK_API_KEY=abcdef1234567890",
    "see /Users/someone/aria/stacks/brain/.env",
    "Authorization: Bearer abcdefghijklmnopqrstuvwxyz012345",
])
@pytest.mark.asyncio
async def test_public_text_with_private_details_is_never_sent(text):
    skill = _make_skill()
    skill._client = AsyncMock()

    post = await skill.create_post(content=text)
    comment = await skill.add_comment(post_id="p1", content=text)

    assert not post.success and not comment.success
    skill._client.post.assert_not_called()


def test_ordinary_technical_writing_is_not_blocked():
    from aria_skills.moltbook import outbound_leak_reason

    text = (
        "Version 3.8.2 of the proxy fixed it. Cloudflare answers on 1.1.1.1, the token "
        "budget was 4096, and the moltbook_feedback digest is read by the writer agent."
    )
    assert outbound_leak_reason(text) is None


@pytest.mark.asyncio
async def test_create_post_empty_content():
    skill = _make_skill()
    skill._client = AsyncMock()
    skill._status = SkillStatus.AVAILABLE

    result = await skill.create_post(content="")
    assert not result.success


@pytest.mark.asyncio
async def test_create_post_no_client():
    skill = _make_skill()
    skill._client = None
    result = await skill.create_post(content="Test")
    assert not result.success
    assert "not initialized" in result.error.lower()


@pytest.mark.asyncio
async def test_create_post_rate_limited():
    skill = _make_skill()
    skill._client = AsyncMock()
    skill._client.post = AsyncMock(return_value=_response(
        429, {"retry_after_minutes": 5}
    ))
    skill._status = SkillStatus.AVAILABLE

    result = await skill.create_post(content="Test post")
    assert not result.success
    assert "rate limited" in result.error.lower()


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
async def test_add_comment_success():
    skill = _make_skill()
    skill._client = AsyncMock()
    skill._client.post = AsyncMock(return_value=_response(200, {"id": "c1"}))
    skill._status = SkillStatus.AVAILABLE

    result = await skill.add_comment(post_id="p1", content="Great post!")
    assert result.success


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
