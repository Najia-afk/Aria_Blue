"""The knowledge graph that is counted from records: what becomes a node, and what joins two."""
from datetime import datetime, timezone

from aria_engine.knowledge_sources import build

AT = datetime(2026, 12, 3, tzinfo=timezone.utc)


def ticket(title, state="done"):
    return {"title": title, "state": state, "created_at": AT, "updated_at": AT}


def graph(**given):
    records = {
        "agents": [{"agent_id": "aria", "display_name": "Aria (Orchestrator)", "parent_agent_id": None},
                   {"agent_id": "devops", "display_name": "DevOps (DevSecOps)", "parent_agent_id": "aria"}],
        "skills": [], "calls": [], "jobs": [], "tickets": [], "models": [], "posts": [], **given}
    return build(*(records[name] for name in ("agents", "skills", "calls", "jobs", "tickets", "models", "posts")))


def test_an_agent_is_linked_to_the_skills_it_calls_and_to_no_misspelt_tool():
    nodes, links = graph(
        skills=[{"name": "aria-api-client", "properties": {"directory": "api_client", "description": "The API."}}],
        calls=[{"agent_id": "devops", "skill_name": "api_client", "calls": 40}, {"agent_id": "aria", "skill_name": "api_client", "calls": 2},
               {"agent_id": "aria", "skill_name": "list_artifacts", "calls": 64}])
    assert nodes["skill", "api_client"] == {"description": "The API.", "aliases": ["aria-api-client", "skill aria-api-client"]}
    assert links[("agent", "DevOps"), "uses", ("skill", "api_client")]["calls"] == 40
    assert links[("agent", "DevOps"), "reports_to", ("agent", "Aria")] == {}
    assert len(links) == 2 and ("skill", "list_artifacts") not in nodes


def test_tickets_of_one_experiment_become_one_node_about_its_themes():
    nodes, links = graph(tickets=[
        ticket("Consolidate EXP-055 and EXP-028 goals", "blocked"),
        ticket("EXP-055: Fallback for semantic search"), ticket("exp-055 Phase 2: vector health check")])
    assert nodes["experiment", "EXP-055"] == {
        "title": "Fallback for semantic search", "tickets": 3, "done": 2, "first": "2026-12-03", "last": "2026-12-03"}
    assert links[("experiment", "EXP-055"), "about", ("theme", "Semantic search")] == {"tickets": 2}
    assert links[("experiment", "EXP-028"), "related_to", ("experiment", "EXP-055")] == {"tickets_naming_both": 1}
    assert links[("agent", "Aria"), "works_on", ("theme", "Semantic search")] == {"tickets": 2}


def test_every_node_has_a_link():
    nodes, links = graph(
        tickets=[ticket("EXP-040: Something else entirely"), ticket("Learn Python")],
        jobs=[{"id": "work_cycle", "name": "work_cycle", "agent_id": "aria", "schedule": "15m"},
              {"id": "gone", "name": "gone", "agent_id": "deleted-agent", "schedule": "1h"}],
        models=[{"model": "trinity", "provider": "openrouter", "calls": 900}, {"model": "tried once", "provider": "x", "calls": 1}],
        posts=[{"platform": "moltbook", "posts": 213}, {"platform": "moltbook_draft", "posts": 1}])
    joined = {end for start, _, target in links for end in (start, target)}
    assert set(nodes) - {("agent", "DevOps")} <= joined
    assert {name for kind, name in nodes if kind in ("job", "model", "platform")} == {"work cycle", "trinity", "OpenRouter", "Moltbook"}
