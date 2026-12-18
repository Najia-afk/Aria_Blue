"""
Tests for the social skill (Layer 3 — domain).

Covers:
- Initialization
- Post creation (default platform, disabled platform)
- Post listing
- Post publishing
- Post deletion
- Schedule intent
"""
from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, patch

from aria_skills.base import SkillConfig, SkillResult, SkillStatus
from aria_skills.social import SocialSkill


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_skill(mock_api):
    skill = SocialSkill(SkillConfig(name="social"))
    return skill


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_initialize(mock_api_client):
    with patch("aria_skills.social.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = SocialSkill(SkillConfig(name="social"))
        ok = await skill.initialize()
    assert ok is True
    assert skill._status == SkillStatus.AVAILABLE


@pytest.mark.asyncio
async def test_health_check(mock_api_client):
    with patch("aria_skills.social.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = SocialSkill(SkillConfig(name="social"))
        await skill.initialize()
    status = await skill.health_check()
    assert status == SkillStatus.AVAILABLE


@pytest.mark.asyncio
async def test_create_post_default_platform(mock_api_client):
    mock_api_client.create_social_post = AsyncMock(return_value=SkillResult.ok({
        "id": "post-1", "created": True, "platform": "moltbook_draft", "published": False,
    }))
    with patch("aria_skills.social.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = SocialSkill(SkillConfig(name="social"))
        await skill.initialize()
        result = await skill.create_post(content="Hello world", platform="moltbook")
    assert result.success and result.data["status"] == "draft"
    saved = mock_api_client.create_social_post.call_args.kwargs
    assert (saved["platform"], saved["content"]) == ("moltbook", "Hello world")


@pytest.mark.asyncio
@pytest.mark.parametrize("answer, why", [
    (SkillResult.fail("Failed to create social post (403): Draft not saved: the call does not name a registered agent"),
     "the call does not name a registered agent"),
    (SkillResult.ok({"created": False, "skipped": True, "reason": "test_payload"}), "the API stored nothing (test_payload)"),
], ids=["refused by the API", "answered but not stored"])
async def test_a_row_the_api_did_not_store_is_not_reported_as_saved_or_scheduled(mock_api_client, answer, why):
    """S-152: no write answers ok when nothing was stored, and the API's reason reaches the agent."""
    mock_api_client.create_social_post = AsyncMock(return_value=answer)
    with patch("aria_skills.social.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = SocialSkill(SkillConfig(name="social"))
        await skill.initialize()
        saved = await skill.social_post(content="A draft", platform="moltbook_draft")
        scheduled = await skill.social_schedule(
            content="Later", platform="moltbook", scheduled_for="2026-03-01T12:00:00+00:00",
        )
    assert not saved.success and saved.error.startswith("Not saved, nothing was stored: ") and why in saved.error
    assert not scheduled.success and scheduled.error.startswith("Not scheduled, nothing was stored: ")
    assert skill._posts == []


@pytest.mark.asyncio
async def test_create_post_disabled_platform(mock_api_client):
    with patch("aria_skills.social.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = SocialSkill(SkillConfig(name="social"))
        await skill.initialize()
        result = await skill.create_post(content="Test", platform="twitter")
        email = await skill.create_post(content="Test", platform="email")
    assert not result.success
    assert "x__create_post" in result.error
    assert not email.success and "disabled" in email.error.lower()


@pytest.mark.asyncio
async def test_create_post_disabled_x_platform(mock_api_client):
    with patch("aria_skills.social.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = SocialSkill(SkillConfig(name="social"))
        await skill.initialize()
        result = await skill.create_post(content="Test", platform="x")
    assert not result.success


@pytest.mark.asyncio
async def test_get_posts(mock_api_client):
    mock_api_client.get = AsyncMock(return_value=SkillResult.ok([
        {"id": "p1", "content": "Post 1"},
        {"id": "p2", "content": "Post 2"},
    ]))
    with patch("aria_skills.social.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = SocialSkill(SkillConfig(name="social"))
        await skill.initialize()
        result = await skill.get_posts(limit=10)
    assert result.success


@pytest.mark.asyncio
async def test_publish_post(mock_api_client):
    mock_api_client.put = AsyncMock(return_value=SkillResult.ok({"status": "published"}))
    with patch("aria_skills.social.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = SocialSkill(SkillConfig(name="social"))
        await skill.initialize()
        result = await skill.publish_post(post_id="post-1")
    assert result.success


@pytest.mark.asyncio
async def test_delete_post(mock_api_client):
    mock_api_client.delete = AsyncMock(return_value=SkillResult.ok({"deleted": True}))
    with patch("aria_skills.social.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = SocialSkill(SkillConfig(name="social"))
        await skill.initialize()
        result = await skill.delete_post(post_id="post-1")
    assert result.success


@pytest.mark.asyncio
async def test_social_schedule_valid(mock_api_client):
    mock_api_client.create_social_post = AsyncMock(return_value=SkillResult.ok({"id": "row-1", "created": True}))
    with patch("aria_skills.social.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = SocialSkill(SkillConfig(name="social"))
        await skill.initialize()
        result = await skill.social_schedule(
            content="Scheduled post",
            platform="moltbook",
            scheduled_for="2026-03-01T12:00:00+00:00",
            simulate=True,
        )
    assert result.success
    assert result.data["scheduled"] is True
    assert result.data["persisted_record"] == {"id": "row-1", "created": True}


@pytest.mark.asyncio
async def test_social_schedule_invalid_timestamp(mock_api_client):
    with patch("aria_skills.social.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = SocialSkill(SkillConfig(name="social"))
        await skill.initialize()
        result = await skill.social_schedule(
            content="Bad",
            platform="moltbook",
            scheduled_for="not-a-timestamp",
        )
    assert not result.success
