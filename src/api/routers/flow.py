"""
Flow API (PKG 14-V) — who talked to whom, and what moved through the layers, in one answer.

    GET /flow    the nodes of the architecture and the edges between them; each edge carries
                 the count of what moved along it in the period and says what it counts

A pure read computed here from the stored rows in a few grouped queries: no model call, nothing
written, no store of its own. A source that cannot be read gives ``null`` on its edges and is
named in ``unavailable``; the rest of the answer stands. The period, the periods a page offers
and the rows of a breakdown are those of the workspace catalog (section `flow`).
"""
import logging
from collections import Counter
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import String, cast, func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from aria_engine import allowance, recall_policy
from aria_engine import runs as engine_runs
from aria_engine.telemetry import PROVIDER_REQUEST_KINDS
from aria_models import workspace as workspace_catalog
from db.models import (
    ActivityLog, AgentSession, EngineChatMessage, EngineChatSession, EngineRun, Goal, HeartbeatLog,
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
    ("api_client", "api_client"), ("api", "API"), ("orm", "ORM"), ("database", "Database"),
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

# The kinds of an edge; a page gives each its colour.
KINDS = (
    ("chat", "Operator's chat"), ("schedule", "Scheduled run"), ("delegation", "Delegation"),
    ("tool", "Tool call"), ("model", "Provider request"), ("embedding", "Embedding"), ("recall", "Recall"),
    ("write", "Rows written"), ("post", "Post sent"), ("ticket", "Ticket queued"), ("result", "Executor result"),
)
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

    def node(self, agent_id) -> str:
        if agent_id in self.ids:
            return f"agent:{agent_id}"
        self.other = True
        return OTHER_AGENTS

    def listed_nodes(self) -> list[str]:
        return [f"agent:{agent['agent_id']}" for agent in self.listed] if self.listed is not None else [OTHER_AGENTS]

    def nodes(self) -> list[dict]:
        nodes = [{
            "id": f"agent:{agent['agent_id']}", "layer": "agents", "role": "agent",
            "label": agent.get("display_name") or agent["agent_id"], "sub": agent.get("focus_type") or "",
            "isolated": bool(agent.get("isolated")), "delegable": bool(agent.get("delegable")),
        } for agent in self.listed or []]
        if self.other:
            sub = "the agent list is not available" if self.listed is None else "not in the agent list"
            nodes.append({"id": OTHER_AGENTS, "layer": "agents", "role": "agent", "label": "Other agents", "sub": sub,
                          "isolated": False, "delegable": False})
        return nodes


async def agent_list() -> list[dict] | None:
    """The agents as GET /engine/agents serves them; None when the list cannot be read."""
    try:
        from routers.engine_agents import _served, get_loaded_pool, get_pool

        pool = await get_loaded_pool(get_pool())
        return [_served(agent).model_dump() for agent in pool.get_status()["agents"]]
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
        counted.setdefault(agents.node(agent_id), Counter())[_name(part)] += int(count)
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
        pairs.setdefault((agents.node(starter), agents.node(started)), Counter())[_name(started)] += int(count)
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
            by_node[agents.node(agent_id)] += int(count)
        edges.extend(_edge(node, _store("tickets_goals"), kind, None, what, count=count) for node, count in by_node.items())
    return edges


def _nodes(agents: _Agents) -> list[dict]:
    def one(node_id, layer, label, sub, **more):
        return {"id": node_id, "layer": layer, "role": node_id, "label": label, "sub": sub, **more}

    stores = [{"id": _store(key), "layer": "database", "role": "store", "label": label,
               "sub": f"{len(columns)} tables", "tables": [_table(column) for column in columns]}
              for key, label, columns in STORE_GROUPS]
    return [
        one("operator", "operator", "Operator", "dashboard, chat"),
        one("engine", "engine", "Engine", "scheduler, sessions, turns"),
        *agents.nodes(),
        one("skills", "skills", "Skills", "the tools the agents call"),
        one("api_client", "api_client", "api_client", "the skills' one way to the API"),
        one("api", "api", "API", "FastAPI routes"),
        one("orm", "orm", "ORM", "SQLAlchemy models"),
        *stores,
        one("embedding", OUTSIDE_LAYER[0], "Embedding model", "local"),
        one("gateway", OUTSIDE_LAYER[0], "Model gateway", "every model call"),
        one("provider", OUTSIDE_LAYER[0], "Provider", "answers the requests"),
    ]


@router.get("/flow")
async def flow(
    minutes: int | None = Query(None, ge=1, description="Length of the period in minutes, ending now."),
    db: AsyncSession = Depends(get_db),
    listed: list | None = Depends(agent_list),
):
    """The architecture as nodes and edges, each edge with what moved along it in the last ``minutes``
    minutes (the catalog's default and maximum apply)."""
    minutes = min(minutes or _FLOW["default_minutes"], _FLOW["max_minutes"])
    until = datetime.now(timezone.utc)
    since = until - timedelta(minutes=minutes)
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
        "kinds": [{"key": key, "label": label} for key, label in KINDS],
        "nodes": _nodes(agents),
        "edges": edges,
        "unavailable": [*([] if listed is not None else ["the agent list"]), *source.unavailable],
        "note": NOTE,
    }
