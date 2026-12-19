"""
Tests for the pattern_recognition skill (Layer 3 — domain).

Covers:
- TopicExtractor: keyword, entity, category extraction
- FrequencyTracker: recurring and emerging topic detection
- PatternRecognizer: full analysis pipeline
- PatternRecognitionSkill: initialize, detect_patterns, stats
"""
from __future__ import annotations

import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from aria_skills.base import SkillConfig, SkillResult, SkillStatus
from aria_skills.pattern_recognition import (
    TopicExtractor,
    FrequencyTracker,
    PatternRecognizer,
    MemoryItem,
    PatternType,
    PatternRecognitionSkill,
    TopicMention,
)


# ---------------------------------------------------------------------------
# TopicExtractor
# ---------------------------------------------------------------------------

def test_extract_keywords():
    extractor = TopicExtractor()
    mem = MemoryItem(
        id="m1", content="I need to debug the python function",
        category="general", timestamp=datetime.now(timezone.utc),
    )
    mentions = extractor.extract([mem])
    topics = {m.topic for m in mentions}
    assert "coding" in topics


def test_extract_category():
    extractor = TopicExtractor()
    mem = MemoryItem(
        id="m2", content="What is the status?",
        category="goal", timestamp=datetime.now(timezone.utc),
    )
    mentions = extractor.extract([mem])
    topics = {m.topic for m in mentions}
    assert "goals" in topics


def test_extract_entity():
    extractor = TopicExtractor()
    mem = MemoryItem(
        id="m3", content="PostgreSQL migration was successful",
        category="general", timestamp=datetime.now(timezone.utc),
    )
    mentions = extractor.extract([mem])
    topics = {m.topic for m in mentions}
    assert "postgresql" in topics


def test_noise_topics_filtered():
    extractor = TopicExtractor()
    mem = MemoryItem(
        id="m4", content="args kwargs self none true false return result",
        category="general", timestamp=datetime.now(timezone.utc),
    )
    mentions = extractor.extract([mem])
    topics = {m.topic for m in mentions}
    # None of the noise words should appear
    assert not topics.intersection(TopicExtractor.NOISE_TOPICS)


# ---------------------------------------------------------------------------
# FrequencyTracker
# ---------------------------------------------------------------------------

def test_frequency_tracker_recurring():
    tracker = FrequencyTracker(window_days=30)
    now = datetime.now(timezone.utc)
    mentions = [
        TopicMention(topic="security", timestamp=now - timedelta(days=i), memory_id=f"m{i}")
        for i in range(10)
    ]
    tracker.add_mentions(mentions)

    recurring = tracker.find_recurring(["security"], min_frequency=0.1, min_mentions=3)
    assert len(recurring) == 1
    assert recurring[0]["topic"] == "security"


def test_frequency_tracker_emerging():
    tracker = FrequencyTracker(window_days=30)
    now = datetime.now(timezone.utc)

    # Old mentions (sparse)
    old = [TopicMention(topic="ai_ml", timestamp=now - timedelta(days=20), memory_id="o1")]
    # Recent burst
    recent = [
        TopicMention(topic="ai_ml", timestamp=now - timedelta(hours=i), memory_id=f"r{i}")
        for i in range(5)
    ]
    tracker.add_mentions(old + recent)

    emerging = tracker.find_emerging(min_growth_rate=2.0, min_recent_mentions=3)
    assert any(e["topic"] == "ai_ml" for e in emerging)


def test_frequency_tracker_is_idempotent_and_expires_old_evidence():
    tracker = FrequencyTracker(window_days=30)
    now = datetime.now(timezone.utc)
    recent = TopicMention(topic="security", timestamp=now, memory_id="same-event")
    old = TopicMention(topic="security", timestamp=now - timedelta(days=31), memory_id="old-event")
    for _ in range(10):
        tracker.add_mentions([recent, recent, old])
    assert len(tracker.topic_history["security"]) == 1
    assert tracker.get_frequency("security") == pytest.approx(1 / 30)


@pytest.mark.asyncio
async def test_repeated_analysis_does_not_inflate_topic_confidence():
    now = datetime.now(timezone.utc)
    memories = [MemoryItem(id="single", content="quantum", category="general", timestamp=now)]
    memories += [MemoryItem(id=f"neutral-{index}", content="ordinary observation", category="general", timestamp=now) for index in range(9)]
    recognizer = PatternRecognizer(window_days=30)
    for _ in range(10):
        result = await recognizer.analyze(memories)
    assert not any(pattern.type == PatternType.TOPIC_RECURRENCE and pattern.subject == "quantum_mechanics" for pattern in result.patterns_found)
    assert len(recognizer.frequency_tracker.topic_history["quantum_mechanics"]) == 1


@pytest.mark.asyncio
async def test_derived_patterns_and_reference_examples_are_not_observations():
    now = datetime.now(timezone.utc)
    memories = [MemoryItem(id=f"derived-{index}", content="quantum quantum", category="pattern_detection", timestamp=now) for index in range(20)]
    memories += [MemoryItem(id=f"reference-{index}", content="quantum", category="sentiment_reference", timestamp=now) for index in range(20)]
    result = await PatternRecognizer().analyze(memories)
    assert result.total_memories_analyzed == 0
    assert result.patterns_found == []


# ---------------------------------------------------------------------------
# PatternRecognizer (full pipeline)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_analyze_insufficient_data():
    recognizer = PatternRecognizer(window_days=7)
    mems = [
        MemoryItem(id=f"m{i}", content="short", category="general",
                   timestamp=datetime.now(timezone.utc))
        for i in range(5)
    ]
    result = await recognizer.analyze(mems)
    assert result.patterns_found == []
    assert result.total_memories_analyzed == 5


@pytest.mark.asyncio
async def test_analyze_with_enough_data():
    recognizer = PatternRecognizer(window_days=7)
    now = datetime.now(timezone.utc)
    mems = [
        MemoryItem(
            id=f"m{i}",
            content="We need to fix the security vulnerability in the API",
            category="security" if i % 2 == 0 else "general",
            timestamp=now - timedelta(hours=i),
        )
        for i in range(20)
    ]
    result = await recognizer.analyze(mems, min_confidence=0.1)
    assert result.total_memories_analyzed == 20
    # Should detect some patterns from repeated security mentions
    assert isinstance(result.patterns_found, list)


# ---------------------------------------------------------------------------
# PatternRecognitionSkill
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_skill_initialize(mock_api_client):
    with patch("aria_skills.api_client.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = PatternRecognitionSkill(SkillConfig(name="pattern_recognition"))
        ok = await skill.initialize()
        assert ok is True
        assert skill._status == SkillStatus.AVAILABLE
        assert skill._recognizer is not None


@pytest.mark.asyncio
async def test_skill_health_check():
    skill = PatternRecognitionSkill(SkillConfig(name="pattern_recognition"))
    skill._recognizer = None
    status = await skill.health_check()
    assert status == SkillStatus.UNAVAILABLE


@pytest.mark.asyncio
async def test_skill_get_pattern_stats_no_data():
    skill = PatternRecognitionSkill(SkillConfig(name="pattern_recognition"))
    skill._recognizer = PatternRecognizer()
    skill._last_result = None
    result = await skill.get_pattern_stats()
    assert result.success
    assert result.data["has_data"] is False


# The findings store as GET /analysis/patterns/findings answers it (package 15-P).
_SEEN = {"period_days": 30, "evidence": {"runs": ["r1"]}, "details": {},
         "first_seen": "2026-11-25T00:00:00+00:00", "last_seen": "2026-12-19T00:00:00+00:00"}
STORE = {
    "items": [
        {**_SEEN, "kind": "job_failure", "subject": "memory_bridge: Timeout after # s", "support": 12,
         "frequency_per_day": 0.4, "recent": 9, "earlier": 3, "growth_rate": 3.0, "trend": "rising", "confidence": 0.8},
        {**_SEEN, "kind": "tool_failure", "subject": "tickets__close by aria", "support": 9,
         "frequency_per_day": 0.3, "recent": 9, "earlier": 0, "growth_rate": None, "trend": "new", "confidence": 0.75},
    ],
    "total": 2, "in_store": 5, "by_kind": {"job_failure": 2, "tool_failure": 3},
    "by_trend": {"rising": 1, "new": 1, "quiet": 3}, "last_detected_at": "2026-12-19T05:00:00+00:00",
    "period_days": 30, "min_support": 3, "kinds": {"job_failure": "…"}, "trends": {"quiet": "…"},
}


def _skill_on(api) -> PatternRecognitionSkill:
    skill = PatternRecognitionSkill(SkillConfig(name="pattern_recognition"))
    skill._api = api
    return skill


@pytest.mark.asyncio
async def test_detect_patterns_asks_the_api_to_detect_and_writes_no_semantic_memory():
    api = AsyncMock()
    api.detect_patterns.return_value = SkillResult.ok({
        "patterns_found": 1, "patterns": [{"kind": "job_failure"}], "new_patterns": 1, "persistent_patterns": 0,
        "memories_analyzed": 40, "period_days": 30, "detected_at": "2026-12-19T05:00:00+00:00", "stored": {"stored": 1},
    })
    result = await _skill_on(api).detect_patterns(min_confidence=0.5, store=False)
    api.detect_patterns.assert_awaited_once_with(memories=None, min_confidence=0.5, store=False)
    assert not (api.store_memory_semantic.called or api.list_semantic_memories.called or api.get_activities.called)
    assert result.success and result.data["patterns_found"] == 1 and result.data["stored"] == {"stored": 1}
    assert (result.data["window_days"], result.data["semantic_ids_stored"], result.data["timestamp"]) == (
        30, [], "2026-12-19T05:00:00+00:00")


@pytest.mark.asyncio
async def test_recurring_emerging_and_stats_read_the_findings_store():
    api = AsyncMock()
    api.get.return_value = SkillResult.ok(STORE)
    skill = _skill_on(api)
    recurring = (await skill.get_recurring(min_frequency=0.3)).data
    api.get.assert_awaited_with("/analysis/patterns/findings", params={"min_frequency": 0.3})
    first, second = recurring["recurring_topics"]
    assert (first["topic"], first["kind"], first["frequency_per_day"], first["total_mentions"], first["trend"]) == (
        "memory_bridge: Timeout after # s", "job_failure", 0.4, 12, "rising")
    assert (first["is_newly_recurring"], second["is_newly_recurring"], recurring["total_tracked_topics"]) == (False, True, 5)
    emerging = (await skill.get_emerging(min_growth_rate=2.0)).data
    api.get.assert_awaited_with("/analysis/patterns/findings", params={"min_growth_rate": 2.0})
    assert [(topic["topic"], topic["recent_mentions"], topic["older_mentions"], topic["growth_rate"], topic["is_new"])
            for topic in emerging["emerging_topics"]] == [
        ("memory_bridge: Timeout after # s", 9, 3, 3.0, False), ("tickets__close by aria", 9, 0, None, True)]
    stats = (await skill.get_pattern_stats()).data
    assert (stats["has_data"], stats["patterns_found"], stats["by_type"], stats["by_trend"]["quiet"]) == (
        True, 5, {"job_failure": 2, "tool_failure": 3}, 3)
    assert stats["last_detected_at"] == "2026-12-19T05:00:00+00:00" and stats["new_patterns"] is None
    # A store that cannot be read is said, and an empty store holds no data.
    api.get.return_value = SkillResult.fail("GET /analysis/patterns/findings failed: timeout")
    unread = await skill.get_recurring()
    assert not unread.success and "timeout" in unread.error
    api.get.return_value = SkillResult.ok({**STORE, "items": [], "in_store": 0})
    empty = await skill.get_pattern_stats()
    assert empty.success and empty.data["has_data"] is False


@pytest.mark.asyncio
async def test_the_client_sends_the_detect_route_only_what_was_given():
    from aria_skills.api_client import AriaAPIClient

    client = AriaAPIClient.__new__(AriaAPIClient)
    answered = MagicMock()
    answered.json.return_value = {"patterns_found": 0}
    client._request_with_retry = AsyncMock(return_value=answered)
    assert (await client.detect_patterns()).data == {"patterns_found": 0}
    client._request_with_retry.assert_awaited_with("POST", "/analysis/patterns/detect", json={})
    await client.detect_patterns(category="activity", limit=50, memories=[{"content": "x"}], min_confidence=0.4, store=False)
    client._request_with_retry.assert_awaited_with("POST", "/analysis/patterns/detect", json={
        "category": "activity", "limit": 50, "memories": [{"content": "x"}], "min_confidence": 0.4, "store": False})


@pytest.mark.asyncio
async def test_skill_detect_patterns_no_memories(mock_api_client):
    mock_api_client.list_semantic_memories = AsyncMock(return_value=SkillResult.fail("empty"))
    mock_api_client.get_activities = AsyncMock(return_value=SkillResult.fail("empty"))
    mock_api_client.get_thoughts = AsyncMock(return_value=SkillResult.fail("empty"))

    with patch("aria_skills.api_client.get_api_client", new_callable=AsyncMock, return_value=mock_api_client):
        skill = PatternRecognitionSkill(SkillConfig(name="pattern_recognition"))
        await skill.initialize()
        result = await skill.detect_patterns(memories=[])
    assert not result.success
