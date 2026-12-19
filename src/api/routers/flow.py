"""
Flow API (PKG 14-V) — who talked to whom, and what moved through the layers, in one answer.

    GET /flow               the nodes of the architecture and the edges between them; each edge carries
                            the count of what moved along it in the period and says what it counts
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
import logging
from collections import Counter
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.routing import APIRoute
from sqlalchemy import String, cast, column, func, literal, or_, select, table, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from aria_engine import allowance, recall_policy
from aria_engine import runs as engine_runs
from aria_engine.telemetry import PROVIDER_REQUEST_KINDS
from aria_models import workspace as workspace_catalog
from db.models import (
    ActivityLog, AgentSession, EngineChatMessage, EngineChatSession, EngineChatSessionArchive, EngineCronJob, EngineRun, Goal, HeartbeatLog,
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
        "children": [_child(row["node"], row["label"], f"{row['count']} calls", row["count"], role="skill", read=True)
                     for row in skills if row["count"]],
        "edges": [_edge(node, f"skill:{skill}", "tool", None, what, count=count) for (node, skill), count in by_pair.items()],
        # The skills of the manifests that no row of the period names: one line under the open box.
        "not_called": None if registry is None or calls is None else sum(1 for name in declared if not calls.get(name, [0])[0]),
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


async def _engine_inside(source: _Source, agents: _Agents) -> dict:
    jobs = await source.rows("scheduled jobs", select(
        EngineCronJob.id, EngineCronJob.name, EngineCronJob.agent_id, EngineCronJob.enabled,
        EngineCronJob.last_run_at, EngineCronJob.last_status))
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
        "children": [_child(f"job:{job[0]}", job[1] or job[0], state(job), None, role="job") for job in ordered or []],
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
        return await _engine_inside(source, agents)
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
    return {"children": kept, "more_children": len(inside["children"]) - len(kept),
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
