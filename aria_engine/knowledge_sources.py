"""The part of the knowledge graph that is counted from records, not written by a model.

Agents and whom they report to, the skills they call, the jobs they run, the models that answer, the
places they publish and the experiments of the tickets, each with its numbers. ``refresh`` keeps that
part in step with the records. What Aria or the owner adds stays: a node of the same name is reused,
and nothing without the mark ``source: records`` is changed, except exact copies of a link and
nodes a link created by name that no link uses any more.
"""
from __future__ import annotations

import json
import re
import uuid
from collections import Counter, defaultdict
from typing import Any

from sqlalchemy import text as sql

from aria_engine.memory_v2 import _rows, experiments

OWNED = "records"
NAMESPACE = uuid.UUID("0f0d4a4e-5a0e-4c55-9f9e-3f3b5d0a7c21")
SKILL_DAYS, SKILL_CALLS = 60, 5
MODEL_DAYS, MODEL_CALLS = 30, 10
# What the tickets are about, by the words of their titles. A ticket can be about several.
THEMES = {
    "Semantic search": r"semantic|pgvector|embedding|retrieval|hnsw|vector",
    "Identity evolution": r"identity|persona|\bsoul\b",
    "Agent cooperation": r"consensus|roundtable|multi-agent|swarm|delegat|sub-?agent|pheromone",
    "Scheduled jobs": r"\bcron|sync_jobs|schedul|\bjobs?\b",
    "Memory": r"memor|consolidat|souvenir",
    "Monitoring": r"monitor|health|alert|dashboard|metric",
    "Pattern recognition": r"pattern",
    "Security": r"secur|cve|vulnerab|guard|consent",
    "Cost and models": r"token|budget|\bcost|model|litellm|openrouter",
    "Publishing": r"moltbook|social|\bpost(ing|s)?\b|publish|telegram",
    "Knowledge graph": r"knowledge graph|\bkg\b",
}
SERVED_BY = {"openrouter": "OpenRouter", "moonshot": "Moonshot", "mlx": "This computer", "local/mlx": "This computer"}
PLATFORMS = {"moltbook": "Moltbook", "x": "X", "telegram": "Telegram"}


def _name(value: str) -> str:
    return re.sub(r"\s*\(.*\)$", "", value or "").replace("_", " ").strip()


def build(agents, skills, calls, jobs, tickets, models, posts) -> tuple[dict, dict]:
    """The nodes ``(type, name) -> properties`` and links ``(from, relation, to) -> properties`` of the records."""
    nodes: dict[tuple[str, str], dict] = {}
    links: dict[tuple, dict] = {}

    def node(kind: str, name: str, **properties) -> tuple[str, str]:
        nodes.setdefault((kind, name), {}).update({k: v for k, v in properties.items() if v not in (None, "", [])})
        return kind, name

    def link(start, relation: str, end, **properties) -> None:
        links[(start, relation, end)] = {k: v for k, v in properties.items() if v is not None}

    agent_of = {}
    for agent in agents:
        role = re.search(r"\((.+)\)$", agent["display_name"] or "")
        agent_of[agent["agent_id"]] = node("agent", _name(agent["display_name"] or agent["agent_id"]),
                                           role=role and role.group(1), aliases=[agent["agent_id"].lower()])
    for agent in agents:
        if agent["parent_agent_id"] in agent_of:
            link(agent_of[agent["agent_id"]], "reports_to", agent_of[agent["parent_agent_id"]])

    skill_of = {}
    for skill in skills:
        properties = skill["properties"] if isinstance(skill["properties"], dict) else json.loads(skill["properties"] or "{}")
        directory = properties.get("directory") or skill["name"].removeprefix("aria-").replace("-", "_")
        skill_of[directory] = (properties.get("description"), [skill["name"].lower(), f"skill {skill['name']}".lower()])
    for call in calls:
        if call["agent_id"] in agent_of and call["skill_name"] in skill_of and call["calls"] >= SKILL_CALLS:
            description, aliases = skill_of[call["skill_name"]]
            link(agent_of[call["agent_id"]], "uses", node("skill", call["skill_name"], description=description, aliases=aliases),
                 calls=call["calls"], days=SKILL_DAYS)

    for job in jobs:
        if job["agent_id"] in agent_of:
            link(agent_of[job["agent_id"]], "runs", node("job", _name(job["name"]), schedule=job["schedule"], aliases=[job["id"].lower()]))

    root = next((agent_of[a["agent_id"]] for a in agents if not a["parent_agent_id"]), None)
    if root is None:
        return nodes, links
    for model in models:
        if model["calls"] >= MODEL_CALLS:
            name = node("model", model["model"], provider=model["provider"])
            link(root, "answers_with", name, calls=model["calls"], days=MODEL_DAYS)
            if model["provider"] in SERVED_BY:
                link(name, "served_by", node("platform", SERVED_BY[model["provider"]]))
    publisher = agent_of.get("publisher", root)
    for post in posts:
        if post["platform"] in PLATFORMS:
            link(publisher, "publishes_on", node("platform", PLATFORMS[post["platform"]]), posts=post["posts"])

    about: dict[str, Counter] = defaultdict(Counter)
    of_experiment: dict[str, list] = defaultdict(list)
    together: Counter = Counter()
    for ticket in tickets:
        title = ticket["title"] or ""
        named = experiments(title)
        for theme, words in THEMES.items():
            if re.search(words, title, re.I):
                about[theme][ticket["state"]] += 1
                for name in named:
                    about[name][theme] += 1
        for name in named:
            of_experiment[name].append(ticket)
        together.update((a, b) for i, a in enumerate(named) for b in named[i + 1:])
    for theme in THEMES:
        if total := sum(about[theme].values()):
            link(root, "works_on", node("theme", theme, tickets=total, done=about[theme]["done"]), tickets=total)
    for name, found in of_experiment.items():
        # The title of the first ticket that is this experiment's own, not one that only mentions it.
        own = [t for t in found if (t["title"] or "").upper().startswith(name)] or found
        experiment = node(
            "experiment", name, title=re.sub(r"^EXP-?\d+\w*\s*[:\-–—]*\s*", "", own[0]["title"], flags=re.I)[:160],
            tickets=len(found), done=sum(t["state"] == "done" for t in found),
            first=str(min(t["created_at"] for t in found))[:10], last=str(max(t["updated_at"] or t["created_at"] for t in found))[:10])
        themes = about[name].most_common(2)
        for theme, count in themes:
            link(experiment, "about", ("theme", theme), tickets=count)
        if not themes:
            link(root, "ran", experiment)
    for (a, b), count in together.items():
        link(("experiment", a), "related_to", ("experiment", b), tickets_naming_both=count)
    return nodes, links


async def _read(db) -> tuple:
    return (
        await _rows(db, "SELECT agent_id, display_name, parent_agent_id FROM aria_engine.agent_state ORDER BY parent_agent_id NULLS FIRST, agent_id"),
        await _rows(db, "SELECT name, properties FROM aria_data.skill_graph_entities WHERE type = 'skill' ORDER BY name"),
        await _rows(db, "SELECT agent_id, skill_name, count(*) AS calls FROM aria_data.skill_invocations "
                        "WHERE created_at > now() - make_interval(days => :days) GROUP BY 1, 2", days=SKILL_DAYS),
        await _rows(db, "SELECT id, name, agent_id, schedule FROM aria_engine.cron_jobs WHERE enabled ORDER BY id"),
        await _rows(db, "SELECT title, state, created_at, updated_at FROM aria_data.tickets WHERE private IS FALSE ORDER BY created_at, ticket_id"),
        await _rows(db, "SELECT model, mode() WITHIN GROUP (ORDER BY provider) AS provider, count(*) AS calls FROM aria_data.model_usage "
                        "WHERE created_at > now() - make_interval(days => :days) AND model IS NOT NULL GROUP BY 1", days=MODEL_DAYS),
        await _rows(db, "SELECT platform, count(*) AS posts FROM aria_data.social_posts GROUP BY 1"),
    )


ALIAS = "lower(name) = ANY(:names) OR COALESCE(properties->'aliases', '[]'::jsonb) ?| CAST(:names AS text[])"
# A node that a link created by its name, kept only while a link uses it.
UNUSED = """
    DELETE FROM aria_data.knowledge_entities e WHERE e.properties->>'auto_created' = 'true' AND e.created_at < now() - interval '1 day'
      AND NOT EXISTS (SELECT 1 FROM aria_data.knowledge_relations r WHERE e.id IN (r.from_entity, r.to_entity))
"""
COPIES = """
    DELETE FROM aria_data.knowledge_relations r USING aria_data.knowledge_relations first
    WHERE r.from_entity = first.from_entity AND r.to_entity = first.to_entity AND r.relation_type = first.relation_type
      AND (first.properties->>'source' IS DISTINCT FROM 'records', first.created_at, first.id)
        < (r.properties->>'source' IS DISTINCT FROM 'records', r.created_at, r.id)
"""


async def refresh(db, *, act: bool = True) -> dict[str, Any]:
    """Bring the counted nodes and links in step with the records, in one transaction."""
    nodes, links = build(*await _read(db))
    ids: dict[tuple[str, str], uuid.UUID] = {}
    for (kind, name), properties in nodes.items():
        names = [name.lower(), *properties.get("aliases", [])]
        # Of the nodes with this name, the counted one, then one of the same type; a node of another kind is another thing.
        found = await _rows(db, f"SELECT id FROM aria_data.knowledge_entities WHERE type = :kind AND ({ALIAS}) "
                                "ORDER BY (properties->>'source' = :own) DESC NULLS LAST, created_at, id LIMIT 1",
                            names=names, own=OWNED, kind=kind)
        ids[kind, name] = found[0]["id"] if found else uuid.uuid5(NAMESPACE, f"{kind}:{name}")
    report = {"applied": act, "nodes": len(nodes), "links": len(links), "types": dict(Counter(kind for kind, _ in nodes))}
    if not act:
        return report
    if nodes:
        await db.execute(sql(
            "INSERT INTO aria_data.knowledge_entities (id, name, type, properties) VALUES (:id, :name, :kind, "
            "CAST(:properties AS jsonb) || jsonb_build_object('source', CAST(:own AS text))) "
            "ON CONFLICT (id) DO UPDATE SET properties = knowledge_entities.properties || CAST(:properties AS jsonb), updated_at = now() "
            "WHERE NOT knowledge_entities.properties @> CAST(:properties AS jsonb)"),
            [{"id": ids[key], "name": key[1], "kind": key[0], "properties": json.dumps(properties), "own": OWNED}
             for key, properties in nodes.items()])
    wanted = {uuid.uuid5(NAMESPACE, f"{ids[start]}>{relation}>{ids[end]}"): (ids[start], relation, ids[end], properties)
              for (start, relation, end), properties in links.items()}
    if wanted:
        await db.execute(sql(
            "INSERT INTO aria_data.knowledge_relations (id, from_entity, to_entity, relation_type, properties) "
            "VALUES (:id, :start, :end, :relation, CAST(:properties AS jsonb)) "
            "ON CONFLICT (id) DO UPDATE SET properties = EXCLUDED.properties WHERE knowledge_relations.properties <> EXCLUDED.properties"),
            [{"id": key, "start": start, "end": end, "relation": relation, "properties": json.dumps({**properties, "source": OWNED})}
             for key, (start, relation, end, properties) in wanted.items()])
    gone = await db.execute(sql("DELETE FROM aria_data.knowledge_relations WHERE properties->>'source' = :own AND NOT id = ANY(:ids)"),
                            {"own": OWNED, "ids": list(wanted)})
    copies = await db.execute(sql(COPIES))
    # A counted node whose record is gone stays while somebody else's link still uses it.
    left = await db.execute(sql(
        "DELETE FROM aria_data.knowledge_entities e WHERE e.properties->>'source' = :own AND NOT e.id = ANY(:ids) AND NOT EXISTS "
        "(SELECT 1 FROM aria_data.knowledge_relations r WHERE e.id IN (r.from_entity, r.to_entity))"),
        {"own": OWNED, "ids": list(ids.values())})
    unused = await db.execute(sql(UNUSED))
    await db.commit()
    return {**report, "links_removed": gone.rowcount + copies.rowcount, "nodes_removed": left.rowcount + unused.rowcount}
