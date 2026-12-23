"""
Context Window Manager — Sliding window with importance-based eviction.

Builds an optimal message list within a token budget by:
1. Always including: system prompt, first user message (establishes identity)
2. Always including: the latest user message (the task of the turn) and the last N messages
3. Scoring middle messages by importance and keeping highest-scored within budget
4. Token counting via litellm.token_counter (model-aware)

The goal: maximize context quality within the token budget.
"""
import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from aria_engine.config import EngineConfig
from aria_engine.transcript import normalize_tool_transcript

logger = logging.getLogger("aria.engine.context")


# ── Importance scores by role ─────────────────────────────────────────────────
# Higher = more important to keep in context
IMPORTANCE_SCORES: dict[str, int] = {
    "system": 100,
    "tool": 80,
    "user": 60,
    "assistant": 40,
}

# Minimum number of recent messages to always include (tail)
MIN_RECENT_MESSAGES = 4

# Fallback tokens-per-message estimate when counting fails
FALLBACK_TOKENS_PER_MESSAGE = 150

# One tool result fills at most this part of what the model takes, counted at three characters a token.
TOOL_RESULT_SHARE = 1 / 8
CHARACTERS_OF_A_TOKEN = 3
# What stays of a tool result when a turn outgrows its model: of this turn, and of earlier ones.
SHORTEST_RESULT = 1500
SHORTEST_OLD_RESULT = 500

_LEFT_OUT = re.compile(r"\n\[… (\d+) characters of this result are left out here[^\]]*…\]\n")


def tool_result_cap(limit_tokens: int) -> int:
    """The characters of one tool result that go into a request to a model that takes ``limit_tokens``."""
    return max(SHORTEST_RESULT, int(limit_tokens * TOOL_RESULT_SHARE) * CHARACTERS_OF_A_TOKEN)


def shorten_result(text: str, limit: int) -> str:
    """The head and the tail of a tool result, and between them how much is missing and how to ask for less.

    The stored result is whole. A result that was shortened before says the sum.
    """
    if len(text) <= limit:
        return text
    before = 0
    if found := _LEFT_OUT.search(text):
        before = int(found.group(1))
        text = text[:found.start()] + text[found.end():]
    head, tail = limit * 2 // 3, limit // 4
    missing = before + len(text) - head - tail
    return (
        f"{text[:head]}\n[… {missing} characters of this result are left out here, it was too long for one request. "
        "To see them ask for less at a time: a filter, a smaller limit, the next page or a single item …]\n"
        f"{text[-tail:]}"
    )


def running_task(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The user message a request ends with: when a turn starts, that is its task."""
    return next((message for message in reversed(messages) if message.get("role") == "user"), None)


async def make_room(
    messages: list[dict[str, Any]],
    limit: int,
    count: Callable[[list[dict[str, Any]]], int],
    *,
    task: dict[str, Any] | None = None,
    summarize: Callable[[list[dict[str, Any]], int], Awaitable[list[dict[str, Any]]]] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Bring the messages of a running turn down to ``limit`` tokens, what costs least first.

    1. the largest tool results of this turn are shortened, then those of earlier turns;
    2. ``summarize`` puts the summary of the chat in the place of its older messages;
    3. the oldest exchanges before the task are left out, then the oldest tool rounds of this turn.

    The system messages, the task and the latest round always stay. The task is never shortened: when
    it does not fit even so, the answer is still over ``limit`` and the caller ends the turn.
    """
    current = list(messages)
    task = task or running_task(current)
    tokens = count(current)

    def place() -> int:
        return next((index for index, message in enumerate(current) if message is task), -1)

    for this_turn, shortest in ((True, SHORTEST_RESULT), (False, SHORTEST_OLD_RESULT)):
        start = place()
        results = [
            index for index, message in enumerate(current)
            if message.get("role") == "tool" and (index > start) is this_turn and isinstance(message.get("content"), str)
        ]
        longest = max((len(current[index]["content"]) for index in results), default=0)
        while tokens > limit and longest > shortest:
            longest = max(shortest, longest * 3 // 5)
            for index in results:
                if len(current[index]["content"]) > longest:
                    current[index] = {**current[index], "content": shorten_result(current[index]["content"], longest)}
            tokens = count(current)

    if tokens > limit and summarize is not None:
        current = await summarize(current, tokens)
        tokens = count(current)

    left_out = 0
    while tokens > limit:
        start = place()
        older = [index for index, message in enumerate(current[:max(start, 0)]) if message.get("role") != "system"]
        rounds = [index for index in range(start + 1, len(current)) if current[index].get("role") == "assistant"]
        if older:
            end = next((index for index in older[1:] if current[index].get("role") == "user"), start)
            gone = [index for index in older if index < end]
        elif len(rounds) > 1:
            gone = [index for index in range(rounds[0], rounds[1]) if current[index].get("role") in ("assistant", "tool")]
        else:
            break
        current = [message for index, message in enumerate(current) if index not in gone]
        left_out += len(gone)
        tokens = count(current)
    if left_out:
        logger.warning("%d messages were left out of a running turn to fit its model", left_out)

    current = normalize_tool_transcript(current)
    return current, count(current)


def tool_schema_tokens(gateway: Any, model: str | None, tools: list[dict[str, Any]] | None) -> int:
    """What the tool schemas sent with a request weigh, by the estimate the token guards use (S-172).

    The schemas travel in the ``tools`` parameter, outside the messages: they are counted as the
    JSON text they are.
    """
    if not tools:
        return 0
    return int(gateway.estimate_tokens_for_messages(
        model=model, messages=[{"role": "system", "content": json.dumps(tools)}],
    ))


@dataclass
class ScoredMessage:
    """A message with its importance score and token count."""
    index: int
    message: dict[str, Any]
    role: str
    tokens: int
    importance: int
    is_pinned: bool = False  # pinned = must include (system, first msg, recent)

    @property
    def priority(self) -> tuple[bool, int, int]:
        """Sort key: pinned first, then by importance, then by recency (index)."""
        return (self.is_pinned, self.importance, self.index)


class ContextManager:
    """
    Manages the conversation context window with token-aware eviction.

    Usage:
        ctx = ContextManager(config)

        # Build context from raw message list:
        messages = ctx.build_context(
            all_messages=full_history,
            max_tokens=8192,
            model="configured-model-id",
        )

        # Or build from DB session:
        messages = await ctx.build_context_from_session(
            db=db_session,
            session_id=session_id,
            system_prompt="You are Aria...",
            max_tokens=8192,
            model="configured-model-id",
        )
    """

    def __init__(self, config: EngineConfig):
        self.config = config

    def build_context(
        self,
        all_messages: list[dict[str, Any]],
        max_tokens: int = 8192,
        model: str = "",
        reserve_tokens: int = 1024,
    ) -> list[dict[str, Any]]:
        """
        Build an optimal message list within the token budget.

        Args:
            all_messages: Full conversation history (list of {role, content, ...}).
            max_tokens: Maximum tokens allowed for the context window.
            model: Model name for accurate token counting.
            reserve_tokens: Tokens reserved for the model's response.

        Returns:
            Filtered and ordered list of messages fitting within the budget.
        """
        if not all_messages:
            return []

        budget = max_tokens - reserve_tokens
        if budget <= 0:
            logger.warning("Token budget <= 0 after reserve. Returning system prompt and task only.")
            task = running_task(all_messages)
            return [m for m in all_messages if m.get("role") == "system"][:1] + ([task] if task else [])

        # ── Score and tokenize all messages ───────────────────────────────
        task = running_task(all_messages)
        scored: list[ScoredMessage] = []
        for i, msg in enumerate(all_messages):
            role = msg.get("role", "user")
            tokens = self._count_tokens(msg, model)
            importance = self._compute_importance(msg, i, len(all_messages))
            is_pinned = msg is task or self._is_pinned(msg, i, len(all_messages))

            scored.append(ScoredMessage(
                index=i,
                message=msg,
                role=role,
                tokens=tokens,
                importance=importance,
                is_pinned=is_pinned,
            ))

        # ── Phase 1: Always include pinned messages ───────────────────────
        pinned = [s for s in scored if s.is_pinned]
        unpinned = [s for s in scored if not s.is_pinned]

        pinned_tokens = sum(s.tokens for s in pinned)

        if pinned_tokens >= budget:
            # Even pinned messages exceed budget — the task whatever it weighs, then the
            # system messages, then the latest of the others that fit
            logger.warning(
                "Pinned messages (%d tokens) exceed budget (%d). Truncating.",
                pinned_tokens, budget,
            )
            pinned.sort(key=lambda s: (s.message is not task, s.role != "system", s.index if s.role == "system" else -s.index))
            result: list[ScoredMessage] = []
            used = 0
            for s in pinned:
                if s.message is task or used + s.tokens <= budget:
                    result.append(s)
                    used += s.tokens
            result.sort(key=lambda s: s.index)
            return [s.message for s in result]

        # ── Phase 2: Fill remaining budget with highest-importance unpinned ─
        remaining_budget = budget - pinned_tokens
        unpinned.sort(key=lambda s: (s.importance, s.index), reverse=True)

        selected_unpinned: list[ScoredMessage] = []
        used_unpinned = 0
        for s in unpinned:
            if used_unpinned + s.tokens <= remaining_budget:
                selected_unpinned.append(s)
                used_unpinned += s.tokens

        # ── Phase 3: Combine and sort by original order ───────────────────
        final = pinned + selected_unpinned
        final.sort(key=lambda s: s.index)

        total_tokens = sum(s.tokens for s in final)
        logger.debug(
            "Context: %d/%d messages, %d/%d tokens (budget=%d, reserve=%d)",
            len(final), len(all_messages), total_tokens, max_tokens,
            budget, reserve_tokens,
        )

        return [s.message for s in final]

    async def build_context_from_session(
        self,
        db,
        session_id,
        system_prompt: str | None = None,
        max_tokens: int = 8192,
        model: str = "",
        reserve_tokens: int = 1024,
        max_messages: int = 200,
    ) -> list[dict[str, Any]]:
        """
        Build context by loading messages from the database.

        Args:
            db: AsyncSession instance.
            session_id: UUID of the session.
            system_prompt: System prompt to prepend (if not already in DB).
            max_tokens: Token budget.
            model: Model for token counting.
            reserve_tokens: Tokens reserved for response.
            max_messages: Maximum messages to load from DB.

        Returns:
            Optimized message list.
        """
        from db.models import EngineChatMessage
        from sqlalchemy import select

        result = await db.execute(
            select(EngineChatMessage)
            .where(EngineChatMessage.session_id == session_id)
            .order_by(EngineChatMessage.created_at.asc())
            .limit(max_messages)
        )
        rows = result.scalars().all()

        all_messages: list[dict[str, Any]] = []

        # Prepend system prompt if provided
        if system_prompt:
            all_messages.append({"role": "system", "content": system_prompt})

        # Convert DB rows to message dicts
        for row in rows:
            msg: dict[str, Any] = {"role": row.role, "content": row.content}
            if row.tool_calls:
                msg["tool_calls"] = row.tool_calls
            if row.role == "tool" and row.tool_results:
                msg["tool_call_id"] = row.tool_results.get("tool_call_id", "")
            all_messages.append(msg)

        return self.build_context(
            all_messages=all_messages,
            max_tokens=max_tokens,
            model=model,
            reserve_tokens=reserve_tokens,
        )

    def _count_tokens(self, message: dict[str, Any], model: str) -> int:
        """
        Count tokens in a message using litellm's token counter.

        Falls back to a rough estimate if litellm fails.
        """
        try:
            from litellm import token_counter
            # litellm.token_counter expects a list of messages
            count = token_counter(model=model, messages=[message])
            return count
        except Exception:
            # Fallback: rough estimate (4 chars ≈ 1 token)
            content = message.get("content", "")
            if isinstance(content, str):
                return max(len(content) // 4, 1)
            return FALLBACK_TOKENS_PER_MESSAGE

    def _compute_importance(
        self, message: dict[str, Any], index: int, total: int
    ) -> int:
        """
        Compute importance score for a message.

        Factors:
        - Role-based base score (system=100, tool=80, user=60, assistant=40)
        - Boost for messages with tool_calls or tool results (+20)
        - Boost for longer messages that contain substantive content (+10)
        - Recency boost for messages in the last quarter (+15)
        """
        role = message.get("role", "user")
        score = IMPORTANCE_SCORES.get(role, 30)

        # Boost tool-related messages (they carry execution context)
        if message.get("tool_calls") or message.get("tool_call_id"):
            score += 20

        # Boost substantive messages (>200 chars)
        content = message.get("content", "")
        if isinstance(content, str) and len(content) > 200:
            score += 10

        # Recency boost: last quarter of conversation gets +15
        if total > 0 and index >= total * 0.75:
            score += 15

        return score

    def _is_pinned(self, message: dict[str, Any], index: int, total: int) -> bool:
        """
        Determine if a message must always be included.

        Pinned messages:
        - System prompt (role=system)
        - First user message (establishes identity/topic)
        - Last MIN_RECENT_MESSAGES messages (recent context)
        """
        role = message.get("role", "user")

        # System prompts are always pinned
        if role == "system":
            return True

        # First user message (establishes the conversation topic)
        if index == 0 or (index == 1 and role == "user"):
            return True

        # Last N messages are always pinned
        if total > 0 and index >= total - MIN_RECENT_MESSAGES:
            return True

        return False

    def estimate_tokens(
        self, messages: list[dict[str, Any]], model: str = ""
    ) -> int:
        """
        Estimate total tokens for a list of messages.

        Useful for checking whether a context fits before sending to LLM.
        """
        return sum(self._count_tokens(m, model) for m in messages)

    def get_window_stats(
        self, all_messages: list[dict[str, Any]], model: str = ""
    ) -> dict[str, Any]:
        """
        Get statistics about the context window.

        Returns:
            Dict with total_messages, total_tokens, role_breakdown, etc.
        """
        role_counts: dict[str, int] = {}
        role_tokens: dict[str, int] = {}
        total_tokens = 0

        for msg in all_messages:
            role = msg.get("role", "unknown")
            tokens = self._count_tokens(msg, model)
            total_tokens += tokens
            role_counts[role] = role_counts.get(role, 0) + 1
            role_tokens[role] = role_tokens.get(role, 0) + tokens

        return {
            "total_messages": len(all_messages),
            "total_tokens": total_tokens,
            "role_counts": role_counts,
            "role_tokens": role_tokens,
        }
