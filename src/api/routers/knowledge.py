"""
Knowledge graph endpoints — entities, relations, traversal, search, query logging.
"""

import asyncio
import logging
import uuid
from collections import deque
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from db.models import KnowledgeEntity, KnowledgeRelation, KnowledgeQueryLog, SkillGraphEntity, SkillGraphRelation
from deps import get_db, names_a_turn, refuse_test_write
from word_search import search_words, word_match
from aria_skills.api_client.cache import cache_metadata, get_shared_cache, query_key

router = APIRouter(tags=["Knowledge Graph"])
logger = logging.getLogger("aria.api.knowledge")


# ── Pydantic schemas for input validation ─────────────────────────────────────

class EntityCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=500)
    type: str = Field(..., min_length=1, max_length=100)
    properties: dict = Field(default_factory=dict)

class RelationCreate(BaseModel):
    from_entity: str = Field(..., min_length=1, max_length=500)
    to_entity: str = Field(..., min_length=1, max_length=500)
    relation_type: str = Field(..., min_length=1, max_length=100)
    properties: dict = Field(default_factory=dict)


async def _resolve_entity_id(db: AsyncSession, ref: str) -> uuid.UUID:
    """Resolve an entity reference (UUID string or name) to its database UUID.

    Resolution order:
      1. Valid UUID that exists in DB → return it
      2. Exact name match → return id
      3. Case-insensitive name match → return id
      4. A name listed in an entity's ``aliases`` → return id
      5. Auto-create entity (infer type from 'type:name' format or default to 'concept')
    """
    # 1. Try as UUID
    try:
        entity_uuid = uuid.UUID(ref)
        result = await db.execute(
            select(KnowledgeEntity.id).where(KnowledgeEntity.id == entity_uuid)
        )
        if result.scalar_one_or_none() is not None:
            return entity_uuid
    except ValueError:
        pass

    # 2. Exact name match
    result = await db.execute(
        select(KnowledgeEntity.id).where(KnowledgeEntity.name == ref).limit(1)
    )
    eid = result.scalar_one_or_none()
    if eid is not None:
        return eid

    # 3. Case-insensitive name match
    result = await db.execute(
        select(KnowledgeEntity.id).where(
            func.lower(KnowledgeEntity.name) == ref.lower()
        ).limit(1)
    )
    eid = result.scalar_one_or_none()
    if eid is not None:
        return eid

    # 4. Another name of a node ("aria-api-client" is the skill api_client)
    result = await db.execute(
        select(KnowledgeEntity.id).where(KnowledgeEntity.properties["aliases"].contains([ref.lower()]))
        .order_by(KnowledgeEntity.created_at).limit(1)
    )
    eid = result.scalar_one_or_none()
    if eid is not None:
        return eid

    # 5. Auto-create: infer type from "type:name" format, else "concept"
    if ":" in ref and len(ref.split(":", 1)[0]) < 30:
        parts = ref.split(":", 1)
        entity_type = parts[0].strip()
        entity_name = parts[1].strip().replace("_", " ").title()
    else:
        entity_type = "concept"
        entity_name = ref

    new_id = uuid.uuid4()
    entity = KnowledgeEntity(
        id=new_id,
        name=entity_name,
        type=entity_type,
        properties={"auto_created": True, "original_ref": ref},
    )
    db.add(entity)
    try:
        await db.flush()
    except Exception as e:
        logger.warning("Knowledge entity creation failed: %s", e)
        await db.rollback()
        raise HTTPException(
            status_code=404,
            detail=f"Entity not found and could not be auto-created: '{ref}'",
        )
    return new_id


# ── S4-05: Query logging helper ──────────────────────────────────────────────

def _extract_trace_context(request: Request | None) -> dict:
    if request is None:
        return {}

    headers = request.headers
    session_id = (headers.get("x-aria-session-id") or request.query_params.get("session_id") or "").strip()
    trace_id = (headers.get("x-aria-trace-id") or request.query_params.get("trace_id") or "").strip()
    span_id = (headers.get("x-aria-span-id") or "").strip()
    parent_span_id = (headers.get("x-aria-parent-span-id") or "").strip()
    origin = (headers.get("x-aria-trace-origin") or "").strip()

    if not span_id:
        span_id = str(uuid.uuid4())

    trace = {
        "session_id": session_id or None,
        "trace_id": trace_id or None,
        "span_id": span_id,
        "parent_span_id": parent_span_id or None,
        "origin": origin or None,
    }
    return {k: v for k, v in trace.items() if v not in (None, "")}


async def _log_query(
    db: AsyncSession,
    query_type: str,
    params: dict,
    result_count: int,
    source: str = "api",
    request: Request | None = None,
):
    """Log a knowledge graph query for analytics. What a private session searched for is not kept."""
    from deps import called_from_private

    try:
        if await called_from_private(request):
            return
        merged_params = dict(params or {})
        trace_context = _extract_trace_context(request)
        if trace_context:
            existing_trace = merged_params.get("__trace")
            if isinstance(existing_trace, dict):
                merged_params["__trace"] = {**existing_trace, **trace_context}
            else:
                merged_params["__trace"] = trace_context

        log = KnowledgeQueryLog(
            id=uuid.uuid4(),
            query_type=query_type,
            params=merged_params,
            result_count=result_count,
            source=source,
        )
        db.add(log)
        await db.commit()
    except Exception as e:
        logger.warning("Knowledge query not logged: %s", type(e).__name__)
        await db.rollback()  # Restore session to usable state


# ── Skill Graph (dedicated tables) ───────────────────────────────────────────

@router.get("/skill-graph")
async def get_skill_graph(
    limit: int = Query(1000, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Return all skill graph entities + relations (from dedicated tables)."""
    entities = (await db.execute(
        select(SkillGraphEntity).order_by(SkillGraphEntity.name)
        .limit(limit).offset(offset)
    )).scalars().all()

    from sqlalchemy.orm import aliased
    E1 = aliased(SkillGraphEntity)
    E2 = aliased(SkillGraphEntity)
    relations_result = await db.execute(
        select(
            SkillGraphRelation,
            E1.name.label("from_name"), E1.type.label("from_type"),
            E2.name.label("to_name"), E2.type.label("to_type"),
        )
        .join(E1, SkillGraphRelation.from_entity == E1.id)
        .join(E2, SkillGraphRelation.to_entity == E2.id)
        .limit(limit).offset(offset)
    )
    relation_rows = relations_result.all()

    return {
        "entities": [e.to_dict() for e in entities],
        "relations": [
            {
                **r[0].to_dict(),
                "from_name": r[1], "from_type": r[2],
                "to_name": r[3], "to_type": r[4],
            }
            for r in relation_rows
        ],
        "stats": {
            "entity_count": len(entities),
            "relation_count": len(relation_rows),
        },
    }


@router.post("/knowledge-graph/sync-skills")
async def sync_skills():
    """Trigger skill graph sync (ORM-based, idempotent)."""
    from graph_sync import sync_skill_graph
    try:
        stats = await sync_skill_graph()
    except Exception as exc:
        logger.warning("Knowledge sync failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Sync failed: {exc}")
    get_shared_cache().clear()
    return {"status": "ok", "stats": stats}


@router.get("/knowledge-graph/count")
async def get_knowledge_graph_count(db: AsyncSession = Depends(get_db)):
    """Cheap entity/relation totals (COUNT(*) only) — lets the UI show real
    numbers and decide whether a full overview load is sensible without
    ever pulling row data across the wire."""
    entity_count = (await db.execute(select(func.count()).select_from(KnowledgeEntity))).scalar() or 0
    relation_count = (await db.execute(select(func.count()).select_from(KnowledgeRelation))).scalar() or 0
    return {"entity_count": entity_count, "relation_count": relation_count}


@router.get("/knowledge-graph")
async def get_knowledge_graph(
    limit: int = Query(500, ge=1, le=2000),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    entities = (await db.execute(
        select(KnowledgeEntity).order_by(KnowledgeEntity.created_at.desc())
        .limit(limit).offset(offset)
    )).scalars().all()

    # Relations with entity names via subquery / manual join
    from sqlalchemy.orm import aliased
    E1 = aliased(KnowledgeEntity)
    E2 = aliased(KnowledgeEntity)
    relations_result = await db.execute(
        select(
            KnowledgeRelation,
            E1.name.label("from_name"), E1.type.label("from_type"),
            E2.name.label("to_name"), E2.type.label("to_type"),
        )
        .join(E1, KnowledgeRelation.from_entity == E1.id)
        .join(E2, KnowledgeRelation.to_entity == E2.id)
        .order_by(KnowledgeRelation.created_at.desc())
        .limit(limit).offset(offset)
    )
    relation_rows = relations_result.all()

    return {
        "entities": [e.to_dict() for e in entities],
        "relations": [
            {
                **r[0].to_dict(),
                "from_name": r[1], "from_type": r[2],
                "to_name": r[3], "to_type": r[4],
            }
            for r in relation_rows
        ],
        "stats": {
            "entity_count": len(entities),
            "relation_count": len(relation_rows),
        },
    }


@router.get("/knowledge-graph/entities")
async def get_knowledge_entities(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    type: str = None,
    entity_id: str | None = None,
    relation_type: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(KnowledgeEntity).order_by(KnowledgeEntity.created_at.desc()).limit(limit).offset(offset)
    if type:
        stmt = stmt.where(KnowledgeEntity.type == type)
    if entity_id is not None:
        try:
            stmt = stmt.where(KnowledgeEntity.id == uuid.UUID(entity_id))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="entity_id must be a valid UUID") from exc
    if relation_type:
        related_from = select(KnowledgeRelation.from_entity).where(KnowledgeRelation.relation_type == relation_type)
        related_to = select(KnowledgeRelation.to_entity).where(KnowledgeRelation.relation_type == relation_type)
        stmt = stmt.where(or_(KnowledgeEntity.id.in_(related_from), KnowledgeEntity.id.in_(related_to)))
    result = await db.execute(stmt)
    return {"entities": [e.to_dict() for e in result.scalars().all()]}


@router.get("/knowledge-graph/relations")
async def get_knowledge_relations(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    relation_type: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy.orm import aliased
    E1 = aliased(KnowledgeEntity)
    E2 = aliased(KnowledgeEntity)
    stmt = (
        select(
            KnowledgeRelation,
            E1.name.label("from_name"), E1.type.label("from_type"),
            E2.name.label("to_name"), E2.type.label("to_type"),
        )
        .join(E1, KnowledgeRelation.from_entity == E1.id)
        .join(E2, KnowledgeRelation.to_entity == E2.id)
        .order_by(KnowledgeRelation.created_at.desc())
        .limit(limit).offset(offset)
    )
    if relation_type:
        stmt = stmt.where(KnowledgeRelation.relation_type == relation_type)
    result = await db.execute(stmt)
    return {
        "relations": [
            {
                **r[0].to_dict(),
                "from_name": r[1], "from_type": r[2],
                "to_name": r[3], "to_type": r[4],
            }
            for r in result.all()
        ]
    }


async def _same_entity(db: AsyncSession, name: str, kind: str):
    """The oldest node with this name and type, or None. A node of another type is another thing."""
    return (await db.execute(
        select(KnowledgeEntity)
        .where(func.lower(KnowledgeEntity.name) == name.lower(), KnowledgeEntity.type == kind)
        .order_by(KnowledgeEntity.created_at, KnowledgeEntity.id).limit(1)
    )).scalar_one_or_none()


@router.post("/knowledge-graph/entities")
async def create_knowledge_entity(body: EntityCreate, request: Request, db: AsyncSession = Depends(get_db)):
    """Create a node, or add the properties to the node that has this name and type already."""
    refuse_test_write(request)

    if (found := await _same_entity(db, body.name, body.type)) is not None:
        held = found.properties or {}
        # `source` says who counts a node (aria_engine/knowledge_sources.py): a write never takes it over.
        found.properties = {**held, **(body.properties or {}), **({"source": held["source"]} if "source" in held else {})}
        found.updated_at = func.now()
        await db.commit()
        get_shared_cache().invalidate(body.name)
        return {"id": str(found.id), "updated": True}

    entity = KnowledgeEntity(
        id=uuid.uuid4(),
        name=body.name,
        type=body.type,
        properties=body.properties,
    )
    db.add(entity)
    try:
        await db.commit()
    except Exception as exc:
        logger.warning("Entity merge conflict: %s", exc)
        await db.rollback()
        raise HTTPException(status_code=409, detail=f"Entity creation failed: {exc}")
    get_shared_cache().invalidate(body.name)
    return {"id": str(entity.id), "created": True}


@router.post("/knowledge-graph/relations")
async def create_knowledge_relation(body: RelationCreate, request: Request, db: AsyncSession = Depends(get_db)):
    refuse_test_write(request)

    from_uuid = await _resolve_entity_id(db, body.from_entity)
    to_uuid = await _resolve_entity_id(db, body.to_entity)

    relation = KnowledgeRelation(
        id=uuid.uuid4(),
        from_entity=from_uuid,
        to_entity=to_uuid,
        relation_type=body.relation_type,
        properties=body.properties,
    )
    db.add(relation)
    try:
        await db.commit()
    except Exception as exc:
        logger.warning("Relation merge conflict: %s", exc)
        await db.rollback()
        raise HTTPException(status_code=409, detail=f"Relation creation failed: {exc}")
    cache = get_shared_cache()
    cache.invalidate(body.from_entity)
    cache.invalidate(body.to_entity)
    return {"id": str(relation.id), "created": True}


# ── S4-01: Delete auto-generated graph data ──────────────────────────────────

@router.delete("/knowledge-graph/auto-generated")
async def delete_auto_generated(db: AsyncSession = Depends(get_db)):
    """Delete all skill graph data (separate tables, safe from organic knowledge)."""
    rel_result = await db.execute(delete(SkillGraphRelation))
    ent_result = await db.execute(delete(SkillGraphEntity))
    await db.commit()
    get_shared_cache().clear()
    return {"deleted_entities": ent_result.rowcount, "deleted_relations": rel_result.rowcount, "status": "ok"}


# ── S4-02: Graph traversal (BFS) ─────────────────────────────────────────────

@router.get("/knowledge-graph/traverse")
async def graph_traverse(
    request: Request,
    start: str = Query(..., description="Starting entity ID or name"),
    relation_type: str | None = Query(None, description="Filter by relation type"),
    max_depth: int = Query(3, ge=1, le=10),
    direction: str = Query("outgoing", pattern="^(outgoing|incoming|both)$"),
    db: AsyncSession = Depends(get_db),
):
    """BFS traversal from a starting entity in the skill graph."""
    # Resolve start entity by ID or name
    start_entity = None
    try:
        start_uuid = uuid.UUID(start)
        result = await db.execute(select(SkillGraphEntity).where(SkillGraphEntity.id == start_uuid))
        start_entity = result.scalar_one_or_none()
    except ValueError:
        pass
    if not start_entity:
        result = await db.execute(select(SkillGraphEntity).where(SkillGraphEntity.name == start))
        start_entity = result.scalar_one_or_none()
    if not start_entity:
        return {"error": f"Entity not found: {start}", "nodes": [], "edges": []}

    # BFS – batch by level to avoid N+1 queries (S-163)
    visited: set[str] = set()
    current_level: list[uuid.UUID] = [start_entity.id]
    visited.add(str(start_entity.id))

    nodes: list[dict] = [start_entity.to_dict()]
    edges: list[dict] = []

    for _depth in range(max_depth):
        if not current_level:
            break

        # Batch-fetch all relations for every node at this BFS level
        all_relations = []
        if direction in ("outgoing", "both"):
            stmt = select(SkillGraphRelation).where(SkillGraphRelation.from_entity.in_(current_level))
            if relation_type:
                stmt = stmt.where(SkillGraphRelation.relation_type == relation_type)
            result = await db.execute(stmt)
            for rel in result.scalars().all():
                all_relations.append(("outgoing", rel))
        if direction in ("incoming", "both"):
            stmt = select(SkillGraphRelation).where(SkillGraphRelation.to_entity.in_(current_level))
            if relation_type:
                stmt = stmt.where(SkillGraphRelation.relation_type == relation_type)
            result = await db.execute(stmt)
            for rel in result.scalars().all():
                all_relations.append(("incoming", rel))

        # Collect unvisited neighbour IDs
        next_level_ids: list[uuid.UUID] = []
        for dir_label, rel in all_relations:
            edges.append(rel.to_dict())
            next_id = rel.to_entity if dir_label == "outgoing" else rel.from_entity
            next_id_str = str(next_id)
            if next_id_str not in visited:
                visited.add(next_id_str)
                next_level_ids.append(next_id)

        # Batch-fetch all neighbour entities in a single query
        if next_level_ids:
            result = await db.execute(
                select(SkillGraphEntity).where(SkillGraphEntity.id.in_(next_level_ids))
            )
            for entity in result.scalars().all():
                nodes.append(entity.to_dict())

        current_level = next_level_ids

    await _log_query(
        db,
        "traverse",
        {"start": start, "relation_type": relation_type, "max_depth": max_depth, "direction": direction},
        len(nodes),
        request=request,
    )
    return {"nodes": nodes, "edges": edges, "traversal_depth": max_depth, "total_nodes": len(nodes), "total_edges": len(edges)}


# ── S4-02: Graph search (ILIKE) ──────────────────────────────────────────────

@router.get("/knowledge-graph/search")
async def graph_search(
    request: Request,
    q: str = Query(..., min_length=1, description="Search query"),
    entity_type: str | None = Query(None, description="Filter by entity type"),
    limit: int = Query(25, ge=1, le=200),
    refresh: bool = False,
    db: AsyncSession = Depends(get_db),
):
    """Search the skill graph by words (S-160; the rule is word_search.word_match)."""
    _gs_cache = get_shared_cache()
    _gs_generation = _gs_cache._entities.begin_refresh() if refresh else _gs_cache._entities.generation
    _gs_key = query_key("skill-search", q, entity_type, limit)
    _gs_cached = None if refresh else _gs_cache._entities.get_with_metadata(_gs_key)
    if _gs_cached is not None:
        return _gs_cached

    words = search_words(q)
    matches, score = word_match(SkillGraphEntity.name, SkillGraphEntity.properties["description"].astext, words)
    stmt = select(SkillGraphEntity, score).where(matches)
    if entity_type:
        stmt = stmt.where(SkillGraphEntity.type == entity_type)
    stmt = stmt.order_by(score.desc(), SkillGraphEntity.name).limit(limit)

    result = await db.execute(stmt)
    entities = [{**entity.to_dict(), "score": int(points)} for entity, points in result.all()]

    await _log_query(db, "search", {"q": q, "entity_type": entity_type}, len(entities), request=request)
    response = {"results": entities, "query": q, "words": words, "count": len(entities)}
    response = cache_metadata(response, _gs_cache._entities.ttl_seconds, cached=False)
    if refresh:
        _gs_cache._entities.put_after_refresh(_gs_generation, {_gs_key: response})
    else:
        _gs_cache._entities.put(_gs_key, response, expected_generation=_gs_generation)
    return response


@router.get("/knowledge-graph/who-can")
async def who_can_do(
    request: Request,
    task: str = Query(..., min_length=3, max_length=2000, description="The task, in words"),
    limit: int = Query(3, ge=1, le=6),
    db: AsyncSession = Depends(get_db),
):
    """Persona, agent and skills for a task, by meaning, with how such work ended lately and the lessons of those skills."""
    from who_can import who_can

    found = await who_can(db, task, limit)
    await _log_query(db, "who_can", {"task": task[:200]}, len(found["agents"]), request=request)
    return found


async def _skills_by_meaning(task: str, limit: int) -> list[tuple[str, float, str]] | None:
    """(skill folder, how near, its nearest tool), the nearest first, from the descriptions in the skills: the search Aria
    uses herself (aria_engine/tool_finder.py). None while it gets ready after a start, or when its model is silent."""
    from aria_engine import tool_finder
    from graph_sync import _read_skill_jsons

    tools = {}
    for skill in await asyncio.to_thread(_read_skill_jsons):
        for tool in skill.get("tools") or []:
            name = tool["name"] if tool["name"].startswith(f"{skill['_dir']}__") else f"{skill['_dir']}__{tool['name']}"
            tools[name] = {"function": {"name": name, "description": tool.get("description", "")}}
    near = await tool_finder.nearness(task, tools) if tools else None
    if near is None:
        return None
    best: dict[str, tuple[str, float, str]] = {}
    for name in sorted(near, key=near.get, reverse=True):
        folder = name.partition("__")[0]
        best.setdefault(folder, (folder, round(near[name], 3), name))
    return list(best.values())[:limit]


# ── S4-02: Skill-for-task discovery ──────────────────────────────────────────

@router.get("/knowledge-graph/skill-for-task")
async def find_skill_for_task(
    request: Request,
    task: str = Query(..., min_length=1, description="Task description"),
    limit: int = Query(5, ge=1, le=20),
    refresh: bool = False,
    db: AsyncSession = Depends(get_db),
):
    """Find the best skills for a task: by meaning, each with its `score` (1: the same meaning) and its nearest `tool`.

    By words, without a score, while the search by meaning is not ready; `matched_by` says which it was."""
    _sft_cache = get_shared_cache()
    _sft_generation = _sft_cache._entities.begin_refresh() if refresh else _sft_cache._entities.generation
    _sft_key = query_key("skill-for-task", task, limit)
    _sft_cached = None if refresh else _sft_cache._entities.get_with_metadata(_sft_key)
    if _sft_cached is not None:
        return _sft_cached

    nearest = await _skills_by_meaning(task, limit)
    if nearest is not None:
        folder = SkillGraphEntity.properties["directory"].astext
        rows = (await db.execute(select(SkillGraphEntity).where(
            SkillGraphEntity.type == "skill", folder.in_([name for name, _, _ in nearest])))).scalars().all()
        held = {(row.properties or {}).get("directory"): row for row in rows}
        found = [{**held[name].to_dict(), "match_type": "meaning", "score": score, "tool": tool}
                 for name, score, tool in nearest if name in held]
        answer = {"task": task, "candidates": found, "count": len(found), "matched_by": "meaning"}
        await _log_query(db, "skill_for_task", {"task": task}, len(found), request=request)
        answer = cache_metadata(answer, _sft_cache._entities.ttl_seconds, cached=False)
        if refresh:
            _sft_cache._entities.put_after_refresh(_sft_generation, {_sft_key: answer})
        else:
            _sft_cache._entities.put(_sft_key, answer, expected_generation=_sft_generation)
        return answer

    # S-160: by words, the entity that holds more of the task first (word_search.word_match)
    matches, score = word_match(
        SkillGraphEntity.name, SkillGraphEntity.properties["description"].astext, search_words(task))

    # Search skills by name/description
    skill_stmt = select(SkillGraphEntity).where(
        SkillGraphEntity.type == "skill", matches,
    ).order_by(score.desc()).limit(limit)
    skill_result = await db.execute(skill_stmt)
    skill_matches = skill_result.scalars().all()

    # Search tools by name/description, then trace back to skill
    tool_stmt = select(SkillGraphEntity).where(
        SkillGraphEntity.type == "tool", matches,
    ).order_by(score.desc()).limit(20)
    tool_result = await db.execute(tool_stmt)
    tool_matches = tool_result.scalars().all()

    # For each matching tool, find the parent skill via 'provides' relation
    tool_skill_ids: set[str] = set()
    for tool in tool_matches:
        rel_result = await db.execute(
            select(SkillGraphRelation).where(
                SkillGraphRelation.to_entity == tool.id,
                SkillGraphRelation.relation_type == "provides",
            )
        )
        for rel in rel_result.scalars().all():
            tool_skill_ids.add(str(rel.from_entity))

    # Fetch those parent skills
    indirect_skills = []
    if tool_skill_ids:
        indirect_result = await db.execute(
            select(SkillGraphEntity).where(
                SkillGraphEntity.id.in_([uuid.UUID(sid) for sid in tool_skill_ids])
            )
        )
        indirect_skills = indirect_result.scalars().all()

    # Merge and deduplicate
    seen: set[str] = set()
    candidates: list[dict] = []
    for skill in skill_matches:
        sid = str(skill.id)
        if sid not in seen:
            seen.add(sid)
            candidates.append({
                **skill.to_dict(),
                "match_type": "direct",
                "relevance": "high",
            })
    for skill in indirect_skills:
        sid = str(skill.id)
        if sid not in seen:
            seen.add(sid)
            candidates.append({
                **skill.to_dict(),
                "match_type": "via_tool",
                "relevance": "medium",
            })

    result_data = {
        "task": task,
        "candidates": candidates[:limit],
        "count": len(candidates[:limit]),
        "tools_searched": len(tool_matches),
        "matched_by": "words",
    }
    await _log_query(db, "skill_for_task", {"task": task}, len(candidates[:limit]), request=request)
    result_data = cache_metadata(result_data, _sft_cache._entities.ttl_seconds, cached=False)
    if refresh:
        _sft_cache._entities.put_after_refresh(_sft_generation, {_sft_key: result_data})
    else:
        _sft_cache._entities.put(_sft_key, result_data, expected_generation=_sft_generation)
    return result_data


# ── S4-05: Query log endpoint ────────────────────────────────────────────────

@router.get("/knowledge-graph/query-log")
async def get_query_log(
    limit: int = Query(50, ge=1, le=200),
    query_type: str | None = Query(None),
    request: Request = None,
    db: AsyncSession = Depends(get_db),
):
    """Get recent knowledge graph query log entries. On an agent's turn without what was asked: that may be the owner's."""
    stmt = select(KnowledgeQueryLog).order_by(KnowledgeQueryLog.created_at.desc()).limit(limit)
    if query_type:
        stmt = stmt.where(KnowledgeQueryLog.query_type == query_type)
    result = await db.execute(stmt)
    logs = [log.to_dict() for log in result.scalars().all()]
    if request is not None and names_a_turn(request):
        logs = [{key: value for key, value in log.items() if key != "params"} for log in logs]
    return {"logs": logs, "count": len(logs)}


# ── Knowledge Graph traversal (organic knowledge) ────────────────────────────

@router.get("/knowledge-graph/kg-traverse")
async def kg_traverse(
    request: Request,
    start: str = Query(..., description="Starting entity UUID, name, or 'type:name' ref"),
    relation_type: str | None = Query(None, description="Filter by relation type"),
    max_depth: int = Query(2, ge=1, le=5),
    direction: str = Query("both", pattern="^(outgoing|incoming|both)$"),
    refresh: bool = False,
    db: AsyncSession = Depends(get_db),
):
    """BFS traversal on the organic knowledge graph (knowledge_entities / knowledge_relations)."""
    _trav_cache = get_shared_cache()
    _trav_generation = _trav_cache._traversals.begin_refresh() if refresh else _trav_cache._traversals.generation
    _cached_trav = None if refresh else _trav_cache.get_traversal(
        start, max_depth, relation_type, namespace="organic", direction=direction,
        representation="api", with_metadata=True)
    if _cached_trav is not None:
        return _cached_trav

    # Resolve start entity
    start_entity = None
    try:
        start_uuid = uuid.UUID(start)
        result = await db.execute(select(KnowledgeEntity).where(KnowledgeEntity.id == start_uuid))
        start_entity = result.scalar_one_or_none()
    except ValueError:
        pass
    if not start_entity:
        result = await db.execute(select(KnowledgeEntity).where(KnowledgeEntity.name == start).limit(1))
        start_entity = result.scalar_one_or_none()
    if not start_entity:
        result = await db.execute(
            select(KnowledgeEntity).where(func.lower(KnowledgeEntity.name) == start.lower()).limit(1)
        )
        start_entity = result.scalar_one_or_none()
    if not start_entity:
        if refresh:
            _trav_cache._traversals.finish_refresh(_trav_generation)
        return {"error": f"Entity not found: {start}", "nodes": [], "edges": []}

    # BFS – batch by level to avoid N+1 queries (S-163)
    visited: set[str] = set()
    current_level: list[uuid.UUID] = [start_entity.id]
    visited.add(str(start_entity.id))

    # Entity-name lookup used for edge annotation (avoids lazy-load N+1)
    entity_names: dict[str, str] = {str(start_entity.id): start_entity.name}

    nodes: list[dict] = [start_entity.to_dict()]
    edges: list[dict] = []

    for _depth in range(max_depth):
        if not current_level:
            break

        # Batch-fetch all relations for this BFS level
        all_relations = []
        if direction in ("outgoing", "both"):
            stmt = select(KnowledgeRelation).where(KnowledgeRelation.from_entity.in_(current_level))
            if relation_type:
                stmt = stmt.where(KnowledgeRelation.relation_type == relation_type)
            result = await db.execute(stmt)
            for rel in result.scalars().all():
                all_relations.append(("outgoing", rel))
        if direction in ("incoming", "both"):
            stmt = select(KnowledgeRelation).where(KnowledgeRelation.to_entity.in_(current_level))
            if relation_type:
                stmt = stmt.where(KnowledgeRelation.relation_type == relation_type)
            result = await db.execute(stmt)
            for rel in result.scalars().all():
                all_relations.append(("incoming", rel))

        # Collect unvisited neighbour IDs and prepare edge data
        next_level_ids: list[uuid.UUID] = []
        pending_edges = []
        for dir_label, rel in all_relations:
            edge_data = rel.to_dict()
            pending_edges.append((edge_data, rel.from_entity, rel.to_entity))
            next_id = rel.to_entity if dir_label == "outgoing" else rel.from_entity
            next_id_str = str(next_id)
            if next_id_str not in visited:
                visited.add(next_id_str)
                next_level_ids.append(next_id)

        # Batch-fetch all neighbour entities in a single query
        if next_level_ids:
            result = await db.execute(
                select(KnowledgeEntity).where(KnowledgeEntity.id.in_(next_level_ids))
            )
            for entity in result.scalars().all():
                nodes.append(entity.to_dict())
                entity_names[str(entity.id)] = entity.name

        # Annotate edges with entity names (uses cache, no extra queries)
        for edge_data, from_id, to_id in pending_edges:
            from_name = entity_names.get(str(from_id))
            to_name = entity_names.get(str(to_id))
            if from_name:
                edge_data["from_name"] = from_name
            if to_name:
                edge_data["to_name"] = to_name
            edges.append(edge_data)

        current_level = next_level_ids

    await _log_query(
        db, "kg_traverse",
        {"start": start, "relation_type": relation_type, "max_depth": max_depth, "direction": direction},
        len(nodes),
        request=request,
    )
    response = {
        "nodes": nodes,
        "edges": edges,
        "traversal_depth": max_depth,
        "total_nodes": len(nodes),
        "total_edges": len(edges),
    }
    response = cache_metadata(response, _trav_cache._traversals.ttl_seconds, cached=False)
    _trav_cache.put_traversal(start, max_depth, response, relation_type,
                              namespace="organic", direction=direction, representation="api",
                              expected_generation=_trav_generation, refresh=refresh)
    return response


# ── Knowledge Graph entity search ────────────────────────────────────────────

@router.get("/knowledge-graph/kg-search")
async def kg_search(
    request: Request,
    q: str = Query(..., min_length=1, description="Search query: one or several words"),
    entity_type: str | None = Query(None, description="Filter by entity type"),
    limit: int = Query(25, ge=1, le=200),
    refresh: bool = False,
    db: AsyncSession = Depends(get_db),
):
    """Search the organic knowledge graph by words (S-160; the rule is word_search.word_match)."""
    _cache = get_shared_cache()
    _generation = _cache._entities.begin_refresh() if refresh else _cache._entities.generation
    _cache_key = query_key("organic-search", q, entity_type, limit)
    _cached = None if refresh else _cache._entities.get_with_metadata(_cache_key)
    if _cached is not None:
        return _cached

    words = search_words(q)
    matches, score = word_match(KnowledgeEntity.name, KnowledgeEntity.properties["description"].astext, words)
    stmt = select(KnowledgeEntity, score).where(matches)
    if entity_type:
        stmt = stmt.where(KnowledgeEntity.type == entity_type)
    stmt = stmt.order_by(score.desc(), KnowledgeEntity.created_at.desc()).limit(limit)

    result = await db.execute(stmt)
    entities = [{**entity.to_dict(), "score": int(points)} for entity, points in result.all()]

    await _log_query(db, "kg_search", {"q": q, "entity_type": entity_type}, len(entities), request=request)
    response = {"results": entities, "query": q, "words": words, "count": len(entities)}
    response = cache_metadata(response, _cache._entities.ttl_seconds, cached=False)
    if refresh:
        _cache._entities.put_after_refresh(_generation, {_cache_key: response})
    else:
        _cache._entities.put(_cache_key, response, expected_generation=_generation)
    return response


# ── KG Cache analytics endpoint ──────────────────────────────────────────────

@router.get("/knowledge-graph/cache-analytics")
async def kg_cache_analytics(
    hours: int = Query(24, ge=1, le=720),
    db: AsyncSession = Depends(get_db),
):
    """
    Return the query analytics of the knowledge graph for the dashboard.

    Aggregates query-log data by type, time bucket and source, plus entity/relation totals.
    S-15K: it answers no cache figure and writes nothing; the path keeps its name.
    """
    from datetime import timedelta

    since = datetime.now(timezone.utc) - timedelta(hours=hours)

    # ── 1. Query volume by type ──────────────────────────────────────────────
    qtype_stmt = (
        select(
            KnowledgeQueryLog.query_type,
            func.count().label("count"),
            func.avg(KnowledgeQueryLog.result_count).label("avg_results"),
        )
        .where(KnowledgeQueryLog.created_at >= since)
        .group_by(KnowledgeQueryLog.query_type)
        .order_by(func.count().desc())
    )
    qtype_rows = (await db.execute(qtype_stmt)).all()
    query_volume = [
        {"type": r.query_type, "count": r.count, "avg_results": round(float(r.avg_results or 0), 1)}
        for r in qtype_rows
    ]

    # ── 2. Query volume over time (hourly buckets) ───────────────────────────
    bucket = func.date_trunc("hour", KnowledgeQueryLog.created_at)
    time_stmt = (
        select(
            bucket.label("bucket"),
            func.count().label("count"),
        )
        .where(KnowledgeQueryLog.created_at >= since)
        .group_by(bucket)
        .order_by(bucket)
    )
    time_rows = (await db.execute(time_stmt)).all()
    query_timeline = [
        {"time": r.bucket.isoformat() if r.bucket else "", "count": r.count}
        for r in time_rows
    ]

    # ── 3. Query volume by source ────────────────────────────────────────────
    src_stmt = (
        select(
            KnowledgeQueryLog.source,
            func.count().label("count"),
        )
        .where(KnowledgeQueryLog.created_at >= since)
        .group_by(KnowledgeQueryLog.source)
        .order_by(func.count().desc())
    )
    src_rows = (await db.execute(src_stmt)).all()
    query_sources = [{"source": r.source or "unknown", "count": r.count} for r in src_rows]

    # ── 4. Entity/relation totals ────────────────────────────────────────────
    entity_count = (await db.execute(select(func.count()).select_from(KnowledgeEntity))).scalar() or 0
    relation_count = (await db.execute(select(func.count()).select_from(KnowledgeRelation))).scalar() or 0

    # ── 5. Entity type distribution ──────────────────────────────────────────
    etype_stmt = (
        select(KnowledgeEntity.type, func.count().label("count"))
        .group_by(KnowledgeEntity.type)
        .order_by(func.count().desc())
    )
    etype_rows = (await db.execute(etype_stmt)).all()
    entity_types = [{"type": r.type, "count": r.count} for r in etype_rows]

    # ── 6. Recent queries log (last 50) ──────────────────────────────────────
    recent_stmt = (
        select(KnowledgeQueryLog)
        .where(KnowledgeQueryLog.created_at >= since)
        .order_by(KnowledgeQueryLog.created_at.desc())
        .limit(50)
    )
    recent_rows = (await db.execute(recent_stmt)).scalars().all()
    recent_queries = [log.to_dict() for log in recent_rows]

    total_queries = sum(q["count"] for q in query_volume)

    return {
        "period_hours": hours,
        "total_queries": total_queries,
        "entity_count": entity_count,
        "relation_count": relation_count,
        "query_volume": query_volume,
        "query_timeline": query_timeline,
        "query_sources": query_sources,
        "entity_types": entity_types,
        "recent_queries": recent_queries,
    }

