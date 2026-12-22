```skill
---
name: aria-unified-search
description: "🔎 RRF-merged search across semantic + graph + knowledge + memory + archive backends"
metadata: {"aria": {"emoji": "🔎"}}
---

# aria-unified-search

Unified search engine that queries semantic memories (pgvector cosine), the
skill graph and the knowledge graph (by words), key-value memories (by words)
and archived conversations (text match), then merges results via Reciprocal
Rank Fusion (RRF) with exact-content deduplication. A backend that could not
search is named in `not_searched` with the reason.

## Architecture

```
Query
    ↓ (one backend after the other)
    ├── SemanticBackend (pgvector cosine similarity via api_client)
    ├── GraphBackend (skill graph by words via api_client.graph_search)
    ├── KnowledgeBackend (knowledge graph by words via api_client.kg_search)
    ├── MemoryBackend (key-value memories by words via api_client.search_memories_text)
    └── ArchiveBackend (archived conversations via api_client.search_archived_conversations)
    ↓
RRFMerger (k=60)
    ├── semantic weight: 1.0
    ├── graph weight: 0.8
    ├── knowledge weight: 0.8
    ├── memory weight: 0.6
    └── archive weight: 0.7
    ↓
Exact-content deduplication, preserving returned source IDs
    ↓
Ranked results (SearchResult objects)
```

## RRF Formula

$$\text{score}(d) = \sum_{b \in \text{backends}} \frac{w_b}{k + \text{rank}_b(d)}$$

Where $k = 60$ (damping constant) and $w_b$ is the backend weight.

## Usage

```bash
# Unified search across all backends
unified_search__search({"query": "security best practices"})

# With filters
unified_search__search({"query": "AI safety", "limit": 10, "backends": ["semantic", "graph"], "min_importance": 0.5})

# Semantic-only search
unified_search__semantic_search({"query": "deployment pipeline"})

# Graph-only search
unified_search__graph_search({"query": "moltbook"})

# Memory-only search
unified_search__memory_search({"query": "user preferences"})

# Archived conversations by meaning: currently held (the endpoint returns 503).
# Use the archive text backend in unified_search__search instead.
```

## Functions

### search
Unified search across all backends with RRF merge. Returns deduplicated,
ranked results with backend attribution and timing info. When identical text
was returned more than once, `source_references` lists distinct available
`source`/`id` pairs in backend order. A missing ID is omitted, not invented.
These are source identifiers, not verified links, revisions or excerpt spans;
the existing `id`, `source`, `metadata` and score remain in the result.
For semantic, key-value and archive rows with a returned canonical UUID,
`source_items` contains the typed item ID, a Memory Search `href`, and any
available returned excerpt and timestamp; archive entries can also hold the
returned session ID and role. Distinct typed IDs remain listed when results
merge. Memory excerpts are the first 300 characters returned for the item;
archive excerpts are the prefix returned by archive search. An excerpt is not
necessarily the matching passage; no revision, exact offset or coverage is implied.
Opening the link uses the existing item route and checks the current reader's
access again, so a previously returned item may no longer be readable.

### semantic_search
Search semantic memories only via pgvector cosine similarity.
Supports category and importance filters.

### graph_search
Search the knowledge graph Aria writes and the skill graph, by words: an
entity matches when its name holds a word of the query, or its description
holds at least half of the words.

### memory_search
Search key-value memories only, by words, in keys and values.
Supports category filter.

### semantic_archive_search
Currently held: the archive semantic endpoint returns 503. Do not retry or
backfill around the hold. Use the archive text backend in `search` instead;
it remains subject to reader sensitivity filtering. Any future semantic
inference must use the approved API and LiteLLM accounting and privacy path.

## Dependencies
- `api_client` (all backend searches)
```
