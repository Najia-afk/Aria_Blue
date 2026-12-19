# aria_skills/pattern_recognition/__init__.py
"""
Pattern recognition: her tools over the findings store (package 15-P).

Detection reads tables (the tickets and their events, the runs of jobs, the tool calls, the
memories), so it runs in the API: POST /analysis/patterns/detect, reached through api_client.
What it finds is kept in aria_data.pattern_findings, one finding per kind and subject, and is no
semantic memory. The four tools keep their names and arguments: detect_patterns asks the API to
detect, get_recurring, get_emerging and get_pattern_stats read the store.

TopicExtractor names the subjects of memories; the API's subject detector uses it.
FrequencyTracker and PatternRecognizer count the topics of a list held in memory; no tool calls
them. Three detectors that found nothing are gone: active hours and days (they measured when the
seed job writes memories), sentiment drift (no memory carries a valence; sentiment has its own
store) and repeated questions (a memory is a record, not a question). What stood behind the last
is now counted from the tool calls: a search or read tool that answers no rows, as knowledge_gap.

All DB access via api_client → FastAPI → PostgreSQL.
"""

import hashlib
import json
import os
import re
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Any

from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus, logged_method
from aria_skills.registry import SkillRegistry


# ═══════════════════════════════════════════════════════════════════
# Data Models
# ═══════════════════════════════════════════════════════════════════

# Memories that are no observations: a finding of the detection before the findings store, a reference example.
DERIVED_CATEGORIES = frozenset({"pattern_detection", "sentiment_reference"})


class PatternType(Enum):
    TOPIC_RECURRENCE = "topic_recurrence"
    TEMPORAL_PATTERN = "temporal_pattern"
    SENTIMENT_DRIFT = "sentiment_drift"
    INTEREST_EMERGENCE = "interest_emergence"
    KNOWLEDGE_GAP = "knowledge_gap"
    BEHAVIOR_CYCLE = "behavior_cycle"


@dataclass
class Pattern:
    """Single detected pattern."""
    type: PatternType
    subject: str
    confidence: float
    evidence: list[Any] = field(default_factory=list)
    first_seen: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_seen: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    frequency_per_day: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["type"] = self.type.value
        d["first_seen"] = self.first_seen.isoformat()
        d["last_seen"] = self.last_seen.isoformat()
        return d


@dataclass
class TopicMention:
    """A topic mention extracted from a memory entry."""
    topic: str
    timestamp: datetime
    memory_id: str
    sentiment: float | None = None
    category: str = "general"


@dataclass
class MemoryItem:
    """Lightweight memory representation for pattern analysis."""
    id: str
    content: str
    category: str
    timestamp: datetime
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "MemoryItem":
        ts = d.get("timestamp") or d.get("created_at") or datetime.now(timezone.utc).isoformat()
        if isinstance(ts, str):
            ts = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return cls(
            id=str(d.get("id", "")),
            content=d.get("content", ""),
            category=d.get("category", "general"),
            timestamp=ts,
            metadata=d.get("metadata", {}),
        )


@dataclass
class PatternDetectionResult:
    """Result of a pattern detection run."""
    patterns_found: list[Pattern]
    total_memories_analyzed: int
    analysis_window_days: int
    new_patterns: int
    persistent_patterns: int
    metadata: dict[str, Any] = field(default_factory=dict)


# ═══════════════════════════════════════════════════════════════════
# Topic Extraction
# ═══════════════════════════════════════════════════════════════════

class TopicExtractor:
    """Extract topics from memory content using keywords, entities, categories."""

    TOPIC_KEYWORDS: dict[str, list[str]] = {
        "quantum_mechanics": ["quantum", "photon", "entanglement", "qubit", "superposition"],
        "coding": ["code", "python", "function", "class", "debug", "api", "javascript", "typescript"],
        "memory_system": ["memory", "compress", "embedding", "pattern", "recall", "vector"],
        "security": ["security", "vulnerability", "auth", "encrypt", "password", "firewall"],
        "goals": ["goal", "task", "complete", "progress", "milestone", "sprint"],
        "social": ["moltbook", "post", "comment", "telegram", "message", "community"],
        "infrastructure": ["docker", "kubernetes", "deploy", "server", "container", "ci"],
        "ai_ml": ["model", "training", "inference", "llm", "neural", "gpt", "transformer"],
        "data": ["database", "postgres", "sql", "migration", "schema", "table"],
    }

    CATEGORY_MAP: dict[str, str] = {
        "user_command": "interaction", "goal": "goals", "decision": "decision_making",
        "error": "errors", "reflection": "reflection", "social": "social",
        "context": "context", "system": "system", "technical": "coding",
        "security": "security", "sentiment": "sentiment",
    }

    ENTITY_RE = re.compile(r"\b[A-Z][a-zA-Z]+(?:[ -][A-Z][a-zA-Z]+)*\b")
    TECH_RE = re.compile(
        r"\b(?:API|LLM|AI|ML|DB|SQL|HTTP|HTTPS|JSON|XML|Docker|Kubernetes|PostgreSQL|Redis|FastAPI)\b",
        re.IGNORECASE,
    )
    FILTER_ENTITIES = frozenset({
        "The", "This", "That", "When", "What", "Where", "Who", "How", "But",
        "And", "For", "Not", "All", "Any", "Its", "Has", "Was", "Are", "Can",
    })

    # Noise topics to skip — generic programming/system terms that inflate counts
    NOISE_TOPICS = frozenset({
        "args", "kwargs", "self", "none", "true", "false", "return", "result",
        "function", "method", "class", "type", "value", "key", "name", "item",
        "action", "next", "pattern", "status", "error", "success", "message",
        "source", "details", "content", "data", "info", "log", "event",
        "config", "params", "options", "default", "string", "list", "dict",
        "created", "updated", "deleted", "db", "connect", "test", "run",
        "file", "path", "url", "http", "request", "response", "output",
        "input", "check", "set", "get", "post", "init", "start", "stop",
    })

    @staticmethod
    def _left_out(topic: str, leave_out: frozenset) -> bool:
        """Whether every part of a topic is a word to leave out, in the plural or not."""
        return all(part in leave_out or part.rstrip("s") in leave_out for part in topic.split("_"))

    def extract(self, memories: list[MemoryItem], leave_out: frozenset = frozenset()) -> list[TopicMention]:
        """The topics the memories name. ``leave_out``: words that are no topic and match no topic (15-P)."""
        mentions: list[TopicMention] = []
        for mem in memories:
            memory_id = mem.id or hashlib.sha256(mem.content.encode("utf-8")).hexdigest()
            # 1. Category-based
            cat_topic = self.CATEGORY_MAP.get(mem.category)
            if cat_topic:
                mentions.append(TopicMention(
                    topic=cat_topic, timestamp=mem.timestamp,
                    memory_id=memory_id, category=mem.category))

            # 2. Keyword-based
            lower = mem.content.lower()
            for topic, kws in self.TOPIC_KEYWORDS.items():
                if any(kw in lower for kw in kws if kw not in leave_out):
                    mentions.append(TopicMention(
                        topic=topic, timestamp=mem.timestamp,
                        memory_id=memory_id, category=mem.category))

            # 3. Entity extraction
            for match in self.ENTITY_RE.finditer(mem.content):
                entity = match.group()
                if len(entity) > 3 and entity not in self.FILTER_ENTITIES:
                    mentions.append(TopicMention(
                        topic=entity.lower().replace(" ", "_"),
                        timestamp=mem.timestamp, memory_id=memory_id, category=mem.category))

            for tech in self.TECH_RE.findall(mem.content):
                mentions.append(TopicMention(
                    topic=tech.lower(), timestamp=mem.timestamp,
                    memory_id=memory_id, category=mem.category))

        # Filter out noise topics
        mentions = [m for m in mentions if m.topic not in self.NOISE_TOPICS]
        if leave_out:
            mentions = [m for m in mentions if m.topic not in leave_out and not self._left_out(m.topic, leave_out)]
        return mentions


# ═══════════════════════════════════════════════════════════════════
# Frequency Tracker
# ═══════════════════════════════════════════════════════════════════

class FrequencyTracker:
    """Track topic frequencies over sliding time windows."""

    def __init__(self, window_days: int = 30):
        self.window_days = window_days
        self.topic_history: dict[str, list[TopicMention]] = defaultdict(list)

    def add_mentions(self, mentions: list[TopicMention]) -> None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=self.window_days)
        for topic in list(self.topic_history):
            retained = [mention for mention in self.topic_history[topic] if mention.timestamp >= cutoff]
            if retained:
                self.topic_history[topic] = retained
            else:
                del self.topic_history[topic]
        seen = {(mention.topic, mention.memory_id) for history in self.topic_history.values() for mention in history}
        for mention in mentions:
            identity = (mention.topic, mention.memory_id)
            if mention.timestamp >= cutoff and identity not in seen:
                self.topic_history[mention.topic].append(mention)
                seen.add(identity)

    def get_frequency(self, topic: str, window_days: int | None = None) -> float:
        window = window_days or self.window_days
        cutoff = datetime.now(timezone.utc) - timedelta(days=window)
        recent = [m for m in self.topic_history.get(topic, []) if m.timestamp >= cutoff]
        return len(recent) / max(window, 1)

    def find_recurring(self, topics: list[str], min_frequency: float = 0.3,
                       min_mentions: int = 5) -> list[dict[str, Any]]:
        recurring: list[dict[str, Any]] = []
        for topic in set(topics):
            freq = self.get_frequency(topic)
            total = len(self.topic_history.get(topic, []))
            if freq >= min_frequency or total >= min_mentions:
                recent_freq = self.get_frequency(topic, window_days=3)
                recurring.append({
                    "topic": topic,
                    "frequency_per_day": round(freq, 3),
                    "total_mentions": total,
                    "is_newly_recurring": recent_freq > freq * 1.5 if freq > 0 else False,
                })
        recurring.sort(key=lambda x: x["frequency_per_day"], reverse=True)
        return recurring

    def find_emerging(self, min_growth_rate: float = 2.0,
                      min_recent_mentions: int = 3) -> list[dict[str, Any]]:
        emerging: list[dict[str, Any]] = []
        for topic, mentions in self.topic_history.items():
            if len(mentions) < min_recent_mentions:
                continue
            cutoff = datetime.now(timezone.utc) - timedelta(days=3)
            recent = [m for m in mentions if m.timestamp >= cutoff]
            older = [m for m in mentions if m.timestamp < cutoff]

            if not older:
                if len(recent) >= min_recent_mentions:
                    emerging.append({
                        "topic": topic, "recent_mentions": len(recent),
                        "growth_rate": 999.0, "is_new": True})
                continue

            recent_freq = len(recent) / 3
            span = max(1, (datetime.now(timezone.utc) - mentions[0].timestamp).days)
            older_freq = len(older) / span

            if recent_freq >= older_freq * min_growth_rate:
                emerging.append({
                    "topic": topic, "recent_mentions": len(recent),
                    "older_mentions": len(older),
                    "recent_freq_per_day": round(recent_freq, 3),
                    "older_freq_per_day": round(older_freq, 3),
                    "growth_rate": round(recent_freq / older_freq, 2) if older_freq > 0 else float("inf"),
                })
        emerging.sort(key=lambda x: x.get("growth_rate", 0), reverse=True)
        return emerging


# ═══════════════════════════════════════════════════════════════════
# Pattern Recognizer Engine
# ═══════════════════════════════════════════════════════════════════

class PatternRecognizer:
    """
    Main pattern recognition engine.

    1. Extract topics → 2. Track frequencies → 3. Detect patterns
    4. Optional LLM augmentation → 5. Deduplicate & rank
    """

    def __init__(self, window_days: int = 30):
        self.window_days = window_days
        self.topic_extractor = TopicExtractor()
        self.frequency_tracker = FrequencyTracker(window_days)
        self.pattern_history: list[Pattern] = []

    async def analyze(self, memories: list[MemoryItem],
                      min_confidence: float = 0.3) -> PatternDetectionResult:
        memories = [memory for memory in memories
                if memory.category not in DERIVED_CATEGORIES
                and not memory.metadata.get("is_reference")]
        if len(memories) < 10:
            return PatternDetectionResult(
                patterns_found=[], total_memories_analyzed=len(memories),
                analysis_window_days=self.window_days, new_patterns=0, persistent_patterns=0)

        # 1. Extract topics
        mentions = self.topic_extractor.extract(memories)
        self.frequency_tracker.add_mentions(mentions)

        patterns: list[Pattern] = []

        # 2. Topic recurrence
        recurring = self.frequency_tracker.find_recurring([m.topic for m in mentions])
        for rec in recurring:
            if rec["frequency_per_day"] >= 0.1:
                patterns.append(Pattern(
                    type=PatternType.TOPIC_RECURRENCE, subject=rec["topic"],
                    confidence=min(1.0, rec["frequency_per_day"] * 3),
                    evidence=[f"Frequency: {rec['frequency_per_day']}/day, total: {rec['total_mentions']}"],
                    first_seen=datetime.now(timezone.utc) - timedelta(days=self.window_days),
                    frequency_per_day=rec["frequency_per_day"],
                ))

        # 3. Interest emergence
        for em in self.frequency_tracker.find_emerging():
            patterns.append(Pattern(
                type=PatternType.INTEREST_EMERGENCE, subject=em["topic"],
                confidence=0.8 if em.get("is_new") else 0.6,
                evidence=["New topic" if em.get("is_new") else f"Growth rate: {em.get('growth_rate', 1):.1f}x"],
                frequency_per_day=em.get("recent_freq_per_day", 0),
            ))

        # Filter, deduplicate, track
        patterns = [p for p in patterns if p.confidence >= min_confidence]
        unique = self._deduplicate(patterns)

        new_count = sum(
            1 for p in unique
            if not any(h.type == p.type and h.subject == p.subject for h in self.pattern_history)
        )
        persistent_count = len(unique) - new_count
        self.pattern_history.extend(unique)

        return PatternDetectionResult(
            patterns_found=unique, total_memories_analyzed=len(memories),
            analysis_window_days=self.window_days,
            new_patterns=new_count, persistent_patterns=persistent_count,
        )

    def _deduplicate(self, patterns: list[Pattern]) -> list[Pattern]:
        seen: set = set()
        unique: list[Pattern] = []
        for p in patterns:
            key = (p.type, p.subject)
            if key not in seen:
                seen.add(key)
                unique.append(p)
        unique.sort(key=lambda p: p.confidence, reverse=True)
        return unique


# ═══════════════════════════════════════════════════════════════════
# Skill Class
# ═══════════════════════════════════════════════════════════════════

@SkillRegistry.register
class PatternRecognitionSkill(BaseSkill):
    """
    What recurs in what happened, read from the findings store.

    Tools:
      detect_patterns   — Have the API detect, and keep what it finds in the store
      get_recurring     — The findings that recur at least so often a day
      get_emerging      — The findings that are new or growing
      get_pattern_stats — What the store holds, by kind and by trend
    """

    def __init__(self, config: SkillConfig | None = None):
        super().__init__(config or SkillConfig(name="pattern_recognition"))
        self._api = None
        self._recognizer: PatternRecognizer | None = None
        self._last_result: dict | None = None  # the answer of the last detection this process asked for

    @property
    def name(self) -> str:
        return "pattern_recognition"

    async def initialize(self) -> bool:
        try:
            from aria_skills.api_client import get_api_client
            self._api = await get_api_client()
        except Exception as e:
            self.logger.warning(f"API client not available: {e}")

        window = int(self.config.config.get("window_days", 30))
        self._recognizer = PatternRecognizer(window_days=window)

        self._status = SkillStatus.AVAILABLE
        self.logger.info("Pattern recognition initialized (window=%d days, api=%s)",
                         window, self._api is not None)
        return True

    async def health_check(self) -> SkillStatus:
        if self._recognizer is None:
            self._status = SkillStatus.UNAVAILABLE
        return self._status

    @staticmethod
    def _answer(result) -> tuple[dict | None, str]:
        """The object an API call answered, or None and why."""
        data = getattr(result, "data", None)
        if getattr(result, "success", False) is True and isinstance(data, dict):
            return data, ""
        error = getattr(result, "error", None)
        return None, error if isinstance(error, str) and error else "the API answered no object"

    async def _findings(self, **filters) -> tuple[dict | None, str]:
        """The findings store as the API lists it, or None and why it could not be read."""
        if not self._api:
            return None, "the API client is not available"
        try:
            result = await self._api.get(
                "/analysis/patterns/findings", params={k: v for k, v in filters.items() if v is not None})
        except Exception as e:
            return None, str(e)
        return self._answer(result)

    @logged_method()
    async def detect_patterns(self, memories: list[dict[str, Any]] | None = None,
                               min_confidence: float = 0.3,
                               store: bool = True, **kwargs) -> SkillResult:
        """Have the API find what recurs in what happened, and keep it in the findings store.

        ``memories``: read these for the subject detector instead of the stored memories; subjects
        found in a given list are answered and not kept.
        """
        if not self._api:
            return SkillResult.fail("Pattern detection runs in the API and the API client is not available")
        try:
            result = await self._api.detect_patterns(
                memories=memories or None, min_confidence=min_confidence, store=store)
        except Exception as e:
            return SkillResult.fail(f"Pattern detection failed: {e}")
        data, why = self._answer(result)
        if data is None:
            return SkillResult.fail(f"Pattern detection failed: {why}")
        self._last_result = data
        return SkillResult.ok({
            **data,
            "window_days": data.get("period_days"),
            "semantic_ids_stored": [],  # a finding is no semantic memory any more: the store is in "stored"
            "timestamp": data.get("detected_at"),
        })

    @logged_method()
    async def get_recurring(self, min_frequency: float = 0.3, **kwargs) -> SkillResult:
        """The findings of the store that recur at least ``min_frequency`` times a day, the most frequent first."""
        data, why = await self._findings(min_frequency=min_frequency)
        if data is None:
            return SkillResult.fail(f"The findings store could not be read: {why}")
        return SkillResult.ok({
            "recurring_topics": [{
                "topic": item["subject"], "kind": item["kind"],
                "frequency_per_day": item["frequency_per_day"], "total_mentions": item["support"],
                "period_days": item["period_days"], "is_newly_recurring": item["earlier"] == 0,
                "trend": item["trend"], "confidence": item["confidence"], "evidence": item["evidence"],
                "first_seen": item["first_seen"], "last_seen": item["last_seen"],
            } for item in data.get("items", [])],
            "total_tracked_topics": data.get("in_store"),
            "min_frequency": min_frequency,
            "last_detected_at": data.get("last_detected_at"),
            "kinds": data.get("kinds"), "trends": data.get("trends"),
        })

    @logged_method()
    async def get_emerging(self, min_growth_rate: float = 2.0, **kwargs) -> SkillResult:
        """The findings whose later half of the period holds ``min_growth_rate`` times the earlier half, and the new ones."""
        data, why = await self._findings(min_growth_rate=min_growth_rate)
        if data is None:
            return SkillResult.fail(f"The findings store could not be read: {why}")
        return SkillResult.ok({
            "emerging_topics": [{
                "topic": item["subject"], "kind": item["kind"],
                "recent_mentions": item["recent"], "older_mentions": item["earlier"],
                "growth_rate": item["growth_rate"], "is_new": item["earlier"] == 0,
                "trend": item["trend"], "period_days": item["period_days"], "evidence": item["evidence"],
                "first_seen": item["first_seen"], "last_seen": item["last_seen"],
            } for item in data.get("items", [])],
            "min_growth_rate": min_growth_rate,
            "last_detected_at": data.get("last_detected_at"),
            "kinds": data.get("kinds"), "trends": data.get("trends"),
        })

    @logged_method()
    async def get_pattern_stats(self, **kwargs) -> SkillResult:
        """What the findings store holds, by kind and by trend, and when detection last ran."""
        data, why = await self._findings(limit=1)
        if data is None:
            return SkillResult.ok({"has_data": False, "message": f"The findings store could not be read: {why}."})
        if not data.get("in_store"):
            return SkillResult.ok({"has_data": False, "last_detected_at": data.get("last_detected_at"),
                                   "message": "The findings store is empty: no detection has kept a finding yet."})
        last = self._last_result or {}
        return SkillResult.ok({
            "has_data": True,
            "patterns_found": data["in_store"],
            "by_type": data.get("by_kind"), "by_trend": data.get("by_trend"),
            "window_days": data.get("period_days"), "min_support": data.get("min_support"),
            "last_detected_at": data.get("last_detected_at"),
            "history_size": data["in_store"],
            # Of the last detection this process asked for; None when it asked for none since its start.
            "new_patterns": last.get("new_patterns"), "persistent_patterns": last.get("persistent_patterns"),
            "memories_analyzed": last.get("memories_analyzed"),
            "kinds": data.get("kinds"), "trends": data.get("trends"),
        })

    async def close(self) -> None:
        self._api = None
        self._recognizer = None
        self._status = SkillStatus.UNAVAILABLE
