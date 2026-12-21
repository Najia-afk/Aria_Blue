# aria_skills/knowledge_graph.py
"""
Knowledge graph skill.

Manages entities and relationships in Aria's knowledge base.
Persists via REST API (TICKET-12: eliminate in-memory stubs).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from aria_skills.api_client import AriaAPIClient, get_api_client
from aria_skills.api_client.cache import cache_metadata, get_shared_cache
from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus
from aria_skills.registry import SkillRegistry


@SkillRegistry.register
class KnowledgeGraphSkill(BaseSkill):
    """
    Knowledge graph management.
    
    Stores entities and their relationships for reasoning.
    """
    
    def __init__(self, config: SkillConfig):
        super().__init__(config)
        # Read by the query fallbacks. Never written: a write the API did not confirm is not kept (S-284).
        self._entities: dict[str, dict] = {}
        self._relations: list[dict] = []
        self._api = None
        self._cache = get_shared_cache()
    
    @property
    def name(self) -> str:
        return "knowledge_graph"
    
    async def initialize(self) -> bool:
        """Initialize knowledge graph."""
        self._api = await get_api_client()
        self._status = SkillStatus.AVAILABLE
        self.logger.info("Knowledge graph initialized (API-backed, cache enabled)")
        return True
    
    async def close(self):
        """Cleanup (shared API client is managed by api_client module)."""
        self._api = None
    
    async def health_check(self) -> SkillStatus:
        """Check availability."""
        return self._status
    
    async def add_entity(
        self,
        name: str,
        entity_type: str,
        properties: dict | None = None,
    ) -> SkillResult:
        """Add an entity to the knowledge graph."""
        entity_id = f"{entity_type}:{name}".lower().replace(" ", "_")
        
        entity = {
            "id": entity_id,
            "name": name,
            "type": entity_type,
            "properties": properties or {},
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        
        what = f"Entity '{name}' ({entity_type})"
        try:
            result = await self._api.post("/knowledge-graph/entities", data=entity)
            if refused := AriaAPIClient._not_stored(what, result):
                return SkillResult.fail(refused)
            api_data = result.data
            saved = api_data if api_data else entity
            self._cache.invalidate(name)
            return SkillResult.ok(saved)
        except Exception as e:
            return SkillResult.fail(AriaAPIClient._not_stored(what, e))
    
    async def add_relation(
        self,
        from_entity: str,
        relation: str,
        to_entity: str,
        properties: dict | None = None,
    ) -> SkillResult:
        """Add a relationship between entities."""
        rel = {
            "from_entity": from_entity,
            "relation_type": relation,
            "to_entity": to_entity,
            "properties": properties or {},
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        
        what = f"Relation {from_entity} -[{relation}]-> {to_entity}"
        try:
            result = await self._api.post("/knowledge-graph/relations", data=rel)
            if refused := AriaAPIClient._not_stored(what, result):
                return SkillResult.fail(refused)
            api_data = result.data
            self._cache.invalidate(from_entity)
            self._cache.invalidate(to_entity)
            return SkillResult.ok(api_data if api_data else rel)
        except Exception as e:
            return SkillResult.fail(AriaAPIClient._not_stored(what, e))

    async def get_entities(
        self,
        type: str | None = None,
        entity_type: str | None = None,
        limit: int = 50,
        refresh: bool = False,
        **kwargs,
    ) -> SkillResult:
        """List/search multiple entities (alias for query()'s list mode).

        Agents sometimes call this plural form instead of the registered
        `get_entity`/`query` tools; kept as a real tool so that call doesn't
        hard-fail with 'Unknown tool'.
        """
        result = await self.query(entity_type=entity_type or type, refresh=refresh)
        if result.success and isinstance(result.data, dict):
            entities = result.data.get("entities", [])[:limit]
            result.data["entities"] = entities
            result.data["total_entities"] = len(entities)
        return result

    async def get_entity(
        self,
        query: str | None = None,
        type: str | None = None,
        entity_id: str | None = None,
        refresh: bool = False,
    ) -> SkillResult:
        """Search for and retrieve an entity by name/query, type, or ID."""
        lookup = entity_id or query
        if not lookup:
            return SkillResult.fail("Provide 'query' or 'entity_id'")

        # Check cache first
        if entity_id and not refresh:
            cached = self._cache.get_entity(entity_id, with_metadata=True)
            if cached is not None:
                metadata = cached.pop("_cache")
                return SkillResult.ok({"entity": cached, "relations": [], "_cached": True, "_cache": metadata})
        if query and type and not entity_id and not refresh:
            cached = self._cache.get_entity_by_name(query, type, with_metadata=True)
            if cached is not None:
                metadata = cached.pop("_cache")
                return SkillResult.ok({"entity": cached, "relations": [], "_cached": True, "_cache": metadata})

        try:
            generation = self._cache._entities.begin_refresh() if refresh else self._cache._entities.generation
            params: dict[str, Any] = {"limit": 500, "offset": 0}
            if type:
                params["type"] = type
            if entity_id:
                params["entity_id"] = entity_id
            while True:
                result = await self._api.get("/knowledge-graph/entities", params=dict(params))
                if not result:
                    raise Exception(result.error)
                data = result.data
                entities = data if isinstance(data, list) else data["entities"]
                matches = [e for e in entities if (
                    str(e.get("id", "")).lower() == lookup.lower() if entity_id
                    else lookup.lower() in e.get("name", "").lower()
                )]
                if matches:
                    entity = cache_metadata(matches[0], self._cache._entities.ttl_seconds, cached=False)
                    self._cache.put_entity(entity, expected_generation=generation, refresh=refresh)
                    metadata = entity.pop("_cache")
                    return SkillResult.ok({"entity": entity, "relations": [], "_cache": metadata})
                if entity_id or len(entities) < 500:
                    break
                params["offset"] += 500
            if refresh:
                self._cache._entities.finish_refresh(generation)
            return SkillResult.fail(f"Entity not found: {lookup}")
        except Exception as e:
            self.logger.warning("API get_entity unavailable: %s", e)
            return SkillResult.fail(f"Knowledge read unavailable: {e}")
    
    async def query(
        self,
        entity_name: str | None = None,
        depth: int = 1,
        entity_type: str | None = None,
        relation: str | None = None,
        refresh: bool = False,
    ) -> SkillResult:
        """Query the knowledge graph. Find entities related to a given entity.
        
        When entity_name + depth are given, performs a BFS traversal.
        When only entity_type/relation are given, lists matching entities.
        """
        # --- Check traversal cache ---
        if entity_name and not refresh:
            cached = self._cache.get_traversal(entity_name, depth, relation, entity_type,
                                               namespace="organic", direction="both",
                                               representation="skill", with_metadata=True)
            if cached is not None:
                cached["_cached"] = True
                return SkillResult.ok(cached)

        # --- Path A: Traverse from a named entity ---
        if entity_name:
            try:
                generation = self._cache._traversals.begin_refresh() if refresh else self._cache._traversals.generation
                params: dict[str, Any] = {
                    "start": entity_name,
                    "max_depth": depth,
                    "direction": "both",
                }
                if relation:
                    params["relation_type"] = relation
                if refresh:
                    params["refresh"] = True
                resp = await self._api.get("/knowledge-graph/kg-traverse", params=params)
                if not resp:
                    raise Exception(resp.error)
                data = resp.data
                # If traverse found the entity, return subgraph
                if not data.get("error"):
                    if not isinstance(data.get("nodes"), list) or not isinstance(data.get("edges"), list):
                        raise ValueError("Malformed traversal response")
                    entities = [e for e in data["nodes"] if not entity_type or e.get("type") == entity_type]
                    result_data = {
                        "entities": entities,
                        "relations": data["edges"],
                        "total_entities": len(entities),
                        "total_relations": len(data["edges"]),
                    }
                    if "_cache" in data:
                        result_data["_cache"] = data["_cache"]
                    result_data = cache_metadata(result_data, self._cache._traversals.ttl_seconds,
                                                 cached=data.get("_cache", {}).get("cached", False))
                    self._cache.put_traversal(entity_name, depth, result_data, relation, entity_type,
                                              namespace="organic", direction="both", representation="skill",
                                              expected_generation=generation, refresh=refresh)
                    return SkillResult.ok(result_data)
                # If entity not found via traverse, fall through to search
                if not str(data["error"]).startswith("Entity not found:"):
                    raise ValueError(data["error"])
                if refresh:
                    self._cache._traversals.finish_refresh(generation)
            except Exception as e:
                self.logger.warning(f"API kg-traverse failed: {e}")
                return SkillResult.fail(f"Knowledge traversal unavailable: {e}")

            # Fallback: search by name
            try:
                params = {"q": entity_name, "limit": 50}
                if entity_type:
                    params["entity_type"] = entity_type
                if refresh:
                    params["refresh"] = True
                resp = await self._api.get("/knowledge-graph/kg-search", params=params)
                if not resp:
                    raise Exception(resp.error)
                data = resp.data
                if data.get("error"):
                    raise ValueError(data["error"])
                entities = data["results"]
                result_data = {
                    "entities": entities,
                    "relations": [],
                    "total_entities": len(entities),
                    "total_relations": 0,
                    "_partial": True,
                    "_reason": "Traversal start not found; name search does not include relations.",
                }
                if "_cache" in data:
                    result_data["_cache"] = data["_cache"]
                return SkillResult.ok(result_data)
            except Exception as e:
                self.logger.warning(f"API kg-search failed: {e}")
                return SkillResult.fail(f"Knowledge search unavailable: {e}")

        # --- Path B: List entities by type/relation ---
        try:
            params = {"limit": 500, "offset": 0}
            if entity_type:
                params["type"] = entity_type
            if relation:
                params["relation_type"] = relation
            async def pages(path, key, page_params):
                items = []
                while True:
                    resp = await self._api.get(path, params=dict(page_params))
                    if not resp:
                        raise Exception(resp.error)
                    data = resp.data
                    batch = data if isinstance(data, list) else data[key]
                    items.extend(batch)
                    if len(batch) < 500:
                        return items
                    page_params["offset"] += 500
            entities = await pages("/knowledge-graph/entities", "entities", params)
            relations = await pages("/knowledge-graph/relations", "relations",
                                    {"limit": 500, "offset": 0, "relation_type": relation}) if relation else []
            return SkillResult.ok({
                "entities": entities,
                "relations": relations,
                "total_entities": len(entities),
                "total_relations": len(relations),
            })
        except Exception as e:
            self.logger.warning("API query unavailable: %s", e)
            return SkillResult.fail(f"Knowledge query unavailable: {e}")

    async def cache_stats(self) -> SkillResult:
        """Return KG cache hit/miss statistics."""
        return SkillResult.ok(self._cache.stats)
