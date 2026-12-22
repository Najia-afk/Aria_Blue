# aria_skills/unified_search/__init__.py
"""
Unified Search — Full Production Implementation.

Merges five retrieval backends using Reciprocal Rank Fusion (RRF):
  1. semantic   — pgvector cosine similarity (embedding)
  2. graph      — skill graph: skills, tools and focus modes, by words
  3. knowledge  — the knowledge graph Aria writes, by words
  4. memory     — key-value memories, by words
  5. archive    — archived conversation messages, text match

RRF formula:  score(d) = SUM( weight_i / (k + rank_i(d)) )  for each backend
  k = 60 (standard smoothing constant)

Supports:
  - Weighted backend contributions
  - Category/source filters
  - Importance thresholds
  - Deduplication by exact content with source references

A backend that could not search is named in `not_searched` with the reason; an empty
list without that entry means it searched and found nothing.

All retrieval via api_client → FastAPI → PostgreSQL.
"""

import hashlib
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus, logged_method
from aria_skills.registry import SkillRegistry

# ═══════════════════════════════════════════════════════════════════
# Data Models
# ═══════════════════════════════════════════════════════════════════

@dataclass
class SearchResult:
    """Single search result with score and source info."""
    content: str
    score: float
    source: str           # "semantic", "graph", "memory"
    category: str = ""
    importance: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)
    original_id: str = ""
    source_references: list[dict[str, str]] = field(default_factory=list)
    source_items: list[dict[str, str]] = field(default_factory=list)

    @property
    def content_hash(self) -> str:
        return hashlib.md5(self.content.encode()).hexdigest()[:12]

    def to_dict(self) -> dict:
        answer = {
            "content": self.content,
            "score": round(self.score, 4),
            "source": self.source,
            "category": self.category,
            "importance": self.importance,
            "metadata": self.metadata,
            "id": self.original_id,
        }
        if self.source_references:
            answer["source_references"] = self.source_references
        if self.source_items:
            answer["source_items"] = self.source_items
        return answer


@dataclass
class MergedSearchResult:
    """Result after RRF merge of multiple backends."""
    results: list[SearchResult]
    total_results: int
    backends_used: list[str]
    query: str
    elapsed_ms: float = 0.0
    backend_counts: dict[str, int] = field(default_factory=dict)


# Backends in the order they are asked, each with its share in the merge (skill config: weight_<name>).
BACKEND_WEIGHTS = {"semantic": 1.0, "graph": 0.8, "knowledge": 0.8, "memory": 0.6, "archive": 0.7}
SOURCE_ITEM_TYPES = {"semantic": "semantic_memory", "memory": "kv_memory", "archive": "archived_conversation"}


# ═══════════════════════════════════════════════════════════════════
# Reciprocal Rank Fusion
# ═══════════════════════════════════════════════════════════════════

class RRFMerger:
    """
    Reciprocal Rank Fusion for combining ranked result lists.

    score(d) = SUM( weight_i / (k + rank_i(d)) ) for each backend i
    """

    def __init__(self, k: int = 60, weights: dict[str, float] | None = None):
        self.k = k
        self.weights = weights or dict(BACKEND_WEIGHTS)

    def merge(self, ranked_lists: dict[str, list[SearchResult]],
              limit: int = 20) -> list[SearchResult]:
        """
        Merge multiple ranked lists using RRF.

        Args:
            ranked_lists: {backend_name: [SearchResult sorted by relevance]}
            limit: Max results to return

        Returns:
            Merged and re-ranked results
        """
        score_map: dict[str, float] = {}
        result_map: dict[str, SearchResult] = {}
        source_map: dict[str, list[str]] = {}
        references: dict[str, list[dict[str, str]]] = {}
        source_items: dict[str, list[dict[str, str]]] = {}
        occurrences: dict[str, int] = {}

        for backend, results in ranked_lists.items():
            w = self.weights.get(backend, 0.5)
            for rank_idx, result in enumerate(results):
                h = result.content
                rrf_score = w / (self.k + rank_idx + 1)

                score_map[h] = score_map.get(h, 0.0) + rrf_score
                occurrences[h] = occurrences.get(h, 0) + 1

                if h not in result_map or result.score > result_map[h].score:
                    result_map[h] = result

                if h not in source_map:
                    source_map[h] = []
                if backend not in source_map[h]:
                    source_map[h].append(backend)

                if isinstance(result.original_id, str) and result.original_id.strip():
                    reference = {"source": backend, "id": result.original_id}
                    matches = references.setdefault(h, [])
                    if reference not in matches:
                        matches.append(reference)

                item_type = SOURCE_ITEM_TYPES.get(backend)
                if item_type:
                    matches = source_items.setdefault(h, [])
                    for item in result.source_items:
                        if item.get("type") == item_type and not any(
                            (old["type"], old["id"]) == (item["type"], item["id"]) for old in matches
                        ):
                            matches.append(item)

        # Build final results sorted by RRF score
        merged: list[SearchResult] = []
        for h, rrf_score in sorted(score_map.items(), key=lambda x: x[1], reverse=True):
            r = result_map[h]
            r.score = rrf_score
            r.source_references = references.get(h, []) if occurrences[h] > 1 else []
            r.source_items = source_items.get(h, [])
            sources = source_map.get(h, [r.source])
            if len(sources) > 1:
                r.metadata["sources"] = sources
                r.source = "+".join(sources)
            merged.append(r)

        return merged[:limit]


def _source_id(item: dict) -> str:
    value = item.get("id")
    if isinstance(value, str) or (isinstance(value, int) and not isinstance(value, bool)):
        return str(value)
    return ""


def _source_item_link(item: dict, item_type: str) -> dict[str, str] | None:
    """Make an item link only from a canonical UUID returned by the source."""
    source_id = item.get("id")
    if not isinstance(source_id, str):
        return None
    try:
        if str(UUID(source_id)) != source_id:
            return None
    except ValueError:
        return None
    return {
        "type": item_type,
        "id": source_id,
        "href": f"/memory-search?type={item_type}&id={source_id}",
    }


def _memory_source_items(item: dict, item_type: str) -> list[dict[str, str]]:
    reference = _source_item_link(item, item_type)
    if reference is None:
        return []
    content = item.get("content")
    if isinstance(content, str):
        reference["excerpt"] = content[:300]
    created_at = item.get("created_at")
    if isinstance(created_at, str) and created_at:
        reference["created_at"] = created_at
    return [reference]


def _archive_source_items(item: dict) -> list[dict[str, str]]:
    reference = _source_item_link(item, SOURCE_ITEM_TYPES["archive"])
    if reference is None:
        return []
    for source, target in (("content", "excerpt"), ("session_id", "session_id"),
                           ("role", "role"), ("created_at", "created_at")):
        value = item.get(source)
        if isinstance(value, str) and (value or source == "content"):
            reference[target] = value
    return [reference]


# ═══════════════════════════════════════════════════════════════════
# Search Backends
# ═══════════════════════════════════════════════════════════════════

class SearchBackend:
    """One retrieval backend behind api_client.

    `last_failure` says why the last search was not run and is None when it was run: an empty
    list with no failure means the backend searched and found nothing (S-164, S-160).
    """

    name = ""
    list_keys: tuple[str, ...] = ("results",)  # where the route's answer holds its rows

    def __init__(self, api_client):
        self._api = api_client
        self.last_failure: str | None = None

    async def _ask(self, query: str, limit: int, **filters) -> SkillResult:
        raise NotImplementedError

    def _result(self, item: dict) -> SearchResult:
        raise NotImplementedError

    def _rows(self, data: Any) -> list | None:
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return next((data[key] for key in self.list_keys if isinstance(data.get(key), list)), None)
        return None

    async def search(self, query: str, limit: int = 20, **filters) -> list[SearchResult]:
        self.last_failure = None
        try:
            answer = await self._ask(query, limit, **filters)
            if not answer.success:
                self.last_failure = answer.error or f"the {self.name} search failed"
                return []
            rows = self._rows(answer.data)
            if rows is None:
                self.last_failure = (
                    f"the {self.name} search answered without {' or '.join(self.list_keys)}: nothing could be read")
                return []
            return [self._result(item) for item in rows]
        except Exception as e:
            self.last_failure = f"the {self.name} search failed ({type(e).__name__})"
            return []


class SemanticBackend(SearchBackend):
    """Search via pgvector cosine similarity."""

    name = "semantic"
    list_keys = ("memories", "results", "items")  # GET /memories/search answers {"memories": [...], "query": ...}

    async def _ask(self, query, limit, category: str | None = None, min_importance: float = 0.0):
        return await self._api.search_memories_semantic(
            query=query, limit=limit, category=category, min_importance=min_importance)

    def _result(self, item):
        metadata = item.get("metadata", {})
        if item.get("superseded_by"):  # S-155: the mark of a superseded memory travels with the result
            metadata = {**(metadata or {}), "superseded_by": item["superseded_by"]}
        return SearchResult(
            content=item.get("content", ""),
            score=float(item.get("similarity", item.get("score", 0.5))),
            source="semantic",
            category=item.get("category", ""),
            importance=float(item.get("importance") or 0),
            metadata=metadata,
            original_id=_source_id(item),
            source_items=_memory_source_items(item, SOURCE_ITEM_TYPES["semantic"]),
        )


class GraphBackend(SearchBackend):
    """Search the skill graph (skills, tools, focus modes) by words."""

    name = "graph"
    list_keys = ("results", "entities")

    async def _ask(self, query, limit, entity_type: str | None = None):
        return await self._api.graph_search(query=query, limit=limit, entity_type=entity_type)

    def _result(self, item):
        name = item.get("name", item.get("label", ""))
        desc = item.get("description") or (item.get("properties") or {}).get("description", "")
        return SearchResult(
            content=f"{name}: {desc}" if desc else name,
            score=float(item.get("score", item.get("relevance", 0.5))),
            source=self.name,
            category=item.get("entity_type", item.get("type", "")),
            metadata={k: v for k, v in item.items() if k not in ("name", "description")},
            original_id=_source_id(item),
        )


class KnowledgeBackend(GraphBackend):
    """Search the knowledge graph Aria writes (people, concepts, topics) by words."""

    name = "knowledge"

    async def _ask(self, query, limit, entity_type: str | None = None):
        return await self._api.kg_search(query=query, limit=limit, entity_type=entity_type)


class MemoryBackend(SearchBackend):
    """Search key-value memories by words (GET /memory-search, key-value part)."""

    name = "memory"

    async def _ask(self, query, limit, category: str | None = None):
        return await self._api.search_memories_text(query=query, limit=limit, types="kv", category=category)

    def _result(self, item):
        # A key-value row answers as {"title": <key>, "content": <value>, "category", "relevance", ...}
        return SearchResult(
            content=f"{item.get('title', '')}: {item.get('content', '')}",
            score=float(item.get("relevance", 0.5)),
            source="memory",
            category=item.get("category") or "",
            metadata={"key": item.get("title", "")},
            original_id=_source_id(item),
            source_items=_memory_source_items(item, SOURCE_ITEM_TYPES["memory"]),
        )


class ArchiveBackend(SearchBackend):
    """Search archived conversation messages via text match."""

    name = "archive"
    list_keys = ("results", "messages")

    async def _ask(self, query, limit, role: str | None = None):
        return await self._api.search_archived_conversations(query=query, limit=limit, role=role)

    def _result(self, item):
        role_prefix = item.get("role", "")
        session_title = item.get("session_title", "")
        content = item.get("content", "")
        return SearchResult(
            content=f"[{role_prefix}] {session_title}: {content}" if session_title else content,
            score=0.6,
            source="archive",
            category=item.get("session_type", "chat"),
            importance=0.7 if role_prefix == "user" else 0.5,
            metadata={
                "session_id": item.get("session_id", ""),
                "session_title": session_title,
                "role": role_prefix,
            },
            original_id=_source_id(item),
            source_items=_archive_source_items(item),
        )


# ═══════════════════════════════════════════════════════════════════
# Skill Class
# ═══════════════════════════════════════════════════════════════════

@SkillRegistry.register
class UnifiedSearchSkill(BaseSkill):
    """
    Unified search across the semantic, graph, knowledge, memory and archive backends with RRF.

    Tools:
      search           — Full unified search with RRF merge
      semantic_search  — Search semantic memories only
      graph_search     — Search the knowledge graph Aria writes and the skill graph
      memory_search    — Search key-value memories by words
      archive_search   — Search archived conversations
    """

    def __init__(self, config: SkillConfig | None = None):
        super().__init__(config or SkillConfig(name="unified_search"))
        self._api = None
        self._semantic: SemanticBackend | None = None
        self._graph: GraphBackend | None = None
        self._knowledge: KnowledgeBackend | None = None
        self._memory: MemoryBackend | None = None
        self._archive: ArchiveBackend | None = None
        self._merger: RRFMerger | None = None
        self._search_count = 0

    @property
    def name(self) -> str:
        return "unified_search"

    async def initialize(self) -> bool:
        try:
            from aria_skills.api_client import get_api_client
            self._api = await get_api_client()
        except Exception as e:
            self.logger.error(f"API client required for unified search: {e}")
            self._status = SkillStatus.UNAVAILABLE
            return False

        self._semantic = SemanticBackend(self._api)
        self._graph = GraphBackend(self._api)
        self._knowledge = KnowledgeBackend(self._api)
        self._memory = MemoryBackend(self._api)
        self._archive = ArchiveBackend(self._api)

        weights = {
            name: float(self.config.config.get(f"weight_{name}", default))
            for name, default in BACKEND_WEIGHTS.items()
        }
        k = int(self.config.config.get("rrf_k", 60))
        self._merger = RRFMerger(k=k, weights=weights)

        self._status = SkillStatus.AVAILABLE
        self.logger.info("Unified search initialized (weights=%s, k=%d)", weights, k)
        return True

    async def health_check(self) -> SkillStatus:
        if self._api is None:
            self._status = SkillStatus.UNAVAILABLE
        return self._status

    @logged_method()
    async def search(self, query: str = "", limit: int = 20,
                     backends: list[str] | None = None,
                     category: str | None = None,
                     min_importance: float = 0.0, **kwargs) -> SkillResult:
        """
        Unified search across all backends with RRF merge.

        Args:
            query: Search query text
            limit: Max results to return
            backends: Which backends to use (default: all)
            category: Optional category filter
            min_importance: Minimum importance threshold
        """
        import time

        # Guard: ensure initialize() succeeded
        if self._merger is None:
            return SkillResult.fail(
                "unified_search not initialized — call initialize() first "
                "or check that api_client is reachable"
            )

        query = query or kwargs.get("query", "")
        if not query:
            return SkillResult.fail("No query provided")

        backends = backends or kwargs.get("backends") or list(BACKEND_WEIGHTS)
        if isinstance(backends, str):
            backends = [name.strip() for name in backends.split(",")]
        start = time.monotonic()

        ranked_lists: dict[str, list[SearchResult]] = {}
        backend_counts: dict[str, int] = {}
        not_searched: dict[str, str] = {}

        async def ask(name: str, backend: SearchBackend | None, **filters) -> None:
            if name not in backends:
                return
            if backend is None:
                not_searched[name] = f"the {name} backend is unavailable"
                return
            results = await backend.search(query, limit=limit, **filters)
            ranked_lists[name] = results
            backend_counts[name] = len(results)
            if backend.last_failure:
                not_searched[name] = backend.last_failure

        # Run backends (sequential to avoid overwhelming API)
        await ask("semantic", self._semantic, category=category, min_importance=min_importance)
        await ask("graph", self._graph)
        await ask("knowledge", self._knowledge)
        await ask("memory", self._memory, category=category)
        await ask("archive", self._archive)
        for name in backends:
            if name not in BACKEND_WEIGHTS:
                not_searched[name] = f"no such backend; the backends are {', '.join(BACKEND_WEIGHTS)}"

        # RRF merge
        merged = self._merger.merge(ranked_lists, limit=limit)
        elapsed = (time.monotonic() - start) * 1000

        self._search_count += 1

        return SkillResult.ok({
            "query": query,
            "results": [r.to_dict() for r in merged],
            "total_results": len(merged),
            "backends_used": list(ranked_lists.keys()),
            "backend_counts": backend_counts,
            **({"not_searched": not_searched} if not_searched else {}),
            "elapsed_ms": round(elapsed, 1),
            "search_number": self._search_count,
        })

    @logged_method()
    async def semantic_search(self, query: str = "", limit: int = 20,
                               category: str | None = None, **kwargs) -> SkillResult:
        """Search semantic memories only."""
        if self._semantic is None:
            return SkillResult.fail("unified_search not initialized — semantic backend unavailable")
        query = query or kwargs.get("query", "")
        if not query:
            return SkillResult.fail("No query provided")

        results = await self._semantic.search(query, limit=limit, category=category)
        if self._semantic.last_failure:
            return SkillResult.fail(self._semantic.last_failure)
        return SkillResult.ok({
            "query": query,
            "results": [r.to_dict() for r in results],
            "total_results": len(results),
            "backend": "semantic",
        })

    @logged_method()
    async def graph_search(self, query: str = "", limit: int = 20, **kwargs) -> SkillResult:
        """Search the knowledge graph Aria writes and the skill graph, by words."""
        if self._graph is None or self._knowledge is None or self._merger is None:
            return SkillResult.fail("unified_search not initialized — graph backend unavailable")
        query = query or kwargs.get("query", "")
        if not query:
            return SkillResult.fail("No query provided")

        ranked = {
            "knowledge": await self._knowledge.search(query, limit=limit),
            "graph": await self._graph.search(query, limit=limit),
        }
        not_searched = {b.name: b.last_failure for b in (self._knowledge, self._graph) if b.last_failure}
        if len(not_searched) == len(ranked):
            return SkillResult.fail("; ".join(not_searched.values()))
        results = self._merger.merge(ranked, limit=limit)
        return SkillResult.ok({
            "query": query,
            "results": [r.to_dict() for r in results],
            "total_results": len(results),
            "backend": "graph",
            "backend_counts": {name: len(found) for name, found in ranked.items()},
            **({"not_searched": not_searched} if not_searched else {}),
        })

    @logged_method()
    async def memory_search(self, query: str = "", limit: int = 20,
                             category: str | None = None, **kwargs) -> SkillResult:
        """Search traditional memories only."""
        if self._memory is None:
            return SkillResult.fail("unified_search not initialized — memory backend unavailable")
        query = query or kwargs.get("query", "")
        if not query:
            return SkillResult.fail("No query provided")

        results = await self._memory.search(query, limit=limit, category=category)
        if self._memory.last_failure:
            return SkillResult.fail(self._memory.last_failure)
        return SkillResult.ok({
            "query": query,
            "results": [r.to_dict() for r in results],
            "total_results": len(results),
            "backend": "memory",
        })

    @logged_method()
    async def archive_search(self, query: str = "", limit: int = 10,
                              role: str | None = None, **kwargs) -> SkillResult:
        """Search archived conversations by text content."""
        if self._archive is None:
            return SkillResult.fail("unified_search not initialized — archive backend unavailable")
        query = query or kwargs.get("query", "")
        if not query:
            return SkillResult.fail("No query provided")

        results = await self._archive.search(query, limit=limit, role=role)
        if self._archive.last_failure:
            return SkillResult.fail(self._archive.last_failure)
        return SkillResult.ok({
            "query": query,
            "results": [r.to_dict() for r in results],
            "total_results": len(results),
            "backend": "archive",
        })

    @logged_method()
    async def semantic_archive_search(self, query: str, limit: int = 10,
                                      role: str | None = None) -> SkillResult:
        """Search indexed past conversations by meaning using the local embedding model."""
        if self._api is None:
            return SkillResult.fail("unified_search not initialized — archive backend unavailable")
        if not query.strip():
            return SkillResult.fail("No query provided")
        return await self._api.search_archived_conversations_semantic(query=query, limit=limit, role=role)

    async def close(self) -> None:
        self._api = None
        self._semantic = None
        self._graph = None
        self._knowledge = None
        self._memory = None
        self._archive = None
        self._status = SkillStatus.UNAVAILABLE
