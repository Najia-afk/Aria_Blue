"""Which tool fits a request in everyday words: by meaning, with the embedding model the memories use.

What a tool is for stands in its skill (skill.json), and only there: this reads the descriptions of the tools an agent
holds. Their vectors are made once in the background and kept while the process runs. Until all of them are there, or when
the embedding model does not answer, there is no answer by meaning and the caller compares by words.
"""
from __future__ import annotations

import asyncio
import logging
import math
import time
from typing import Any

logger = logging.getLogger("aria.engine.tool_finder")

TEXT_CHARS = 600
AT_ONCE = 2  # the memories use the same model
TRY_AGAIN_SECONDS = 600.0
RANK_OFFSET = 10  # how much the first places count when two orders are joined
WORDS_WEIGHT = 0.5  # beside 1 for the meaning: names and exact words still help, everyday words rarely match them

_vectors: dict[str, list[float]] = {}  # by text: a changed description is read anew
_filling: asyncio.Task | None = None
_not_before = 0.0


def text_of(tool: dict[str, Any]) -> str:
    function = tool["function"]
    skill, _, name = function["name"].partition("__")
    return f"{skill.replace('_', ' ')}: {name.replace('_', ' ')}. {function.get('description') or ''}"[:TEXT_CHARS]


def warm(tools: list[dict[str, Any]]) -> bool:
    """Whether every tool has its vector. When not, they are made in the background, one run at a time."""
    global _filling
    missing = [text for text in map(text_of, tools) if text not in _vectors]
    if missing and (_filling is None or _filling.done()) and time.monotonic() >= _not_before:
        _filling = asyncio.create_task(_fill(missing), name="tool-vectors")
    return not missing


async def _fill(texts: list[str]) -> None:
    global _not_before
    from aria_engine.embeddings import embed_text

    gate = asyncio.Semaphore(AT_ONCE)

    async def one(text: str) -> None:
        async with gate:
            _vectors[text] = await embed_text(text, timeout=60, retries=1)

    try:
        async with asyncio.TaskGroup() as group:
            for text in texts:
                group.create_task(one(text))
        logger.info("Tools can be found by meaning: %d descriptions read", len(texts))
    except* Exception as failed:
        _not_before = time.monotonic() + TRY_AGAIN_SECONDS
        logger.warning("Tools are found by words for now: %s", failed.exceptions[0])


def _cosine(a: list[float], b: list[float]) -> float:
    size = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b, strict=True)) / size if size else 0.0


async def nearness(query: str, tools: dict[str, dict[str, Any]]) -> dict[str, float] | None:
    """How near each tool is to a request, 1 for the same meaning; None when meaning cannot be asked."""
    from aria_engine.embeddings import EmbeddingError, embed_text

    if not warm(list(tools.values())):
        return None
    try:
        asked = await embed_text(query, purpose="query")
    except (EmbeddingError, asyncio.TimeoutError) as exc:
        logger.info("A tool is searched by words: %s", exc)
        return None
    return {name: _cosine(asked, _vectors[text_of(tool)]) for name, tool in tools.items()}


async def ranked(query: str, tools: dict[str, dict[str, Any]], by_words: list[str]) -> list[str] | None:
    """Every tool, the best first, by meaning joined with the order ``by_words``; None when meaning cannot be asked."""
    near = await nearness(query, tools)
    if near is None:
        return None
    points = {name: 1 / (RANK_OFFSET + place) for place, name in enumerate(sorted(near, key=near.get, reverse=True))}
    for place, name in enumerate(by_words):
        points[name] += WORDS_WEIGHT / (RANK_OFFSET + place)
    return sorted(points, key=lambda name: (-points[name], name))
