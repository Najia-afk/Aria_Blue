"""
Flow API (PKG 14-V) — who talked to whom, and what moved through the layers, in one answer.

    GET /flow               the nodes of the architecture and the edges between them; each edge carries
                            the count of what moved along it in the period and says what it counts
    GET /flow/trace         one item followed through every layer, both ways (16-T): measured steps from the
                            stored rows with their counts, declared steps from the code with none
    GET /flow/node/{id}     the inside of one node (14-Z): what a page draws under it when it is opened
                            and the figures of its panel, from the stored rows and the registries the
                            API already reads (the agent list, the skill manifests, the model catalog,
                            the application's routes)

A pure read computed here from the stored rows in a few grouped queries: no model call, nothing
written, no store of its own. A source that cannot be read gives ``null`` on its edges and is
named in ``unavailable``; the rest of the answer stands. The period, the periods a page offers
the rows of a breakdown, the children of an open node, the rows of a panel and the page a node
leads to are those of the workspace catalog (section `flow`).
"""
import json
import logging
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.routing import APIRoute
from sqlalchemy import String, cast, column, func, literal, or_, select, table, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

import declared_map as declared_code
from aria_engine import allowance, recall_policy
from aria_engine import runs as engine_runs
from aria_engine.telemetry import PROVIDER_REQUEST_KINDS
from aria_models import workspace as workspace_catalog
from db.models import (
    ActivityLog, AgentSession, EngineChatMessage, EngineChatMessageArchive, EngineChatSession, EngineChatSessionArchive, EngineCronJob, EngineRun, Goal, HeartbeatLog,
    ImprovementProposal, KnowledgeEntity, KnowledgeRelation, LessonLearned, Memory, ModelUsage, RecallLog,
    SemanticMemory, SessionMessage, SkillInvocation, SocialPost, Thought, Ticket, TicketEvent, TicketQueueEntry,
    TicketRun, WebsiteSource, WorkingMemory,
)
from deps import SESSION_STARTER_KEY, get_db

logger = logging.getLogger("aria.api.flow")
router = APIRouter(tags=["Flow"])

_FLOW = workspace_catalog.value("flow")
# What went out, as the brief digest names it: a post on one of these platforms is a post sent.
_PUBLISHED = workspace_catalog.value("digests", "brief")["published_platforms"]

# The layers in the order a page draws them: who starts work, then the architecture's own from
# the agents down to the database. The models are beside them, not one of them.
LAYERS = (
    ("operator", "Operator"), ("engine", "Engine"), ("agents", "Agents"), ("skills", "Skills"),
    ("api_client", "API client"), ("api", "API"), ("orm", "ORM"), ("database", "Database"),
)
OUTSIDE_LAYER = ("models", "Models")

# The stores of the database by group, each table by the column that holds when a row was
# created. Written here and nowhere else: the nodes, the write counts and the page come from it.
STORE_GROUPS = (
    ("memory", "Memory", (
        Memory.created_at, SemanticMemory.created_at, WorkingMemory.created_at, Thought.created_at,
        KnowledgeEntity.created_at, KnowledgeRelation.created_at, LessonLearned.created_at)),
    ("tickets_goals", "Tickets and goals", (
        Ticket.created_at, TicketEvent.created_at, TicketRun.started_at, TicketQueueEntry.created_at,
        Goal.created_at, ImprovementProposal.created_at)),
    ("sessions", "Sessions", (
        EngineChatSession.created_at, EngineChatMessage.created_at, EngineRun.started_at,
        AgentSession.started_at, SessionMessage.created_at)),
    ("usage", "Usage", (
        ModelUsage.created_at, SkillInvocation.created_at, ActivityLog.created_at, RecallLog.created_at,
        HeartbeatLog.created_at)),
    ("social", "Social", (SocialPost.posted_at, WebsiteSource.created_at)),
)

# The kinds of an edge: its name on a line, the heading of its lines in a table and, once, what
# they count. A page gives each its colour.
KINDS = (
    ("chat", "Operator's chat", "Operator's chat", "Provider requests made for the operator's chat."),
    ("schedule", "Scheduled run", "Scheduled runs",
     "Runs of scheduled jobs the scheduler started for an agent. A skipped cycle was not started and is not counted."),
    ("delegation", "Delegation", "Delegations", "Sessions a session of the first agent started for the second."),
    ("tool", "Tool call", "Tool calls",
     "Tool calls as stored. From Skills on they stand for the requests to the API, which are not stored."),
    ("model", "Provider request", "Provider requests", "Requests the gateway sent to a provider."),
    ("embedding", "Embedding", "Embeddings", "Queries of semantic recalls, embedded by the local model or answered from its cache."),
    ("recall", "Recall", "Recalls", "Recalls that searched. One that was off by policy is not counted."),
    ("write", "Rows written", "Rows written", "Rows created in the period, by the creation time of each table."),
    ("post", "Post sent", "Posts", "Posts sent on the platforms of the brief digest."),
    ("ticket", "Ticket queued", "Tickets queued", "Tickets an agent queued for the executor."),
    ("result", "Executor result", "Executor results", "Results of the executor an agent handed in."),
)
# The nodes with an inside a page can draw under them; an agent has one when it has sub-agents.
OPENS = frozenset({"engine", "skills", "api", "gateway", "provider"})
OTHER_AGENTS = "agent:other"
_SEARCHED = (recall_policy.SENT, recall_policy.NOTHING)
NOTE = (
    "Every count is the rows of the period in the table its edge names, counted by the API without a model. "
    "null: the source could not be read. Requests of api_client to the API are not stored: the edges between "
    "the skills and the API carry the tool calls."
)


def _table(column) -> str:
    return column.class_.__table__.fullname


def _store(key: str) -> str:
    return f"store:{key}"


class _Source:
    """The grouped reads of one answer. A read that fails gives None, and its name goes to ``unavailable``."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.unavailable: list[str] = []

    async def rows(self, name: str, stmt) -> list[tuple] | None:
        try:
            return [tuple(row) for row in (await self.db.execute(stmt)).all()]
        except Exception as exc:  # a table that is not there yet, a database that does not answer
            logger.warning("flow: %s could not be read: %s", name, exc)
            self.unavailable.append(name)
            await self._start_over()
            return None

    async def _start_over(self) -> None:
        """The next read gets a transaction of its own: PostgreSQL refuses every statement after a failed one."""
        try:
            await self.db.rollback()
        except Exception as exc:
            logger.debug("flow: no rollback: %s", exc)


class _Agents:
    """The agent nodes. An agent id the list does not hold, and every id when there is no list, is one node."""

    def __init__(self, listed: list[dict] | None):
        self.listed = listed
        self.ids = {agent["agent_id"] for agent in listed or []}
        self.other = listed is None
        # Rows of the period that name no listed agent, by the id they name ("none": no id).
        self.unlisted: Counter = Counter()

    def node(self, agent_id, count: int = 0) -> str:
        if agent_id in self.ids:
            return f"agent:{agent_id}"
        self.other = True
        self.unlisted[_name(agent_id)] += int(count)
        return OTHER_AGENTS

    def parent(self, agent: dict) -> str | None:
        """The node of the agent's parent as the agent list holds it; None for an agent without one."""
        parent = agent.get("parent_agent_id")
        return f"agent:{parent}" if parent in self.ids and parent != agent["agent_id"] else None

    def name(self, agent_id) -> str:
        agent = next((agent for agent in self.listed or [] if agent["agent_id"] == agent_id), None)
        return _name(agent_id) if agent is None else agent.get("display_name") or agent["agent_id"]

    def listed_nodes(self) -> list[str]:
        return [f"agent:{agent['agent_id']}" for agent in self.listed] if self.listed is not None else [OTHER_AGENTS]

    def nodes(self) -> list[dict]:
        parents = {self.parent(agent) for agent in self.listed or []}
        nodes = [{
            "id": f"agent:{agent['agent_id']}", "layer": "agents", "role": "agent",
            "label": agent.get("display_name") or agent["agent_id"], "sub": agent.get("focus_type") or "",
            "isolated": bool(agent.get("isolated")), "delegable": bool(agent.get("delegable")),
            "parent": self.parent(agent), "opens": f"agent:{agent['agent_id']}" in parents,
        } for agent in self.listed or []]
        if self.other:
            nodes.append({"id": OTHER_AGENTS, "layer": "agents", "role": "agent", **self.other_words(),
                          "isolated": False, "delegable": False, "parent": None, "opens": False})
        return nodes

    def other_words(self) -> dict:
        """The node of the rows that name no listed agent: drawn only when such a row exists, with its count."""
        count = sum(self.unlisted.values())
        if self.listed is None:
            return {"label": "Agents", "sub": "the agent list is not available", "count": count}
        return {"label": "No agent recorded", "sub": f"{count} rows of the period", "count": count}


async def agent_list() -> list[dict] | None:
    """The agents as GET /engine/agents serves them, each with the parent its row of
    aria_engine.agent_state holds; None when the list cannot be read."""
    try:
        from routers.engine_agents import _served, get_loaded_pool, get_pool

        pool = await get_loaded_pool(get_pool())
        return [{**_served(agent).model_dump(), "parent_agent_id": agent.get("parent_agent_id")}
                for agent in pool.get_status()["agents"]]
    except Exception as exc:
        logger.warning("flow: the agent list could not be read: %s", exc)
        return None


def _parts(counts: dict | None) -> list[dict]:
    """The largest rows of a breakdown, largest first; what is left is one row."""
    ordered = sorted((counts or {}).items(), key=lambda item: (-item[1], item[0]))
    kept, rest = ordered[:_FLOW["parts"]], ordered[_FLOW["parts"]:]
    other = [{"label": "other", "count": sum(count for _, count in rest)}] if rest else []
    return [{"label": label, "count": count} for label, count in kept] + other


def _edge(source: str, target: str, kind: str, parts: dict | None, what: str, count=...) -> dict:
    """One edge. Its count is the sum of its breakdown unless one is given; None stays None."""
    if count is ...:
        count = None if parts is None else sum(parts.values())
    return {"id": f"{kind}:{source}>{target}", "source": source, "target": target, "kind": kind,
            "count": count, "what": what, "parts": _parts(parts)}


def _name(value) -> str:
    return "none" if value is None else str(value)


def _by(rows: list[tuple] | None, index: int) -> Counter | None:
    """The counts of grouped rows by their column ``index``; the count is the last column."""
    if rows is None:
        return None
    counted: Counter = Counter()
    for row in rows:
        counted[_name(row[index])] += int(row[-1])
    return counted


def _by_agent(agents: _Agents, rows: list[tuple] | None) -> dict:
    """{agent node: its breakdown} of rows (agent id, part, count). Every listed agent has an entry."""
    if rows is None:
        return {node: None for node in agents.listed_nodes()}
    counted = {node: Counter() for node in agents.listed_nodes()}
    for agent_id, part, count in rows:
        counted.setdefault(agents.node(agent_id, count), Counter())[_name(part)] += int(count)
    return counted


def _grouped(columns, *where):
    return select(*columns, func.count()).where(*where).group_by(*columns)


async def _schedule_edges(source: _Source, since: datetime, agents: _Agents) -> list[dict]:
    rows = await source.rows("scheduled runs", _grouped(
        (EngineRun.agent_id, EngineRun.outcome), EngineRun.kind == engine_runs.CRON, EngineRun.started_at >= since,
        EngineRun.outcome.is_distinct_from(engine_runs.SKIPPED)))
    what = ("Runs of scheduled jobs the scheduler started for this agent, by outcome (aria_engine.runs, kind "
            f"{engine_runs.CRON}; none: still open). A skipped cycle was not started and is not counted.")
    return [_edge("engine", node, "schedule", parts, what) for node, parts in _by_agent(agents, rows).items()]


def _delegations(since: datetime):
    child, parent = EngineChatSession, aliased(EngineChatSession)
    starter = child.metadata_json[SESSION_STARTER_KEY].astext
    return (select(parent.agent_id, child.agent_id, func.count())
            .select_from(child).outerjoin(parent, cast(parent.id, String) == starter)
            .where(child.created_at >= since, starter.isnot(None))
            .group_by(parent.agent_id, child.agent_id))


async def _delegation_edges(source: _Source, since: datetime, agents: _Agents) -> list[dict]:
    rows = await source.rows("delegations", _delegations(since))
    what = ("Sessions a session of the first agent started for the second (aria_engine.chat_sessions that name "
            "their starter). A starter that is archived counts under other agents.")
    pairs: dict = {}
    for starter, started, count in rows or []:
        pairs.setdefault((agents.node(starter, count), agents.node(started, count)), Counter())[_name(started)] += int(count)
    return [_edge(a, b, "delegation", parts, what) for (a, b), parts in pairs.items()]


async def _tool_edges(source: _Source, since: datetime, agents: _Agents) -> list[dict]:
    rows = await source.rows("tool calls", _grouped(
        (SkillInvocation.agent_id, SkillInvocation.skill_name), SkillInvocation.created_at >= since))
    by_skill = _by(rows, 1)
    through = ("Tool calls of all agents, by skill (aria_data.skill_invocations). A call reaches the API through "
               "api_client; the requests themselves are not stored, so this is the calls, not the requests.")
    return [
        *[_edge(node, "skills", "tool", parts, "Tool calls this agent made, by skill (aria_data.skill_invocations).")
          for node, parts in _by_agent(agents, rows).items()],
        _edge("skills", "api_client", "tool", by_skill, through),
        _edge("api_client", "api", "tool", by_skill, through),
    ]


async def _model_edges(source: _Source, since: datetime) -> list[dict]:
    rows = await source.rows("provider requests", _grouped(
        (ModelUsage.request_class, ModelUsage.provider), ModelUsage.created_at >= since,
        ModelUsage.call_kind.in_(sorted(PROVIDER_REQUEST_KINDS))))
    by_class, by_provider = _by(rows, 0), _by(rows, 1)
    table = "aria_data.model_usage, the call kinds of a provider request"
    return [
        _edge("operator", "engine", "chat", None,
              f"Provider requests made for the operator's chat ({table}, request class {allowance.OPERATOR_CHAT}).",
              count=None if by_class is None else by_class.get(allowance.OPERATOR_CHAT, 0)),
        _edge("engine", "gateway", "model", by_class, f"Provider requests, by request class ({table})."),
        _edge("gateway", "provider", "model", by_provider, f"Provider requests, by provider ({table})."),
    ]


async def _recall_edges(source: _Source, since: datetime) -> list[dict]:
    rows = await source.rows("recalls", _grouped((RecallLog.kind, RecallLog.outcome), RecallLog.created_at >= since))
    searched = None if rows is None else [row for row in rows if row[1] in _SEARCHED]
    of_kind = lambda kind: None if searched is None else _by([row for row in searched if row[0] == kind], 1)  # noqa: E731
    counted = (f"aria_engine.recall_log, outcome {' or '.join(_SEARCHED)}; a recall that was off by policy or "
               "kept from an isolated agent did not search and is not counted")
    return [
        _edge("engine", "embedding", "embedding", of_kind(recall_policy.SEMANTIC),
              f"Queries of semantic recalls: each is embedded by the local model or answered from its cache ({counted}). "
              "Embeddings made when a memory is stored are not here."),
        _edge("engine", _store("memory"), "recall", of_kind(recall_policy.SEMANTIC),
              f"Semantic recalls that searched her memories, by outcome ({counted})."),
        _edge("engine", _store("sessions"), "recall", of_kind(recall_policy.ARCHIVE),
              f"Recalls that searched the archived conversations, by outcome ({counted})."),
    ]


def _created(column, since: datetime):
    table = column.class_.__table__
    return select(literal(table.fullname), func.count()).select_from(table).where(column >= since)


async def _write_edges(source: _Source, since: datetime) -> list[dict]:
    edges, total = [], Counter()
    for key, label, columns in STORE_GROUPS:
        rows = await source.rows(f"rows written: {label}", union_all(*(_created(column, since) for column in columns)))
        parts = _by(rows, 0)
        total = None if parts is None or total is None else total + Counter({label: sum(parts.values())})
        edges.append(_edge("orm", _store(key), "write", parts, f"Rows created in the period in the tables of {label}, by table."))
    whole = _edge("api", "orm", "write", total, "Rows created in the period in all store groups, by group.")
    return [whole, *edges]


async def _post_edges(source: _Source, since: datetime) -> list[dict]:
    rows = await source.rows("posts sent", _grouped(
        (SocialPost.platform,), SocialPost.posted_at >= since, SocialPost.platform.in_(_PUBLISHED)))
    what = (f"Posts sent, by platform (aria_data.social_posts on {', '.join(_PUBLISHED)}). "
            "What readers answered is not counted.")
    return [_edge("api", _store("social"), "post", _by(rows, 0), what)]


async def _ticket_edges(source: _Source, since: datetime, agents: _Agents) -> list[dict]:
    queued = await source.rows("tickets queued", _grouped((TicketQueueEntry.queued_by,), TicketQueueEntry.created_at >= since))
    results = await source.rows("executor results", _grouped(
        (TicketQueueEntry.agent_id,), TicketQueueEntry.ended_at >= since, TicketQueueEntry.result_event_id.isnot(None)))
    families = (
        ("ticket", queued, "Tickets this agent queued for the executor (aria_data.ticket_queue, rows created)."),
        ("result", results, "Executor results this agent handed in (aria_data.ticket_queue, rows that ended with a result)."),
    )
    edges = []
    for kind, rows, what in families:
        by_node: Counter = Counter()
        for agent_id, count in rows or []:
            by_node[agents.node(agent_id, count)] += int(count)
        edges.extend(_edge(node, _store("tickets_goals"), kind, None, what, count=count) for node, count in by_node.items())
    return edges


def _nodes(agents: _Agents) -> list[dict]:
    def one(node_id, layer, label, sub, **more):
        return {"id": node_id, "layer": layer, "role": node_id, "label": label, "sub": sub, "opens": node_id in OPENS, **more}

    stores = [{"id": _store(key), "layer": "database", "role": "store", "label": label,
               "sub": f"{len(columns)} tables", "tables": [_table(column) for column in columns], "opens": True}
              for key, label, columns in STORE_GROUPS]
    return [
        one("operator", "operator", "Operator", "dashboard, chat"),
        one("engine", "engine", "Engine", "scheduler, sessions"),
        *agents.nodes(),
        one("skills", "skills", "Skills", "tools of the agents"),
        one("api_client", "api_client", "API client", "how every skill reaches the API"),
        one("api", "api", "API", "FastAPI routes"),
        one("orm", "orm", "ORM", "SQLAlchemy models"),
        *stores,
        one("embedding", OUTSIDE_LAYER[0], "Embeddings", "local model"),
        one("gateway", OUTSIDE_LAYER[0], "Model gateway", "every model call"),
        one("provider", OUTSIDE_LAYER[0], "Provider", "answers requests"),
    ]


def _period(minutes: int | None) -> tuple[int, datetime, datetime]:
    """The period of an answer: its minutes within the catalog's maximum, its start and its end (now)."""
    minutes = min(minutes or _FLOW["default_minutes"], _FLOW["max_minutes"])
    until = datetime.now(timezone.utc)
    return minutes, until - timedelta(minutes=minutes), until


@router.get("/flow")
async def flow(
    minutes: int | None = Query(None, ge=1, description="Length of the period in minutes, ending now."),
    db: AsyncSession = Depends(get_db),
    listed: list | None = Depends(agent_list),
):
    """The architecture as nodes and edges, each edge with what moved along it in the last ``minutes``
    minutes (the catalog's default and maximum apply)."""
    minutes, since, until = _period(minutes)
    source, agents = _Source(db), _Agents(listed)
    edges = [
        *await _model_edges(source, since),
        *await _schedule_edges(source, since, agents),
        *await _delegation_edges(source, since, agents),
        *await _tool_edges(source, since, agents),
        *await _write_edges(source, since),
        *await _recall_edges(source, since),
        *await _post_edges(source, since),
        *await _ticket_edges(source, since, agents),
    ]
    return {
        "period": {"minutes": minutes, "since": since.isoformat(), "until": until.isoformat()},
        "periods": _FLOW["periods"],
        "refresh_seconds": _FLOW["refresh_seconds"],
        "layers": [*({"key": key, "label": label} for key, label in LAYERS),
                   {"key": OUTSIDE_LAYER[0], "label": OUTSIDE_LAYER[1], "outside": True}],
        "kinds": [{"key": key, "label": label, "heading": heading, "what": what} for key, label, heading, what in KINDS],
        "nodes": _nodes(agents),
        "edges": edges,
        "unavailable": [*([] if listed is not None else ["the agent list"]), *source.unavailable],
        "note": NOTE,
    }


# ── The inside of one node (14-Z) ────────────────────────────────────────────────────────────────

def skill_registry() -> list[dict] | None:
    """The skills as their manifests declare them, in the folders GET /skills reads: name, layer and
    the names of the tools; None when the folders cannot be read."""
    try:
        import json

        from routers.skills import _get_known_skills, _skills_root

        def tools(name: str) -> list[str] | None:
            try:
                declared = json.loads((_skills_root() / name / "skill.json").read_text(encoding="utf-8")).get("tools")
                return [tool["name"] for tool in declared or [] if isinstance(tool, dict) and tool.get("name")]
            except Exception:
                return None

        return [{"name": name, "layer": layer, "tools": tools(name)} for name, layer in _get_known_skills()]
    except Exception as exc:
        logger.warning("flow: the skill registry could not be read: %s", exc)
        return None


def model_names() -> dict | None:
    """{model id: its name} as the model catalog gives them (the reader of GET /models/config)."""
    try:
        from routers.models_config import _load_catalog

        return {key: entry.get("name") or key for key, entry in (_load_catalog().get("models") or {}).items()}
    except Exception as exc:
        logger.warning("flow: the model catalog could not be read: %s", exc)
        return None


def _figure(label: str, value, **more) -> dict:
    return {"label": label, "value": value, **more}


def _row(label, **more) -> dict:
    return {"label": _name(label), **more}


def _group(key: str, label: str, what: str, rows: list[dict] | None) -> dict:
    """One list of a node's panel, bounded by the catalog; ``rows`` None: its source could not be read."""
    kept = None if rows is None else rows[:_FLOW["rows"]]
    return {"key": key, "label": label, "what": what, "rows": kept, "more": 0 if rows is None else len(rows) - len(kept)}


def _child(node_id: str, label, sub: str, count, **more) -> dict:
    return {"id": node_id, "label": _name(label), "sub": sub, "count": count, **more}


def _calls(rows: list[tuple] | None, index: int = 0) -> dict | None:
    """{name: [calls, failures]} of grouped rows (..., success, count), by their column ``index``."""
    if rows is None:
        return None
    counted: dict = {}
    for row in rows:
        pair = counted.setdefault(_name(row[index]), [0, 0])
        pair[0] += int(row[-1])
        pair[1] += int(row[-1]) if row[-2] is False else 0
    return counted


def _total(counted, index: int = 0):
    return None if counted is None else sum(pair[index] for pair in counted.values())


def _busiest(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda row: (-(row.get("count") or 0), row["label"]))


def _iso(moment) -> str | None:
    return moment.isoformat() if isinstance(moment, datetime) else moment or None


def _holders(agents: _Agents) -> dict:
    """{skill: the names of the agents whose row lists it}, from the agent list."""
    held: dict = {}
    for agent in agents.listed or []:
        for skill in agent.get("skills") or []:
            held.setdefault(skill, []).append(agents.name(agent["agent_id"]))
    return held


def _tool_calls(*columns, where=()):
    return _grouped((*columns, SkillInvocation.success), *where)


NEVER = "never"


def _newest(column, *where):
    return select(func.max(column)).where(*where)


async def _last_activity(agent_id: str, source: _Source) -> str | None:
    """The newest moment stored for an agent: of its sessions, live and archived, and of its tool
    calls. The pool's own figure is not read: it stands still while the agent works. None: neither
    could be read. NEVER: what could be read holds nothing of the agent."""
    sessions = await source.rows("the agent's sessions", union_all(
        _newest(EngineChatSession.updated_at, EngineChatSession.agent_id == agent_id),
        _newest(EngineChatSessionArchive.updated_at, EngineChatSessionArchive.agent_id == agent_id)))
    calls = await source.rows("the agent's tool calls", _newest(SkillInvocation.created_at, SkillInvocation.agent_id == agent_id))
    if sessions is None and calls is None:
        return None
    moments = [moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
               for moment, *_ in [*(sessions or []), *(calls or [])] if isinstance(moment, datetime)]
    return max(moments).isoformat() if moments else NEVER


async def _agent_inside(node_id: str, source: _Source, since: datetime, agents: _Agents) -> dict | None:
    agent = next((agent for agent in agents.listed or [] if f"agent:{agent['agent_id']}" == node_id), None)
    if agent is None:
        return await _unlisted_inside(source, since, agents) if node_id == OTHER_AGENTS else None
    agent_id = agent["agent_id"]
    calls = _calls(await source.rows("tool calls", _tool_calls(
        SkillInvocation.skill_name, where=(SkillInvocation.agent_id == agent_id, SkillInvocation.created_at >= since))))
    pairs = await source.rows("delegations", _delegations(since))
    sessions = _by(await source.rows("sessions", _grouped(
        (EngineChatSession.session_type,), EngineChatSession.agent_id == agent_id, EngineChatSession.created_at >= since)), 0)
    last = await _last_activity(agent_id, source)
    subs = [other for other in agents.listed if agents.parent(other) == node_id]
    held = list(agent.get("skills") or [])
    skills = [_row(name, node=f"skill:{name}", count=None if calls is None else calls.get(name, [0, 0])[0],
                   failures=None if calls is None else calls.get(name, [0, 0])[1],
                   **({} if name in held else {"sub": "called, not in its list"}))
              for name in [*held, *sorted(set(calls or {}) - set(held))]]
    to = None if pairs is None else [_row(agents.name(started), node=agents.node(started), count=int(count))
                                     for starter, started, count in pairs if starter == agent_id]
    by = None if pairs is None else [_row(agents.name(starter) if starter else "an archived session", count=int(count),
                                          **({"node": agents.node(starter)} if starter else {}))
                                     for starter, started, count in pairs if started == agent_id]
    return {
        "kind": "agent", "label": agents.name(agent_id),
        "sub": " · ".join(filter(None, ["isolated" if agent.get("isolated") else "", agent.get("focus_type") or ""])),
        "figures": [
            _figure("Model", agent.get("model") or None), _figure("State", agent.get("status") or None),
            _figure("Last activity", last, time=last not in (None, NEVER)),
            _figure("Sub-agents", len(subs)), _figure("Sessions of the period", None if sessions is None else sum(sessions.values())),
            _figure("Tool calls of the period", _total(calls)), _figure("Failed tool calls", _total(calls, 1)),
        ],
        "groups": [
            _group("sub_agents", "Sub-agents", "Agents whose parent is this agent (aria_engine.agent_state).",
                   [_row(agents.name(other["agent_id"]), node=f"agent:{other['agent_id']}", sub=other.get("focus_type") or "") for other in subs]),
            _group("delegated_to", "Delegated to", "Sessions its sessions started for another agent in the period.", to and _busiest(to)),
            _group("delegated_by", "Delegated by", "Sessions another agent's session started for it in the period.", by and _busiest(by)),
            _group("skills", "Skills", "The skills its row lists, with its tool calls and failures of the period "
                   "(aria_data.skill_invocations).", skills),
            _group("sessions", "Sessions of the period", "Its sessions created in the period, by kind (aria_engine.chat_sessions).",
                   None if sessions is None else _busiest([_row(kind, count=count) for kind, count in sessions.items()])),
        ],
        "children": [], "edges": [],
    }


async def _unlisted_inside(source: _Source, since: datetime, agents: _Agents) -> dict:
    """The tool calls of the period that name no listed agent, by skill and by the id they name."""
    ids = sorted(agents.ids)
    nobody = [or_(SkillInvocation.agent_id.is_(None), SkillInvocation.agent_id.notin_(ids))] if ids else []
    rows = await source.rows("tool calls", _grouped(
        (SkillInvocation.agent_id, SkillInvocation.skill_name), SkillInvocation.created_at >= since, *nobody))
    by_skill, by_id = _by(rows, 1), _by(rows, 0)
    listed = lambda counted: None if counted is None else _busiest([_row(name, count=count) for name, count in counted.items()])  # noqa: E731
    return {
        "kind": "agent", **{key: value for key, value in agents.other_words().items() if key != "count"},
        "figures": [_figure("Tool calls of the period", None if by_skill is None else sum(by_skill.values()))],
        "groups": [
            _group("skills", "By skill", "Tool calls of the period whose row names no agent of the agent list "
                   "(aria_data.skill_invocations).", listed(by_skill)),
            _group("ids", "By the id the row names", "none: the row holds no agent id.", listed(by_id)),
        ],
        "children": [], "edges": [],
    }


async def _skills_inside(source: _Source, since: datetime, agents: _Agents) -> dict:
    registry = skill_registry()
    if registry is None:
        source.unavailable.append("the skill registry")
    rows = await source.rows("tool calls", _tool_calls(
        SkillInvocation.agent_id, SkillInvocation.skill_name, where=(SkillInvocation.created_at >= since,)))
    calls, declared, holders = _calls(rows, 1), {skill["name"]: skill for skill in registry or []}, _holders(agents)

    def one(name: str) -> dict:
        skill, pair = declared.get(name, {}), None if calls is None else calls.get(name, [0, 0])
        tools, held = skill.get("tools"), holders.get(name, [])
        words = [skill.get("layer") or "", "" if tools is None else f"{len(tools)} tools", f"held by {len(held)}"]
        return _row(name, node=f"skill:{name}", count=pair and pair[0], failures=pair and pair[1],
                    sub=" · ".join(filter(None, words)), layer=skill.get("layer"),
                    tools=None if tools is None else len(tools), agents=held)

    skills = _busiest([one(name) for name in sorted(set(declared) | set(calls or {}))])
    by_pair: Counter = Counter()
    for agent_id, skill, _, count in rows or []:
        by_pair[agents.node(agent_id), _name(skill)] += int(count)
    what = "Tool calls this agent made with this skill (aria_data.skill_invocations)."
    return {
        "kind": "skills", "label": "Skills", "sub": "tools of the agents",
        "figures": [
            _figure("Skills", None if registry is None else len(registry)), _figure("Called in the period", None if calls is None else len(calls)),
            _figure("Tool calls of the period", _total(calls)), _figure("Failed tool calls", _total(calls, 1)),
        ],
        "groups": [_group("skills", "Skills", "Each skill of the manifests (aria_skills/*/skill.json): layer, tools, agents whose row "
                          "lists it, with its tool calls and failures of the period (aria_data.skill_invocations).",
                          None if registry is None and calls is None else skills)],
        # Every skill, what moved first (16-T): a skill no row of the period names is drawn too, as idle.
        "children": [_child(row["node"], row["label"], "not available" if row["count"] is None else f"{row['count']} calls",
                            row["count"], role="skill", read=True) for row in skills],
        "edges": [_edge(node, f"skill:{skill}", "tool", None, what, count=count) for (node, skill), count in by_pair.items()],
    }


async def _skill_inside(name: str, source: _Source, since: datetime, agents: _Agents) -> dict | None:
    registry = skill_registry()
    if registry is None:
        source.unavailable.append("the skill registry")
    skill = next((skill for skill in registry or [] if skill["name"] == name), None)
    calls = _calls(await source.rows("tool calls", _tool_calls(
        SkillInvocation.tool_name, where=(SkillInvocation.skill_name == name, SkillInvocation.created_at >= since))))
    if skill is None and not calls:
        return None
    declared, held = (skill or {}).get("tools"), _holders(agents).get(name, [])
    tools = [_row(tool, count=None if calls is None else calls.get(tool, [0, 0])[0],
                  failures=None if calls is None else calls.get(tool, [0, 0])[1],
                  **({} if declared is None or tool in declared else {"sub": "called, not in its manifest"}))
             for tool in [*(declared or []), *sorted(set(calls or {}) - set(declared or []))]]
    return {
        "kind": "skill", "label": name, "sub": (skill or {}).get("layer") or "",
        "figures": [
            _figure("Layer", (skill or {}).get("layer")), _figure("Tools", None if declared is None else len(declared)),
            _figure("Tool calls of the period", _total(calls)), _figure("Failed tool calls", _total(calls, 1)),
        ],
        "groups": [
            _group("tools", "Tools", "The tools of its manifest, with their calls and failures of the period "
                   "(aria_data.skill_invocations).", _busiest(tools)),
            _group("agents", "Agents that hold it", "Agents whose row lists the skill (aria_engine.agent_state).",
                   [_row(agent) for agent in held]),
        ],
        # The tools that were called, busiest first: what the panel of a pressed skill lists first.
        "children": [_child(f"tool:{name}:{row['label']}", row["label"], f"{row['count']} calls", row["count"],
                            role="tool", failures=row["failures"]) for row in _busiest(tools) if row["count"]],
        "edges": [],
    }


async def _engine_inside(source: _Source, agents: _Agents, since: datetime) -> dict:
    jobs = await source.rows("scheduled jobs", select(
        EngineCronJob.id, EngineCronJob.name, EngineCronJob.agent_id, EngineCronJob.enabled,
        EngineCronJob.last_run_at, EngineCronJob.last_status))
    # The runs of each job in the period: a job without one is idle (16-T).
    ran = _by(await source.rows("scheduled runs", _grouped(
        (EngineRun.job_id,), EngineRun.kind == engine_runs.CRON, EngineRun.started_at >= since,
        EngineRun.outcome.is_distinct_from(engine_runs.SKIPPED))), 0)
    runs_of = lambda job: None if ran is None else ran.get(_name(job[0]), 0)  # noqa: E731
    runs = await source.rows("open runs", _grouped((EngineRun.agent_id, EngineRun.kind), EngineRun.ended_at.is_(None)))
    busy = None if agents.listed is None else [agent for agent in agents.listed if agent.get("current_session_id")]
    never = datetime.min.replace(tzinfo=timezone.utc)
    ordered = None if jobs is None else sorted(jobs, key=lambda job: (job[4] or never, str(job[1])), reverse=True)
    state = lambda job: " · ".join(["enabled" if job[3] else "disabled", job[5] or "never run"])  # noqa: E731
    return {
        "kind": "engine", "label": "Engine", "sub": "scheduler, sessions",
        "figures": [
            _figure("Scheduled jobs", None if jobs is None else len(jobs)),
            _figure("Enabled", None if jobs is None else sum(1 for job in jobs if job[3])),
            _figure("Sessions running now", None if busy is None else len(busy)),
            _figure("Runs open now", None if runs is None else sum(int(row[-1]) for row in runs)),
        ],
        "groups": [
            _group("jobs", "Scheduled jobs", "Each job with its agent, whether it is enabled, its last state and its last run "
                   "(aria_engine.cron_jobs).", None if ordered is None else [
                       _row(job[1] or job[0], sub=f"{agents.name(job[2])} · {state(job)}", time=_iso(job[4])) for job in ordered]),
            _group("running", "Sessions running now", "Agents the engine holds with a session of their own at this moment (the agent list).",
                   None if busy is None else [_row(agents.name(agent["agent_id"]), node=f"agent:{agent['agent_id']}",
                                                   sub=agent.get("status") or "") for agent in busy]),
            _group("runs", "Runs open now", "Runs without an end, by agent and kind (aria_engine.runs).",
                   None if runs is None else _busiest([_row(f"{agents.name(agent_id)} · {_name(kind)}", count=int(count))
                                                       for agent_id, kind, count in runs])),
        ],
        "children": [_child(f"job:{job[0]}", job[1] or job[0], state(job), runs_of(job), role="job")
                     for job in sorted(ordered or [], key=lambda job: -(runs_of(job) or 0))],
        "edges": [],
    }


def _usage(since: datetime):
    return (select(ModelUsage.model, ModelUsage.provider, func.coalesce(func.sum(ModelUsage.input_tokens), 0),
                   func.coalesce(func.sum(ModelUsage.output_tokens), 0), func.count())
            .where(ModelUsage.created_at >= since, ModelUsage.call_kind.in_(sorted(PROVIDER_REQUEST_KINDS)))
            .group_by(ModelUsage.model, ModelUsage.provider))


async def _models_inside(node_id: str, source: _Source, since: datetime) -> dict:
    """The gateway by model, the provider by provider: requests and tokens of the period, as the usage rows name them."""
    names = model_names()
    if names is None:
        source.unavailable.append("the model catalog")
    rows = await source.rows("provider requests", _usage(since))
    by_model = node_id == "gateway"
    used: dict = {}
    for model, provider, tokens_in, tokens_out, count in rows or []:
        one = used.setdefault(_name(model if by_model else provider), {"count": 0, "in": 0, "out": 0, "with": set()})
        one["count"], one["in"], one["out"] = one["count"] + int(count), one["in"] + int(tokens_in), one["out"] + int(tokens_out)
        one["with"].add(_name(provider if by_model else model))
    listed = None if rows is None else _busiest([
        _row((names or {}).get(key, key) if by_model else key, count=one["count"], key=key, tokens_in=one["in"], tokens_out=one["out"],
             sub=f"{one['in']} tokens in · {one['out']} out · {', '.join(sorted(one['with']))}") for key, one in used.items()])
    prefix, feeder = ("model", "engine") if by_model else ("provider", "gateway")
    what = "Provider requests of the period (aria_data.model_usage, the call kinds of a provider request)."
    return {
        "kind": "models", "label": "Model gateway" if by_model else "Provider",
        "sub": "every model call" if by_model else "answers requests",
        "figures": [
            _figure("Models used" if by_model else "Providers used", None if rows is None else len(used)),
            _figure("Provider requests", None if rows is None else sum(one["count"] for one in used.values())),
            _figure("Tokens in", None if rows is None else sum(one["in"] for one in used.values())),
            _figure("Tokens out", None if rows is None else sum(one["out"] for one in used.values())),
            *([_figure("Models of the catalog", None if names is None else len(names))] if by_model else []),
        ],
        "groups": [_group("models" if by_model else "providers", "Models" if by_model else "Providers",
                          f"{what} A model is named as the catalog names it, else as its usage rows do.", listed)],
        "children": [_child(f"{prefix}:{row['key']}", row["label"], f"{row['count']} requests", row["count"], role=prefix)
                     for row in listed or []],
        "edges": [_edge(feeder, f"{prefix}:{row['key']}", "model", None, what, count=row["count"]) for row in listed or []],
    }


def _api_routes(routes) -> list:
    """The routes of the application's routers. An included router is held whole by a FastAPI that
    keeps it (``original_router``) and as its routes by one that copies them; a mount holds ``routes``."""
    found = []
    for route in routes:
        inner = getattr(getattr(route, "original_router", None), "routes", None) or getattr(route, "routes", None)
        found.extend([route] if isinstance(route, APIRoute) else _api_routes(inner or []))
    return found


def _api_inside(app) -> dict:
    """The routers of the application with their number of routes, read from the application itself."""
    counted: Counter = Counter(route.endpoint.__module__.rsplit(".", 1)[-1] for route in _api_routes(app.routes))
    routers = _busiest([_row(name, count=count) for name, count in counted.items()])
    return {
        "kind": "api", "label": "API", "sub": "FastAPI routes",
        "figures": [_figure("Routers", len(counted)), _figure("Routes", sum(counted.values()))],
        "groups": [_group("routers", "Routers", "The modules whose routes the application serves, with their number of routes.", routers)],
        "children": [_child(f"router:{row['label']}", row["label"], f"{row['count']} routes", None, role="router") for row in routers],
        "edges": [],
    }


def _estimates(schemas: list[str]):
    """The rows of each table as the database's own statistics estimate them: no table is counted."""
    return (select(column("schemaname"), column("relname"), column("n_live_tup"))
            .select_from(table("pg_stat_user_tables")).where(column("schemaname").in_(schemas)))


async def _store_inside(node_id: str, source: _Source, since: datetime) -> dict | None:
    group = next((group for group in STORE_GROUPS if _store(group[0]) == node_id), None)
    if group is None:
        return None
    _, label, columns = group
    written = _by(await source.rows(f"rows written: {label}", union_all(*(_created(column_, since) for column_ in columns))), 0)
    stats = await source.rows("row estimates", _estimates(sorted({column_.class_.__table__.schema for column_ in columns})))
    estimate = None if stats is None else {f"{schema}.{name}": int(rows) for schema, name, rows in stats}
    names = [_table(column_) for column_ in columns]
    about = lambda name: "estimate not available" if estimate is None or name not in estimate else f"about {estimate[name]} rows"  # noqa: E731
    tables = [_row(name, count=None if written is None else written.get(name, 0), sub=about(name),
                   estimate=None if estimate is None else estimate.get(name)) for name in names]
    what = "Rows created in this table in the period."
    return {
        "kind": "store", "label": label, "sub": f"{len(columns)} tables",
        "figures": [
            _figure("Tables", len(names)),
            _figure("Rows, estimated", None if estimate is None else sum(estimate.get(name, 0) for name in names)),
            _figure("Rows written in the period", None if written is None else sum(written.values())),
        ],
        "groups": [_group("tables", "Tables", "Each table with the rows the database's own statistics estimate "
                          "(pg_stat_user_tables, not a count) and the rows created in the period.", tables)],
        "children": [_child(f"table:{row['label']}", row["label"].split(".")[-1], f"{row['count']} written", row["count"], role="table")
                     for row in _busiest(tables) if row["count"] is not None],
        "edges": [_edge("orm", f"table:{row['label']}", "write", None, what, count=row["count"]) for row in tables if row["count"]],
    }


def _plain_inside(node_id: str, agents: _Agents) -> dict | None:
    """A node without an inside of its own: its words, and for the ORM the tables its models map."""
    node = next((node for node in _nodes(agents) if node["id"] == node_id and node["role"] == node_id), None)
    if node is None:
        return None
    figures = [_figure("Tables the models map", len(Memory.metadata.tables))] if node_id == "orm" else []
    return {"kind": node_id, "label": node["label"], "sub": node["sub"], "figures": figures, "groups": [], "children": [], "edges": []}


async def _inside(node_id: str, source: _Source, since: datetime, agents: _Agents, app) -> dict | None:
    if node_id.startswith("agent:"):
        return await _agent_inside(node_id, source, since, agents)
    if node_id == "skills":
        return await _skills_inside(source, since, agents)
    if node_id.startswith("skill:"):
        return await _skill_inside(node_id.split(":", 1)[1], source, since, agents)
    if node_id == "engine":
        return await _engine_inside(source, agents, since)
    if node_id in ("gateway", "provider"):
        return await _models_inside(node_id, source, since)
    if node_id == "api":
        return _api_inside(app)
    if node_id.startswith("store:"):
        return await _store_inside(node_id, source, since)
    return _plain_inside(node_id, agents)


def _drawn(inside: dict) -> dict:
    """The children a page draws under the open node, within the catalog's number, and the edges that reach them."""
    kept = inside["children"][:_FLOW["children"]]
    ids = {child["id"] for child in kept}
    # idle: the children with a count of the period that is 0, drawn or not: what "Hide idle" of a page hides.
    return {"children": kept, "more_children": len(inside["children"]) - len(kept),
            "idle": sum(1 for child in inside["children"] if child.get("count") == 0),
            "edges": [edge for edge in inside["edges"] if edge["target"] in ids and edge["count"]]}


@router.get("/flow/node/{node_id}")
async def flow_node(
    node_id: str,
    request: Request,
    minutes: int | None = Query(None, ge=1, description="Length of the period in minutes, ending now."),
    db: AsyncSession = Depends(get_db),
    listed: list | None = Depends(agent_list),
):
    """The inside of one node of GET /flow, or of a child this route named: what a page draws when the
    node is opened (``children``, ``edges``) and the figures and lists of its panel. 404: no such node."""
    minutes, since, until = _period(minutes)
    source, agents = _Source(db), _Agents(listed)
    inside = await _inside(node_id, source, since, agents, request.app)
    if inside is None:
        raise HTTPException(status_code=404, detail=f"No node '{node_id}' in the flow.")
    links = _FLOW["links"]
    return {
        "id": node_id,
        "period": {"minutes": minutes, "since": since.isoformat(), "until": until.isoformat()},
        **inside, **_drawn(inside),
        "link": links.get(node_id) or links.get(inside["kind"]),
        "unavailable": [*([] if listed is not None else ["the agent list"]), *source.unavailable],
    }


# ── The trace (16-T): one item followed through every layer, both ways ───────────────────────────

MEASURED, DECLARED = "measured", "declared"
# The two bases of a step. A page draws the first solid with its count, the second dashed with none.
BASES = (
    (MEASURED, "measured in the period",
     "Counted from stored rows of the period: runs, sessions, and the tool calls stored with their messages."),
    (DECLARED, "declared in the code",
     "Read from the code or a registry, not counted: which route a tool call reached and which table a request "
     "touched is stored nowhere."),
)
# The kinds of a step in the order of the layers: its words, the kind of line of GET /flow it is drawn as, the
# box its line passes through, and whether it is drawn back from its target (a read comes back from the database).
STEP_KINDS = (
    ("schedule", "Scheduled run", "schedule", None, False), ("delegation", "Delegation", "delegation", None, False),
    ("tool", "Tool call", "tool", None, False), ("holds", "Holds the skill", "tool", None, False),
    ("request", "Request to the API", "tool", "api_client", False),
    ("write", "Write: towards the database", "write", "orm", False), ("read", "Read: back from the database", "recall", "orm", True),
)
# The groups of a path in the order a page lists them, by the kind of their nodes.
PATH = (("job", "Jobs"), ("agent", "Agents"), ("tool", "Tools"), ("route", "Routes"), ("table", "Tables"))
BY_AGENT = "by agent and time"
SESSION_BASES = {MEASURED: "measured from the rows of this conversation"}
_TRACE = _FLOW["trace"]
TRACE_NOTE = (
    "A measured step is counted from stored rows of the period and carries its count. A declared step is read from "
    "the code and carries none: no request of a skill to the API is stored, so it says the code can go that way, "
    "not that anything went."
)
_WHAT = {
    "run": "Runs of this job the scheduler started for this agent (aria_engine.runs; a skipped cycle is not counted).",
    "delegation": "Sessions a session of the first agent started for the second (sessions that name their starter).",
    "tool": "Calls of this tool stored with the messages of the sessions (aria_engine.chat_messages and its archive).",
    "gone": "Calls of this tool by this agent between the start and the end of the runs (aria_data.skill_invocations). "
            "The messages of the session are gone and the row names the agent, not the session: this is by agent and time.",
    "holds": "The agent's row lists the skill of this tool (the agent list). Not a call.",
    "job": "The job is scheduled for this agent (aria_engine.cron_jobs). Not a run.",
    "request": "The tool's handler calls this route (read from the code of the skill). Requests are not stored.",
    "read": "The route's handler reads this table (read from the code of the router).",
    "write": "The route's handler writes this table (read from the code of the router).",
}
# Every turn of an agent asks the model through the gateway, where the allowance stands.
_TURN_GUARDS = ("allowance",)


def _consent_gate():
    """Whether the consent gate holds a tool, as the engine's registry decides it; None when it cannot be asked here."""
    try:
        from aria_engine.tool_registry import ToolRegistry

        return lambda name: ToolRegistry._is_high_impact(name)[0]
    except Exception as exc:
        logger.warning("flow: the consent gate could not be read: %s", exc)
        return None


def declared() -> dict:
    """The declared map of this code (declared_map.py): built at the first call, when the API starts, and kept."""
    api = Path(__file__).resolve().parents[1]
    root = next((parent for parent in api.parents if (parent / "aria_skills").is_dir()), api.parent)
    return declared_code.get(root, api, _consent_gate())


def _uuids(values) -> list:
    found = []
    for value in values:
        try:
            found.append(value if isinstance(value, uuid.UUID) else uuid.UUID(str(value)))
        except (ValueError, AttributeError, TypeError):
            continue
    return found


def _called(tool_calls) -> list[str]:
    """The names of the tools one message called, as the engine stores them (aria_engine/chat_engine.py):
    a list of {"function": {"name": "<skill>__<tool>"}}."""
    if isinstance(tool_calls, str):
        try:
            tool_calls = json.loads(tool_calls)
        except ValueError:
            return []
    names = []
    for call in tool_calls if isinstance(tool_calls, list) else []:
        function = call.get("function") if isinstance(call, dict) else None
        name = function.get("name") if isinstance(function, dict) else None
        if isinstance(name, str) and "__" in name:
            names.append(name)
    return names


def _tool_id(name: str) -> str:
    skill, _, tool = name.partition("__")
    return f"tool:{skill}:{tool}"


def _store_of(name: str) -> str:
    """The store group a table is drawn in; the ORM for a table of no group."""
    return next((_store(key) for key, _, columns in STORE_GROUPS if name in {_table(column_) for column_ in columns}), "orm")


def _runs(since, *where):
    """Runs by job, agent and session, with their first start, their last end and their number."""
    return (select(EngineRun.job_id, EngineRun.agent_id, EngineRun.session_id, EngineRun.kind, func.min(EngineRun.started_at),
                   func.max(func.coalesce(EngineRun.ended_at, func.now())), func.count())
            .where(*([EngineRun.started_at >= since] if since is not None else []),
                   EngineRun.outcome.is_distinct_from(engine_runs.SKIPPED), *where)
            .group_by(EngineRun.job_id, EngineRun.agent_id, EngineRun.session_id, EngineRun.kind).limit(_TRACE["runs"]))


def _session(session_id):
    """One session, live or archived: its agent, when it began and was last written, and whether it is
    private. A private session is never archived."""
    from aria_engine import private_session

    def one(model, private):
        return select(model.agent_id, model.created_at, model.updated_at, private).where(model.id == session_id)

    return union_all(one(EngineChatSession, EngineChatSession.privacy_mode == private_session.PRIVATE),
                     one(EngineChatSessionArchive, literal(False)))


def _tool_messages(since, sessions=None, agent=None, text=None):
    """The messages that carry tool calls, live and archived: of these sessions, of this agent, or
    whose calls hold this text. ``since`` None: whatever their time."""
    def one(model):
        where = [func.jsonb_typeof(model.tool_calls) == "array"]
        if since is not None:
            where.append(model.created_at >= since)
        if sessions is not None:
            where.append(model.session_id.in_(sessions))
        if agent is not None:
            where.append(model.agent_id == agent)
        if text is not None:
            where.append(cast(model.tool_calls, String).contains(text, autoescape=True))
        return select(model.session_id, model.agent_id, model.tool_calls).where(*where)

    return union_all(one(EngineChatMessage), one(EngineChatMessageArchive)).limit(_TRACE["messages"])


def _started(since, starters: list[str]):
    """The sessions, live and archived, that name one of these sessions as their starter."""
    def one(model):
        starter = model.metadata_json[SESSION_STARTER_KEY].astext
        where = [starter.in_(starters)] + ([model.created_at >= since] if since is not None else [])
        return select(model.id, model.agent_id, starter).where(*where)

    return union_all(one(EngineChatSession), one(EngineChatSessionArchive)).limit(_TRACE["sessions"])


def _starters(sessions: list):
    """The session that started each of these sessions, with its agent."""
    child, parent = EngineChatSession, aliased(EngineChatSession)
    starter = child.metadata_json[SESSION_STARTER_KEY].astext
    return (select(child.id, child.agent_id, parent.id, parent.agent_id).select_from(child)
            .join(parent, cast(parent.id, String) == starter).where(child.id.in_(sessions)))


def _with_messages(sessions: list):
    """Which of these sessions still have a message, live or archived."""
    def one(model):
        return select(model.session_id).where(model.session_id.in_(sessions)).distinct()

    return union_all(one(EngineChatMessage), one(EngineChatMessageArchive))


class _Trace:
    """The steps of one trace and the nodes they join. A measured step holds a count; a declared one never does."""

    def __init__(self, source: _Source, agents: _Agents, mapped: dict, since, jobs: dict | None):
        self.source, self.agents, self.mapped, self.since = source, agents, mapped, since
        self.jobs = jobs or {}
        self.nodes: dict[str, dict] = {}
        self.steps: dict[tuple, dict] = {}
        self.cut: list[str] = []
        self.label: str | None = None

    # The nodes of a path: each names the boxes of the drawing it stands in, nearest first.
    def node(self, node_id: str, kind: str, label, sub: str = "", at=()) -> str:
        self.nodes.setdefault(node_id, {"id": node_id, "kind": kind, "label": _name(label), "sub": sub or "", "at": list(at)})
        return node_id

    def job(self, job_id) -> str:
        name = (self.jobs.get(job_id) or (None,))[0]
        return self.node(f"job:{job_id}", "job", name or job_id, at=(f"job:{job_id}", "engine"))

    def agent(self, agent_id) -> str:
        node = self.agents.node(agent_id)
        return self.node(node, "agent", "No agent recorded" if node == OTHER_AGENTS else self.agents.name(agent_id), at=(node,))

    def tool(self, tool_id: str) -> str:
        _, skill, tool = tool_id.split(":", 2)
        return self.node(tool_id, "tool", tool, sub=skill, at=(f"skill:{skill}", "skills"))

    def route(self, key: str) -> str:
        route = self.mapped["routes"][key]
        return self.node(route["id"], "route", key, sub=route["router"], at=(f"router:{route['router']}", "api"))

    def table(self, name: str) -> str:
        return self.node(f"table:{name}", "table", name, at=(f"table:{name}", _store_of(name)))

    def step(self, source: str, target: str, kind: str, basis: str, what: str, count=None, guards=(), **more) -> None:
        """One step. Counts of a measured step add up; a declared step beside a measured one of its kind is not kept."""
        if basis == DECLARED and (kind, source, target, MEASURED) in self.steps:
            return
        held = self.steps.setdefault((kind, source, target, basis), {
            "id": f"{kind}:{source}>{target}", "source": source, "target": target, "kind": kind, "basis": basis,
            "what": what, "guards": sorted(set(guards)), **more, **({"count": 0} if basis == MEASURED else {})})
        if basis == MEASURED:
            held["count"] += int(count)

    def _bounded(self, name: str, rows, limit: int):
        if rows is not None and len(rows) >= limit:
            self.cut.append(f"{name}: the first {limit} rows")
        return rows or []

    def _tool_guards(self, tool_id: str) -> list:
        return (self.mapped["tools"].get(tool_id) or {}).get("guards", [])

    # ── Measured: from the stored rows ──
    async def calls(self, sessions: dict | None = None, agent=None, text=None, wanted=None) -> dict:
        """Steps agent → tool from the tool calls stored with messages; {session: its agent's node} of the sessions that called."""
        ids = None if sessions is None else _uuids(list(sessions)[:_TRACE["sessions"]])
        rows = self._bounded("messages with tool calls", await self.source.rows(
            "messages with tool calls", _tool_messages(self.since, ids, agent, text)), _TRACE["messages"])
        seen = {}
        for session_id, agent_id, tool_calls in rows:
            tools = [tool for tool in map(_tool_id, _called(tool_calls)) if wanted is None or wanted(tool)]
            if not tools:
                continue
            caller = self.agent(agent_id) if agent_id else (sessions or {}).get(str(session_id)) or self.agent(None)
            seen[str(session_id)] = caller
            for tool in tools:
                self.step(caller, self.tool(tool), "tool", MEASURED, _WHAT["tool"], 1, self._tool_guards(tool))
        return seen

    async def gone(self, sessions: dict, called: dict, runs: list) -> None:
        """For the sessions of these runs whose messages are gone: the agent's tool calls of the runs' time."""
        silent = [session for session in sessions if session not in called]
        kept = await self.source.rows("sessions with messages", _with_messages(_uuids(silent))) if silent else None
        if kept is None:
            return
        lost = set(silent) - {str(row[0]) for row in kept}
        mine = [run for run in runs if str(run[2]) in lost and run[1]]
        if not mine:
            return
        rows = await self.source.rows("tool calls by agent", _grouped(
            (SkillInvocation.agent_id, SkillInvocation.skill_name, SkillInvocation.tool_name),
            SkillInvocation.agent_id.in_(sorted({run[1] for run in mine})),
            SkillInvocation.created_at >= min(run[4] for run in mine), SkillInvocation.created_at <= max(run[5] for run in mine)))
        for agent_id, skill, tool, count in rows or []:
            tool_id = f"tool:{_name(skill)}:{_name(tool)}"
            self.step(self.agent(agent_id), self.tool(tool_id), "tool", MEASURED, _WHAT["gone"], count,
                      self._tool_guards(tool_id), by=BY_AGENT)

    async def down(self, sessions: dict, runs: list) -> None:
        """The tools called in these sessions and in the sessions they started, level by level."""
        level = dict(sessions)
        for depth in range(_TRACE["depth"] + 1):
            if not level:
                return
            called = await self.calls(sessions=level)
            if depth == 0 and runs:
                await self.gone(level, called, runs)
            if depth == _TRACE["depth"]:
                return
            started = self._bounded("sessions started", await self.source.rows(
                "sessions started", _started(self.since, list(level)[:_TRACE["sessions"]])), _TRACE["sessions"])
            lower = {}
            for child_id, child_agent, starter in started:
                child = self.agent(child_agent)
                if str(starter) in level:
                    self.step(level[str(starter)], child, "delegation", MEASURED, _WHAT["delegation"], 1, _TURN_GUARDS)
                lower[str(child_id)] = child
            level = lower

    async def up(self, sessions: dict) -> None:
        """The jobs whose runs name these sessions and, for a session another started, its starter, level by level."""
        level = dict(sessions)
        for _ in range(_TRACE["depth"] + 1):
            ids = _uuids(list(level)[:_TRACE["sessions"]])
            if not ids:
                return
            for job_id, agent_id, _, kind, _, _, count in await self.source.rows("runs", _runs(self.since, EngineRun.session_id.in_(ids))) or []:
                if kind == engine_runs.CRON and job_id:
                    self.step(self.job(job_id), self.agent(agent_id), "schedule", MEASURED, _WHAT["run"], count, _TURN_GUARDS)
            higher = {}
            for child_id, child_agent, parent_id, parent_agent in await self.source.rows("starters of sessions", _starters(ids)) or []:
                parent = self.agent(parent_agent)
                self.step(parent, level.get(str(child_id)) or self.agent(child_agent), "delegation", MEASURED,
                          _WHAT["delegation"], 1, _TURN_GUARDS)
                higher[str(parent_id)] = parent
            level = higher

    async def from_job(self, job_id: str) -> None:
        start = self.job(job_id)
        runs = self._bounded("runs", await self.source.rows("runs", _runs(self.since, EngineRun.job_id == job_id)), _TRACE["runs"])
        sessions = {}
        for _, agent_id, session_id, _, _, _, count in runs:
            agent = self.agent(agent_id)
            self.step(start, agent, "schedule", MEASURED, _WHAT["run"], count, _TURN_GUARDS)
            if session_id:
                sessions[str(session_id)] = agent
        await self.down(sessions, runs)

    async def from_agent(self, agent_id: str) -> None:
        start = self.agent(agent_id)
        runs = self._bounded("runs", await self.source.rows("runs", _runs(self.since, EngineRun.agent_id == agent_id)), _TRACE["runs"])
        for job_id, _, _, kind, _, _, count in runs:
            if kind == engine_runs.CRON and job_id:
                self.step(self.job(job_id), start, "schedule", MEASURED, _WHAT["run"], count, _TURN_GUARDS)
        for starter, started, count in await self.source.rows("delegations", _delegations(self.since)) or []:
            if started == agent_id and starter and starter != agent_id:
                self.step(self.agent(starter), start, "delegation", MEASURED, _WHAT["delegation"], count, _TURN_GUARDS)
            if starter == agent_id and started != agent_id:
                self.step(start, self.agent(started), "delegation", MEASURED, _WHAT["delegation"], count, _TURN_GUARDS)
        await self.calls(agent=agent_id)

    async def from_session(self, session_id: str) -> bool:
        """One conversation, from its own rows whatever the period (the trace has no ``since``): the job
        whose run names it, the session that started it, the tools it called and the sessions it started.
        False: no such session, or a private one, whose content is never read."""
        ids = _uuids([session_id])
        found = await self.source.rows("the session", _session(ids[0])) if ids else None
        if not found or found[0][3]:
            return False
        agent_id, began, last, _ = found[0]
        sessions = {str(ids[0]): self.agent(agent_id)}
        self.label = f"Conversation of {self.agents.name(agent_id)}"
        await self.up(sessions)
        await self.down(sessions, [])
        # Whether a call failed is stored by agent, not by session (aria_data.skill_invocations).
        failed = await self.source.rows("failed tool calls by agent", _grouped(
            (SkillInvocation.skill_name, SkillInvocation.tool_name), SkillInvocation.agent_id == agent_id,
            SkillInvocation.success.is_(False), SkillInvocation.created_at >= began, SkillInvocation.created_at <= last))
        for skill, tool, count in failed or []:
            step = self.steps.get(("tool", sessions[str(ids[0])], f"tool:{_name(skill)}:{_name(tool)}", MEASURED))
            if step is not None:
                step.update(failures=int(count), failures_by=BY_AGENT)
        return True

    async def callers(self, wanted, text=None) -> dict:
        """Who called these tools in the period: the agents, and the jobs behind their sessions."""
        sessions = await self.calls(text=text, wanted=wanted)
        await self.up(sessions)
        return sessions

    # ── Declared: from the map of the code and the registries ──
    def tables_of(self, key: str, only=None) -> None:
        route = self.mapped["routes"][key]
        for link in route["tables"]:
            if only is None or link["table"] in only:
                self.step(route["id"], self.table(link["table"]), link["access"], DECLARED, _WHAT[link["access"]], how=link["how"])

    def request(self, tool_id: str, key: str, via: str = "") -> None:
        self.step(self.tool(tool_id), self.route(key), "request", DECLARED, _WHAT["request"],
                  guards=self.mapped["routes"][key]["guards"], via=via)

    def onward(self) -> None:
        """The routes of every tool of the trace, and the tables of those routes."""
        for tool_id in [node["id"] for node in list(self.nodes.values()) if node["kind"] == "tool"]:
            for link in (self.mapped["tools"].get(tool_id) or {}).get("routes", []):
                self.request(tool_id, link["route"], link["via"])
                self.tables_of(link["route"])

    def back(self, keys, only=None) -> set:
        """The tables of these routes and the tools whose handlers call them; the tools."""
        tools = set()
        for key in keys:
            self.route(key)
            self.tables_of(key, only)
            for tool_id in self.mapped["route_tools"].get(key, []):
                via = next((link["via"] for link in self.mapped["tools"][tool_id]["routes"] if link["route"] == key), "")
                self.request(tool_id, key, via)
                tools.add(tool_id)
        return tools

    def holders(self, tools) -> None:
        """The agents whose row lists the skill of a tool: they can call it."""
        for tool_id in sorted(tools):
            skill = tool_id.split(":", 2)[1]
            for agent in self.agents.listed or []:
                if skill in (agent.get("skills") or []):
                    self.step(self.agent(agent["agent_id"]), self.tool(tool_id), "holds", DECLARED, _WHAT["holds"])
        self.steps = {key: step for key, step in self.steps.items()
                      if not (key[0] == "holds" and ("tool", key[1], key[2], MEASURED) in self.steps)}

    def scheduled(self) -> None:
        """The enabled jobs of the agents of the trace: they can start it."""
        for job_id, (_, agent_id, enabled) in self.jobs.items():
            node = f"agent:{agent_id}"
            if enabled and node in self.nodes:
                self.step(self.job(job_id), node, "schedule", DECLARED, _WHAT["job"])

    # ── The answer ──
    def answer(self) -> dict:
        ordered = sorted(self.steps.values(), key=lambda step: (step["basis"] != MEASURED, -step.get("count", 0), step["id"]))
        steps = ordered[:_TRACE["steps"]]
        if len(ordered) > len(steps):
            self.cut.append(f"steps: the first {len(steps)} of {len(ordered)}, the measured first")
        into, out, guards = Counter(), Counter(), {}
        for step in steps:
            guards.setdefault(step["target"], set()).update(step["guards"])
            if step["basis"] == MEASURED:
                into[step["target"]] += step["count"]
                out[step["source"]] += step["count"]
        touched = {end for step in steps for end in (step["source"], step["target"])}
        nodes = []
        for node in self.nodes.values():
            if node["id"] not in touched and len(self.nodes) > 1:
                continue
            measured = node["id"] in into or node["id"] in out
            nodes.append({**node, "basis": MEASURED if measured else DECLARED, "guards": sorted(guards.get(node["id"], ())),
                          **({"count": into[node["id"]] if node["id"] in into else out[node["id"]]} if measured else {})})
        return {"steps": steps, "nodes": nodes, "groups": [_path_group(kind, label, nodes) for kind, label in PATH],
                "guards": {name: declared_code.GUARDS[name] for name in sorted({name for step in steps for name in step["guards"]})
                           if name in declared_code.GUARDS}}


def _path_group(kind: str, label: str, nodes: list[dict]) -> dict:
    """One group of a path, the measured rows first, within the catalog's number; it says its basis once."""
    rows = sorted((node for node in nodes if node["kind"] == kind),
                  key=lambda node: (node["basis"] != MEASURED, -node.get("count", 0), node["label"]))
    bases = sorted({row["basis"] for row in rows}, key=[MEASURED, DECLARED].index)
    return {"key": kind, "label": label, "bases": bases, "rows": rows[:_TRACE["rows"]], "more": max(0, len(rows) - _TRACE["rows"])}


async def _follow(start: str, trace: _Trace) -> bool:
    """Trace ``start``; False when it is nothing the flow knows."""
    kind, _, rest = start.partition(":")
    mapped = trace.mapped
    if kind == "job" and rest:
        await trace.from_job(rest)
        trace.onward()
    elif kind == "agent" and rest:
        await trace.from_agent(rest)
        trace.onward()
    elif kind in ("skill", "tool") and rest:
        tools = mapped["skills"].get(rest, []) if kind == "skill" else [start] if start in mapped["tools"] else []
        own = (lambda tool: tool.startswith(f"tool:{rest}:")) if kind == "skill" else (lambda tool: tool == start)
        text = f'"{rest}__' if kind == "skill" else '"{}__{}"'.format(*rest.partition(":")[::2])
        if not await trace.callers(own, text) and not tools:
            return False
        for tool_id in tools:
            trace.tool(tool_id)
        trace.holders(tools)
        trace.onward()
    elif kind in ("route", "router"):
        keys = [rest] if kind == "route" and rest in mapped["routes"] else [
            key for key, route in mapped["routes"].items() if kind == "router" and route["router"] == rest]
        if not keys:
            return False
        tools = trace.back(keys)
        if tools:
            await trace.callers(tools.__contains__)
        trace.holders(tools)
    elif kind in ("table", "store"):
        tables = [rest] if kind == "table" and rest in mapped["tables"] else [
            _table(column_) for key, _, columns in STORE_GROUPS if kind == "store" and key == rest for column_ in columns]
        if not tables:
            return False
        for name in tables:
            trace.table(name)
        tools = trace.back(sorted({link["route"] for name in tables for link in mapped["table_routes"].get(name, [])}), set(tables))
        if tools:
            await trace.callers(tools.__contains__)
        trace.holders(tools)
    elif kind == "session":
        if not await trace.from_session(rest):
            return False
        trace.onward()
        return True
    else:
        return False
    trace.scheduled()
    return True


def _traceable(mapped: dict, agents: _Agents, jobs: dict | None) -> list[dict]:
    """Everything a trace can start from, for the filter of a page: its id, its kind and its name."""
    def item(node_id, kind, label, sub=""):
        return {"id": node_id, "kind": kind, "label": _name(label), "sub": sub or ""}

    routers = sorted({route["router"] for route in mapped["routes"].values()})
    return [
        *(item(f"job:{job_id}", "job", name or job_id, agents.name(agent_id)) for job_id, (name, agent_id, _) in (jobs or {}).items()),
        *(item(f"agent:{agent['agent_id']}", "agent", agents.name(agent["agent_id"]), agent.get("focus_type")) for agent in agents.listed or []),
        *(item(f"skill:{skill}", "skill", skill, f"{len(tools)} tools") for skill, tools in mapped["skills"].items()),
        *(item(tool["id"], "tool", tool["tool"], tool["skill"]) for tool in mapped["tools"].values()),
        *(item(f"router:{name}", "router", name) for name in routers),
        *(item(route["id"], "route", key, route["router"]) for key, route in mapped["routes"].items()),
        *(item(_store(key), "store", label, f"{len(columns)} tables") for key, label, columns in STORE_GROUPS),
        *(item(f"table:{name}", "table", name) for name in mapped["tables"]),
    ]


@router.get("/flow/trace")
async def flow_trace(
    start: str | None = Query(None, alias="from", max_length=300, description=(
        "What to trace: job:<id>, agent:<id>, skill:<name>, tool:<skill>:<tool>, router:<name>, "
        "route:<METHOD> <path>, table:<schema.table>, store:<group>, or session:<id> for one conversation "
        "(from its own rows, whatever the period). Without it: the list of what can be traced.")),
    minutes: int | None = Query(None, ge=1, description="Length of the period in minutes, ending now."),
    db: AsyncSession = Depends(get_db),
    listed: list | None = Depends(agent_list),
    mapped: dict = Depends(declared),
):
    """One item followed through every layer, in both directions. Every step says its ``basis``:
    ``measured`` (stored rows of the period, with a ``count``) or ``declared`` (read from the code, no count).
    Reads only, within the catalog's limits. 404: nothing the flow knows by that id, or a private session."""
    minutes, since, until = _period(minutes)
    source, agents = _Source(db), _Agents(listed)
    rows = await source.rows("scheduled jobs", select(EngineCronJob.id, EngineCronJob.name, EngineCronJob.agent_id, EngineCronJob.enabled))
    jobs = None if rows is None else {job_id: (name, agent_id, enabled) for job_id, name, agent_id, enabled in rows}
    whole = {
        "period": {"minutes": minutes, "since": since.isoformat(), "until": until.isoformat()},
        "bases": [{"key": key, "label": label, "what": what} for key, label, what in BASES],
        "kinds": [{"key": key, "label": label, "drawn_as": drawn, "through": through, "back": back}
                  for key, label, drawn, through, back in STEP_KINDS],
        "note": TRACE_NOTE,
    }
    missing = [*([] if listed is not None else ["the agent list"]), *mapped["unavailable"]]
    if not start:
        return {**whole, "items": _traceable(mapped, agents, jobs), "matches": _TRACE["matches"],
                "unavailable": [*missing, *source.unavailable]}
    kind, _, rest = start.partition(":")
    one = kind == "session"
    trace = _Trace(source, agents, mapped, None if one else since, jobs)
    if not await _follow(start, trace):
        raise HTTPException(status_code=404, detail=f"Nothing to trace by '{start}'.")
    if one:  # a conversation is measured from its own rows, not from those of a period
        whole = {**whole, "period": None, "bases": [{"key": key, "label": SESSION_BASES.get(key, label), "what": what}
                                                      for key, label, what in BASES]}
    return {
        "from": {"id": start, "kind": kind, "label": trace.label or (trace.nodes.get(start) or {}).get("label") or rest},
        **whole, **trace.answer(), "cut": trace.cut, "unavailable": [*missing, *source.unavailable],
    }


try:  # built when the API starts; a request finds it in memory
    declared()
except Exception as exc:  # the trace then answers its measured part and names what is missing
    logger.warning("flow: the declared map could not be built: %s", exc)
