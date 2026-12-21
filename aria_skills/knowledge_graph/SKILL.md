---
name: aria-knowledgegraph
description: Build and query Aria's knowledge graph. Store entities and relationships.
metadata: {"aria": {"emoji": "🕸️", "requires": {"env": ["DATABASE_URL"]}}}
---

# aria-knowledgegraph

Build and query Aria's knowledge graph. Store entities (people, places, concepts) and their relationships.

## Usage

```tool
knowledge_graph__<function>(<json_args>)
```

## Functions

Reads fail explicitly when the API is unavailable; an empty successful result
means the authoritative read completed. `query` and `get_entity` accept
`refresh: true` to bypass all caches for that read. `get_entity` accepts an
exact `entity_id` UUID; name searches page through the entity list.
Relation-only `query` returns matching edges and their endpoint entities
(an entity type filter applies to the entities). If a traversal start is not
found, name-search results are marked `_partial` because they include no edges.

Entity and traversal/search caches are process-local, bounded LRU caches, not a
replica. The entity/search cache holds at most 1,000 keys and the traversal cache
at most 500 keys per process. Defaults are 86,400 seconds for both, configurable centrally with
`KG_ENTITY_CACHE_TTL_SECONDS` and `KG_TRAVERSAL_CACHE_TTL_SECONDS`. Expiry is
checked on access and capacity evicts least-recently-used entries.
TTLs must be non-negative integers; zero disables that cache. Set them in each
process's environment. Compose forwards set values to `aria-api`, `aria-engine`,
and `aria-brain`; unset values use the Python defaults. Refresh clears the relevant process-local cache and
prevents older or overlapping fills from overwriting the refreshed value.
Local confirmed writes clear the process's graph caches, including intermediate-node
dependencies and aliases. Another process can retain an old answer until its
TTL expires or that process reads with `refresh: true`. Cached answers expose
`_cache` with `cached`, `source_time` (Unix seconds), `age_seconds`, and
`ttl_seconds`; age is measured from the authoritative read across cache layers.
An in-flight read can finish after a write but cannot repopulate the invalidated
local cache.

### add_entity
Create or update an entity in the knowledge graph.

```tool
knowledge_graph__add_entity({"name": "Najia", "entity_type": "person", "properties": {"role": "creator", "relationship": "guardian"}})
```

**Parameters:**
- `name` (required): Entity name
- `type` (required): Entity type (person, place, concept, event, etc.)
- `properties`: Optional JSON object with additional attributes

### add_relation
Create a relationship between two entities.

```tool
knowledge_graph__add_relation({"from_entity": "Najia", "to_entity": "Aria", "relation": "created", "properties": {"date": "2024"}})
```

**Relation types:**
- `created`, `owns`, `uses`
- `knows`, `works_with`, `friends_with`
- `located_in`, `part_of`, `belongs_to`
- `related_to`, `interested_in`, `learned_about`

### query_related
Find entities related to a given entity.

```tool
# (no registered tool "knowledge_graph__query_related" - callable names are in `tools` returned by skill_guide__read)
```

### search
Search entities by name, type, or properties.

```tool
# (no registered tool "knowledge_graph__search" - callable names are in `tools` returned by skill_guide__read)
```

## Database Schema

**knowledge_entities:**
| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| name | TEXT | Entity name |
| type | TEXT | Entity type |
| properties | JSONB | Additional data |
| created_at | TIMESTAMP | Creation time |
| updated_at | TIMESTAMP | Last update |

**knowledge_relations:**
| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| from_entity | UUID | Source entity |
| to_entity | UUID | Target entity |
| relation_type | TEXT | Relationship type |
| properties | JSONB | Relation metadata |

## Example: Building a Knowledge Graph

```tool
# Add people
knowledge_graph__add_entity({"name": "Najia", "entity_type": "person"})
knowledge_graph__add_entity({"name": "Aria", "entity_type": "ai_agent"})

# Add relationship
knowledge_graph__add_relation({"from_entity": "Najia", "to_entity": "Aria", "relation": "created"})

# Query
# (no registered tool "knowledge_graph__query_related" - callable names are in `tools` returned by skill_guide__read)
```

## Python Module

This skill wraps `/app/skills/aria_skills/knowledge_graph.py`
