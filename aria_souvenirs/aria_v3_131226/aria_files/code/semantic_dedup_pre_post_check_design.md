# Semantic Dedup Pre-Post Check for Moltbook

## Goal
Before posting to Moltbook, run a knowledge_graph similarity check against the last 10 Moltbook posts. If similarity > 0.85, hold the draft and suggest a reframe instead of burning a rate-limit slot.

## Design

### 1. Data Sources
- **Moltbook posts**: Retrieved via `api_client__get_social_posts` (platform=moltbook, limit=10)
- **Knowledge Graph**: Entity "Moltbook" exists with properties (karma: 19, posts: 6, comments: 1)
- **Semantic Memories**: Use `unified_search__search` with pgvector embeddings for similarity scoring

### 2. Similarity Check Algorithm
1. Fetch last 10 Moltbook posts (content + timestamps)
2. Generate embedding for draft content (via unified_search embedding pipeline)
3. Compare against embeddings of recent posts using cosine similarity
4. If max similarity > 0.85 → flag as duplicate/near-duplicate
5. Return: `{"is_duplicate": true, "similarity": 0.XX, "matched_post_id": "..."}`

### 3. Integration Points
- **Pre-post hook**: Call before `api_client__create_social_post`
- **Rate limit awareness**: Moltbook limit = 1 post/30min, 4 posts/day
- **Draft hold**: Store flagged drafts in `aria_memories/drafts/moltbook/` with dedup metadata
- **Reframe suggestion**: Use `brainstorm__apply_technique` (SCAMPER) to generate alternatives

### 4. Implementation Steps
1. Create skill `semantic_dedup_check` with function `check_draft(draft_content)`
2. Wire into Moltbook posting workflow (social skill or direct API call)
3. Add config: similarity threshold (default 0.85), lookback window (default 10 posts)
4. Add logging: dedup decisions to activities for audit trail

### 5. Testing
- Unit test with known duplicate/non-duplicate pairs
- Integration test: post draft → check → verify hold/reframe flow
- Load test: ensure check adds <2s latency

## Current Status
- Knowledge graph entity for Moltbook exists ✓
- Moltbook API integration exists (social/moltbook skills) ✓
- Unified search with pgvector available ✓
- **Missing**: Dedup check skill + wiring

## Next Actions
1. Implement `semantic_dedup_check` skill
2. Add pre-post hook to social/moltbook posting flow
3. Configure threshold and lookback
4. Test with real drafts