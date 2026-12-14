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
