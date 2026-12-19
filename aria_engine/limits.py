"""The engine's limits, written once (S-257).

One group, reached as ``EngineConfig.limits``. The modules keep their own constant names and
read the value here, so a limit that two modules need cannot drift. Nothing here is read from
the environment: which limits an operator may tune is not decided.
"""

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class EngineLimits:
    # Agents working at once, and how long a roundtable or a swarm waits for them (seconds)
    max_concurrent_agents: int = 5
    default_agent_timeout: int = 60
    roundtable_total_timeout: int = 300
    swarm_total_timeout: int = 600

    # One turn: tool calls, failures of one tool, failed delegations
    max_tool_iterations: int = 50
    max_per_tool_failures: int = 3
    max_delegation_failures: int = 4

    # The tool loop of a delegated task, below the caller's timeout
    delegate_max_iterations: int = 10
    delegate_max_seconds: int = 150

    # Context of a turn: user and assistant messages always kept, messages left whole at the tail
    # when the rest is compressed
    min_conversation_turns: int = 10
    tail_size: int = 20

    # Characters of one message
    max_message_length: int = 100_000

    # Memories recalled into a prompt, and their lowest similarity
    semantic_memory_limit: int = 5
    semantic_memory_min_similarity: float = 0.3

    # Caches of the API process (S-245): vectors kept, tool results kept for a replay of their id
    # and the characters those results may hold together
    embedding_cache_entries: int = 2000
    executed_cache_entries: int = 200
    executed_cache_chars: int = 8_000_000

    # Memory guard of the API process (S-245): share of the container's limit, how long above it
    # before a planned exit, and how often it looks (seconds)
    memory_guard_share: float = 0.85
    memory_guard_sustain_seconds: int = 600
    memory_guard_interval_seconds: int = 30

    # Agent scores: decay per day, score before any record, records kept per agent
    decay_factor: float = 0.95
    cold_start_score: float = 0.5
    max_records_per_agent: int = 200

    def dump(self) -> dict[str, Any]:
        return asdict(self)


LIMITS = EngineLimits()
