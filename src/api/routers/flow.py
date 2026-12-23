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
from fnmatch import fnmatchcase
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.routing import APIRoute
from sqlalchemy import String, case, cast, column, func, literal, or_, select, table, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

import declared_map as declared_code
import request_flow
from aria_engine import allowance, recall_policy
from aria_engine import runs as engine_runs
from aria_engine.telemetry import PROVIDER_REQUEST_KINDS
from aria_models import workspace as workspace_catalog
from db.models import (
    ActivityLog, AgentSession, EngineAgentState, EngineChatMessage, EngineChatMessageArchive, EngineChatSession, EngineChatSessionArchive, EngineCronJob, EngineRun, Goal, HeartbeatLog,
    ImprovementProposal, KnowledgeEntity, KnowledgeRelation, LessonLearned, Memory, ModelUsage, RecallLog, RequestLog,
    SecurityEvent, SemanticMemory, SessionMessage, SkillInvocation, SocialPost, Thought, Ticket, TicketEvent, TicketQueueEntry,
    TicketRun, WebsiteSource, WorkingMemory,
)
from deps import SESSION_STARTER_KEY, get_db

logger = logging.getLogger("aria.api.flow")
router = APIRouter(tags=["Flow"])

_FLOW = workspace_catalog.value("flow")

# What is a choice comes from the catalog (section `flow`): the layers and their order, the fixed
# boxes, the kinds of line with their label and colour, the store groups with the rule that puts a
# table in one. What is a fact is read: the tables from the ORM's metadata here; the agents, the
# jobs, the skills, the routers and the routes where their boxes are answered. Nothing is listed twice.
LAYERS = tuple((layer["key"], layer["label"]) for layer in _FLOW["layers"] if not layer.get("outside"))
OUTSIDE_LAYER = next((layer["key"], layer["label"]) for layer in _FLOW["layers"] if layer.get("outside"))
KINDS = tuple((kind["key"], kind["label"], kind["heading"], kind["what"]) for kind in _FLOW["kinds"])
_COLOUR = {kind["key"]: kind["colour"] for kind in _FLOW["kinds"]}
# The kinds of line that are a request and its answer: a page draws a head at each end.
_BOTH = frozenset(kind["key"] for kind in _FLOW["kinds"] if kind.get("both"))
# The nodes with an inside a page can draw under them; an agent has one when it has sub-agents.
OPENS = frozenset(box["id"] for box in _FLOW["boxes"] if box.get("opens"))


def _ignored(name: str, patterns=_FLOW["ignored"]) -> bool:
    """A table the diagram never shows (the catalog's list): in no store group, without a count, never a table of a step."""
    return any(fnmatchcase(name, pattern) for pattern in patterns)


def store_groups(tables, rules=_FLOW["stores"], created=_FLOW["created_columns"]) -> tuple:
    """The store groups of the database: (key, label, tables), a table being (its full name, the column that
    holds when a row was created, or None: its rows of the period are not counted). ``tables`` are those of
    the ORM's metadata. A table is in the first group one of whose patterns matches its full name; the last
    rule of the catalog catches all, so every table is in exactly one group, but a table the catalog ignores: in none."""
    left, groups = {name: held for name, held in dict(tables).items() if not _ignored(name)}, []
    for rule in rules:
        held = []
        for pattern in [*rule.get("tables", []), *rule.get("also", [])]:
            counted = pattern in rule.get("tables", [])
            for name in sorted(name for name in left if fnmatchcase(name, pattern)):
                columns = left.pop(name).c
                held.append((name, next((columns[key] for key in created if counted and key in columns), None)))
        groups.append((rule["key"], rule["label"], tuple(held)))
    return tuple(groups)


STORE_GROUPS = store_groups(Memory.metadata.tables)
OTHER_AGENTS = "agent:other"
# The rows that hold no agent id at all: not the same as an id the agent list does not hold (an agent made at run time).
NO_AGENT = "agent:none"
# Her model gateway as the catalog words it: the kinds of usage row that are a refusal, those whose calls go beside it,
# and what in the usage table is no model call.
_GATES = _FLOW["gateway"]
_A_MODEL = tuple(ModelUsage.model.notlike(pattern) for pattern in _GATES["not_models"])
_UNSENT = sorted(gate["kind"] for gate in _GATES["refusals"] if gate.get("sent") is False)
_REACHED = or_(ModelUsage.call_kind.is_(None), ModelUsage.call_kind.notin_(_UNSENT))
KIND_NOT_RECORDED = "kind not recorded"
# Where a turn of an agent runs (the chat engine the API builds), and the entrance of the API: boxes of the catalog.
TURN = "chat_engine"
GUARDS_BOX = "guards"
# The service an embedding is posted to, and the box of the models behind their providers.
MODEL_SERVICE = "model_service"
MODELS_BOX = "models"
_SEARCHED = (recall_policy.SENT, recall_policy.NOTHING)
NOTE = (
    "Every count is the rows of the period in the table its edge names, counted by the API without a model. "
    "null: the source could not be read. Where the request log holds rows of the period, the edges between "
    "the skills and the API carry the requests of tools it stored; else the tool calls stand for them. An edge with basis declared is read from the code: it has no count."
)


def _t(model) -> str:
    """The full name of a model's table as the ORM maps it: no table name is typed in this module."""
    return model.__table__.fullname


def _store(key: str) -> str:
    return f"store:{key}"


def _endpoint(key: str) -> str:
    """The node of an endpoint outside Aria; the catalog names the endpoints."""
    return f"endpoint:{key}"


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
        # Rows of the period that name an id the list does not hold, by that id; and the rows that hold no id.
        self.unlisted: Counter = Counter()
        self.nobody: int | None = None

    def node(self, agent_id, count: int = 0) -> str:
        if agent_id in self.ids:
            return f"agent:{agent_id}"
        if agent_id is None and self.listed is not None:
            self.nobody = (self.nobody or 0) + int(count)
            return NO_AGENT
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
            "id": f"agent:{agent['agent_id']}", "layer": _FLOW["agents_layer"], "role": "agent", "icon": _FLOW["icons"].get("agent"),
            "label": agent.get("display_name") or agent["agent_id"], "sub": agent.get("focus_type") or "",
            "isolated": bool(agent.get("isolated")), "delegable": bool(agent.get("delegable")),
            "parent": self.parent(agent), "opens": f"agent:{agent['agent_id']}" in parents,
        } for agent in self.listed or []]
        if self.other:
            nodes.append({"id": OTHER_AGENTS, "layer": _FLOW["agents_layer"], "role": "agent", "icon": _FLOW["icons"].get("agent"), **self.other_words(),
                          "isolated": False, "delegable": False, "parent": None, "opens": False})
        if self.nobody is not None:
            nodes.append({"id": NO_AGENT, "layer": _FLOW["agents_layer"], "role": "agent", "icon": _FLOW["icons"].get("agent"), **self.nobody_words(),
                          "count": self.nobody, "isolated": False, "delegable": False, "parent": None, "opens": False})
        return nodes

    def other_words(self, unlisted: Counter | None = None) -> dict:
        """The node of the rows that name an id the agent list does not hold (an agent made at run time): drawn only
        when such a row exists, with how many ids and rows. Without a list every row is here."""
        unlisted = self.unlisted if unlisted is None else unlisted
        count = sum(unlisted.values())
        if self.listed is None:
            return {"label": "Agents", "sub": "the agent list is not available", "count": count}
        return {"label": "Not in the agent list", "sub": f"{len(unlisted)} id{'' if len(unlisted) == 1 else 's'} · {count} rows of the period",
                "count": count}

    def nobody_words(self, count: int | None = None) -> dict:
        """The node of the rows that hold no agent id."""
        return {"label": "No agent recorded", "sub": f"{self.nobody if count is None else count} rows of the period"}

    def words(self, node: str, agent_id) -> str:
        """The name of the node an id stands in."""
        return self.nobody_words()["label"] if node == NO_AGENT else self.other_words()["label"] if node == OTHER_AGENTS else self.name(agent_id)


async def agent_list() -> list[dict] | None:
    """The agents as GET /engine/agents serves them, each with the parent its row of
    the agent table holds; None when the list cannot be read."""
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


def _stated(source: str, target: str, kind: str, what: str) -> dict:
    """A line the code declares and no stored row counts: a page draws it dashed, without a figure."""
    return {**_edge(source, target, kind, None, what, count=None), "basis": DECLARED}


def _box(box_id: str) -> dict:
    """A fixed box as the catalog words it."""
    return next(box for box in _FLOW["boxes"] if box["id"] == box_id)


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


def _messages_in(since=None, session=None) -> list:
    """Two reads, the live and the archived chats: the messages written to her, by the box they came in by."""
    def one(message, chat):
        held = chat.metadata_json
        marks = [(or_(*[held[entry["holds"]].astext.isnot(None)] if "holds" in entry else [],
                      *[held["channel"].astext == entry["channel"]] if "channel" in entry else [],
                      *[chat.title == entry["title"]] if "title" in entry else []), entry["box"]) for entry in _FLOW["entries"]]
        door = case(*[(mark, literal(box)) for mark, box in marks], else_=literal(_FLOW["entry_else"]))
        inner = (select(door.label("door")).select_from(message).join(chat, chat.id == message.session_id).where(
            message.role == "user", chat.session_type == "interactive",
            *([message.participant_kind.is_(None)] if hasattr(message, "participant_kind") else []),
            *([message.created_at >= since] if since is not None else []), *([chat.id == session] if session is not None else [])).subquery())
        return select(inner.c.door, func.count()).group_by(inner.c.door)

    return [one(EngineChatMessage, EngineChatSession), one(EngineChatMessageArchive, EngineChatSessionArchive)]


async def _entries(source: _Source, **asked) -> Counter | None:
    found: Counter = Counter()
    for statement in _messages_in(**asked):
        rows = await source.rows("messages written to her", statement)
        if rows is None:
            return None
        for door, count in rows:
            found[door] += int(count)
    return found


async def _entry_edges(source: _Source, since: datetime) -> list[dict]:
    """The ways a message reaches her: one line for each, all into the chat engine."""
    found = await _entries(source, since=since)
    what = (f"Messages written to her this way in the period ({_t(EngineChatMessage)} of her chats, live and archived; an erased private "
            "chat is not in it). Each starts a turn in the chat engine, and her answer goes back the same way.")
    return [_edge(door, TURN, "chat", None, what, count=None if found is None else found[door])
            for door in (_FLOW["entry_else"], *(entry["box"] for entry in _FLOW["entries"]))]


async def _schedule_edges(source: _Source, since: datetime, agents: _Agents) -> list[dict]:
    rows = await source.rows("scheduled runs", _grouped(
        (EngineRun.agent_id, EngineRun.outcome), EngineRun.kind == engine_runs.CRON, EngineRun.started_at >= since,
        EngineRun.outcome.is_distinct_from(engine_runs.SKIPPED)))
    what = (f"Runs of scheduled jobs the scheduler started for this agent, by outcome ({_t(EngineRun)}, kind "
            f"{engine_runs.CRON}; none: still open). A skipped cycle was not started and is not counted.")
    posted = ("Runs of scheduled jobs the scheduler started, by outcome: a prompt job is posted to the API's chat endpoint as a "
              f"scheduled session and its turn runs in the chat engine ({_t(EngineRun)}, kind {engine_runs.CRON}). The row does not "
              "say which kind of job ran: a skill or pipeline job, which does not pass here, counts too.")
    return [_edge("engine", TURN, "schedule", _by(rows, 1), posted),
            *[_edge(TURN, node, "schedule", parts, what) for node, parts in _by_agent(agents, rows).items()]]


async def _trigger_edges(source: _Source, since: datetime) -> list[dict]:
    """What a trigger does beside starting a turn: the scheduler's own rows, measured, and the ways the code declares."""
    rows = await source.rows("rows of the scheduler", _grouped((EngineRun.outcome,), EngineRun.kind == engine_runs.CRON, EngineRun.started_at >= since))
    return [
        _edge("engine", _store_with(EngineRun), "write", _by(rows, 0),
              f"Run rows the scheduler wrote itself in the period, by outcome, a skipped cycle too ({_t(EngineRun)}, kind "
              f"{engine_runs.CRON}). These rows do not pass the API; they are also among the rows written of their store group."),
        _stated("operator", "api", "dashboard", "The dashboard asks the API for what its pages show. Page loads are not stored."),
        _stated("engine", "skills", "job", "A skill or pipeline job calls its skill in the scheduler's process, and the skill reaches "
                "the API through the API client. A run row does not say which kind of job it was."),
        *[_stated(_endpoint(end["key"]), GUARDS_BOX, "webhook", end["receives"]) for end in _FLOW["endpoints"] if end.get("receives")],
    ]


def _delegations(since: datetime):
    child, parent = EngineChatSession, aliased(EngineChatSession)
    starter = child.metadata_json[SESSION_STARTER_KEY].astext
    return (select(parent.agent_id, child.agent_id, func.count())
            .select_from(child).outerjoin(parent, cast(parent.id, String) == starter)
            .where(child.created_at >= since, starter.isnot(None))
            .group_by(parent.agent_id, child.agent_id))


async def _delegation_edges(source: _Source, since: datetime, agents: _Agents) -> list[dict]:
    rows = await source.rows("delegations", _delegations(since))
    what = (f"Sessions a session of the first agent started for the second ({_t(EngineChatSession)} that name "
            "their starter). A starter that is archived counts under no agent recorded.")
    pairs: dict = {}
    for starter, started, count in rows or []:
        pairs.setdefault((agents.node(starter, count), agents.node(started, count)), Counter())[_name(started)] += int(count)
    return [_edge(a, b, "delegation", parts, what) for (a, b), parts in pairs.items()]


async def _tool_edges(source: _Source, since: datetime, agents: _Agents) -> list[dict]:
    rows = await source.rows("tool calls", _grouped(
        (SkillInvocation.agent_id, SkillInvocation.skill_name), SkillInvocation.created_at >= since))
    by_skill = _by(rows, 1)
    leaving = (f"Tool calls of the skills that reach this endpoint, by skill ({_t(SkillInvocation)}; the catalog names the skills). "
               "The skill calls its endpoint itself: these calls leave her without passing the API.")
    through = (f"Tool calls of all agents, by skill ({_t(SkillInvocation)}). A call reaches the API through "
               "api_client; the requests themselves are not stored, so this is the calls, not the requests.")
    return [
        *[_edge(node, "skills", "tool", parts, f"Tool calls this agent made, by skill ({_t(SkillInvocation)}).")
          for node, parts in _by_agent(agents, rows).items()],
        _edge("skills", "api_client", "tool", by_skill, through),
        _edge("api_client", GUARDS_BOX, "tool", by_skill, through),
        _edge(GUARDS_BOX, "api", "tool", by_skill, through),
        *[_edge("skills", _endpoint(end["key"]), "tool",
                None if by_skill is None else {skill: by_skill[skill] for skill in end["skills"] if by_skill.get(skill)}, leaving)
          for end in _FLOW["endpoints"]],
    ]


def _model_rows(since: datetime):
    """The model rows of the period by kind, request class, provider and the model asked for: every row of the usage table but those that
    are no model call (the catalog's patterns). No kind is left out: a row without one is counted as such."""
    return _grouped((ModelUsage.call_kind, ModelUsage.request_class, ModelUsage.provider, ModelUsage.model),
                    ModelUsage.created_at >= since, *_A_MODEL)


def _part(kind, request_class) -> str:
    """The part a model row counts in: its request class where one is stored, else its kind as stored, else that none was recorded."""
    return _name(request_class) if request_class is not None else _name(kind) if kind is not None else KIND_NOT_RECORDED


def _split(rows: list[tuple] | None, part) -> Counter | None:
    """The counts of model rows (kind, class, provider, count) by ``part`` of a row."""
    if rows is None:
        return None
    counted: Counter = Counter()
    for row in rows:
        counted[part(row)] += int(row[-1])
    return counted


async def kind_recorded_since(source: _Source, since: datetime) -> str | None:
    """The time of the oldest model row of the period that has a kind: read when the period holds rows without one."""
    rows = await source.rows("since when the kind of a model row is recorded", select(func.min(ModelUsage.created_at)).where(
        ModelUsage.created_at >= since, ModelUsage.call_kind.isnot(None), *_A_MODEL))
    moment = rows[0][0] if rows else None
    return moment.isoformat() if isinstance(moment, datetime) else None


async def _model_edges(source: _Source, since: datetime) -> list[dict]:
    """Every model row of the period is on a line, by the route the catalog of models gives its model: into her gateway
    (all but the kinds that enter beside it); from her gateway to the model service, or straight to a provider for a
    model the catalog routes otherwise; from the model service to the providers, with what enters beside her gateway;
    and behind the providers the models that answered."""
    rows = await source.rows("model rows", _model_rows(since))
    routes, known = model_routes(), rows is not None
    beside = {gate["kind"]: gate for gate in _GATES["beside"]}
    through = [row for row in rows or [] if row[0] not in beside]
    sent = [row for row in through if row[0] not in _UNSENT]
    served = [row for row in sent if _via_service(row[3], routes)]
    direct = [row for row in sent if not _via_service(row[3], routes)]
    aside = [row for row in rows or [] if row[0] in beside]
    of = lambda held, part: _split(held, part) if known else None  # noqa: E731
    by_part, by_provider = (lambda row: _part(row[0], row[1])), (lambda row: _name(row[2]))
    recorded = await kind_recorded_since(source, since) if any(row[0] is None for row in rows or []) else None
    table = _t(ModelUsage)
    kinds = (f"by request class where one is stored, else by the kind of the row as stored, else \"{KIND_NOT_RECORDED}\""
             + (f": the kind of a row is recorded since {recorded}" if recorded else ""))
    route = "The line follows the route the catalog of models gives each model: through the model service, or straight to its provider."
    return [
        _edge(TURN, "gateway", "model", of(through, by_part),
              f"Every model row of the period whose call entered her gateway ({table}; a skill's own record is no model call), {kinds}. "
              "The requests counted against her allowance are a part of them: her gateway's box names that figure."),
        _edge("gateway", MODEL_SERVICE, "model", of(served, by_part),
              f"The model rows of the period her gateway handed to the model service after her guards ({table}), {kinds}; what she kept "
              f"back is not here. {route}"),
        *([_edge("gateway", "provider", "model", of(direct, by_provider),
                 f"The model rows of the period of the models the catalog routes straight to their provider, by provider ({table}). {route}")]
          if direct else []),
        *[_edge(gate["from"], MODEL_SERVICE, "model", of([row for row in aside if row[0] == kind], by_provider),
                f"Model rows of the kind {kind} of the period, by provider ({table}). {gate['what']}") for kind, gate in beside.items()],
        _edge(MODEL_SERVICE, "provider", "model", of([*served, *aside], by_part),
              f"Every model row of the period the model service sent on to a provider ({table}): the calls her gateway handed to it, "
              f"{kinds}, and what enters beside her gateway, by its kind. {route}"),
        _edge("provider", MODELS_BOX, "model", of([*sent, *aside], by_provider),
              f"Every model row of the period that reached a provider, by provider: a model behind it answered each ({table})."),
    ]


async def _recall_edges(source: _Source, since: datetime) -> list[dict]:
    rows = await source.rows("recalls", _grouped((RecallLog.kind, RecallLog.outcome), RecallLog.created_at >= since))
    searched = None if rows is None else [row for row in rows if row[1] in _SEARCHED]
    of_kind = lambda kind: None if searched is None else _by([row for row in searched if row[0] == kind], 1)  # noqa: E731
    counted = (f"{_t(RecallLog)}, outcome {' or '.join(_SEARCHED)}; off-by-policy and isolated-agent rows are excluded. "
               "Nothing found can include a short query or a retrieval failure, not just an empty search")
    return [
        _stated(TURN, MODEL_SERVICE, "embedding",
                "Semantic recall may request a query embedding through the model service or use a cached vector. "
                "This path is declared, not a count of embedding requests; short queries and failures may make no request."),
        _stated(MODEL_SERVICE, "provider", "embedding", _served_embedding()),
        _edge(TURN, _store_with(SemanticMemory), "recall", of_kind(recall_policy.SEMANTIC),
              f"Logged semantic recall outcomes, by outcome ({counted}). These are not counts of embedding requests or database reads."),
        _edge(TURN, _store_with(EngineChatSession), "recall", of_kind(recall_policy.ARCHIVE),
              f"Logged archive recall outcomes, by outcome ({counted})."),
    ]


def _created(column, since: datetime):
    table = column.table
    return select(literal(table.fullname), func.count()).select_from(table).where(column >= since)


async def _write_edges(source: _Source, since: datetime) -> list[dict]:
    edges, total = [], Counter()
    for key, label, tables in STORE_GROUPS:
        counted = [column_ for _, column_ in tables if column_ is not None]
        if not counted:  # a group none of whose tables is counted has no line
            continue
        rows = await source.rows(f"rows written: {label}", union_all(*(_created(column_, since) for column_ in counted)))
        parts = _by(rows, 0)
        total = None if parts is None or total is None else total + Counter({label: sum(parts.values())})
        edges.append(_edge("orm", _store(key), "write", parts, f"Rows created in the period in the tables of {label}, by table."))
    whole = _edge("api", "orm", "write", total, "Rows created in the period in all store groups, by group.")
    return [whole, *edges]


async def _post_edges(source: _Source, since: datetime) -> list[dict]:
    """Posts sent end on the endpoint of their platform: the catalog names the platforms of an endpoint."""
    ends = [end for end in _FLOW["endpoints"] if end.get("platforms")]
    rows = await source.rows("posts sent", _grouped(
        (SocialPost.platform,), SocialPost.posted_at >= since,
        SocialPost.platform.in_(sorted({platform for end in ends for platform in end["platforms"]}))))
    sent = _by(rows, 0)
    what = f"Posts sent on this platform, by the time they were posted ({_t(SocialPost)}). What readers answered is not counted."
    return [_edge("skills", _endpoint(end["key"]), "post",
                  None if sent is None else {platform: sent[platform] for platform in end["platforms"] if sent.get(platform)}, what)
            for end in ends]


async def _ticket_edges(source: _Source, since: datetime, agents: _Agents) -> list[dict]:
    queued = await source.rows("tickets queued", _grouped((TicketQueueEntry.queued_by,), TicketQueueEntry.created_at >= since))
    results = await source.rows("executor results", _grouped(
        (TicketQueueEntry.agent_id,), TicketQueueEntry.ended_at >= since, TicketQueueEntry.result_event_id.isnot(None)))
    families = (
        ("ticket", queued, f"Tickets this agent queued for the executor ({_t(TicketQueueEntry)}, rows created)."),
        ("result", results, f"Executor results this agent handed in ({_t(TicketQueueEntry)}, rows that ended with a result)."),
    )
    edges = []
    for kind, rows, what in families:
        by_node: Counter = Counter()
        for agent_id, count in rows or []:
            by_node[agents.node(agent_id, count)] += int(count)
        edges.extend(_edge(node, _store_with(TicketQueueEntry), kind, None, what, count=count) for node, count in by_node.items())
    return edges


def _store_of(name: str) -> str | None:
    """The store group a table is drawn in."""
    return next((_store(key) for key, _, tables in STORE_GROUPS if any(name == held for held, _ in tables)), None)


def _store_with(model) -> str | None:
    """The store group that holds the table of a model: a line to a store names the model it counts."""
    return _store_of(_t(model))


def _nodes(agents: _Agents) -> list[dict]:
    """The boxes of the catalog in the order of the layers, the agents and the store groups in their layers."""
    boxes = [{"id": box["id"], "layer": box["layer"], "role": box["id"], "label": box["label"], "sub": box.get("sub") or "",
              "opens": box["id"] in OPENS, "icon": box.get("icon")} for box in _FLOW["boxes"]]
    stores = [{"id": _store(key), "layer": _FLOW["stores_layer"], "role": "store", "label": label,
               "sub": f"{len(tables)} tables", "tables": [name for name, _ in tables], "opens": True,
               "icon": _FLOW["icons"].get("store")} for key, label, tables in STORE_GROUPS]
    ends = [{"id": _endpoint(end["key"]), "layer": _FLOW["endpoints_layer"], "role": "endpoint", "label": end["label"],
             "sub": end["sub"], "opens": False, "icon": end["icon"]} for end in _FLOW["endpoints"]]
    nodes: list[dict] = []
    for layer in _FLOW["layers"]:
        nodes.extend(ends if layer["key"] == _FLOW["endpoints_layer"] else [])
        nodes.extend(box for box in boxes if box["layer"] == layer["key"])
        nodes.extend(agents.nodes() if layer["key"] == _FLOW["agents_layer"] else [])
        nodes.extend(stores if layer["key"] == _FLOW["stores_layer"] else [])
    return nodes


# ── What the request log measured (16-R) ─────────────────────────────────────────────────────────

_MEASURED = _FLOW["measured"]
_LOG = workspace_catalog.value("request_log")
_EPOCH = datetime.fromtimestamp(0, timezone.utc)


class _Requests:
    """The requests of a period as the request log stored them (src/api/request_flow.py): its groups (who called
    which route, with the tables its requests read and wrote), the requests by kind of caller, and since when
    the log records. A read that fails gives None and is named in ``unavailable``."""

    NAME = "the request log"

    def __init__(self, source: _Source, since: datetime, until: datetime):
        self.source, self.since, self.until, self.cut = source, since, until, False

    async def groups(self, **asked) -> list[tuple] | None:
        """(skill, tool, agent, method, route, tables read, tables written, requests, failures, ms), within the log's limit."""
        rows = await self.source.rows(self.NAME, request_flow.paths_statement(self.since, self.until, **asked))
        most = _LOG["read"]["max_groups"]
        self.cut = rows is not None and len(rows) > most
        return rows if rows is None else rows[:most]

    async def callers(self) -> list[dict] | None:
        """The requests by kind of caller and route; the log answers its busiest groups, at most its limit: when the
        limit is reached the sums are of those groups only, and the answer says so."""
        rows = await self._asked(request_flow.measured_callers(self.source.db, self.since, self.until))
        if rows is not None and len(rows) >= _LOG["read"]["max_limit"]:
            self.source.unavailable.append(f"the requests beyond the {len(rows)} busiest routes by caller of {self.NAME}")
        return rows

    async def recording(self) -> str | None:
        """The time of the log's oldest row; None: it holds none, or it cannot be read."""
        oldest = await self._asked(request_flow.recording_since(self.source.db))
        return oldest.isoformat() if isinstance(oldest, datetime) else None

    async def _asked(self, read):
        try:
            return await read
        except Exception as exc:
            logger.warning("flow: %s could not be read: %s", self.NAME, exc)
            self.source.unavailable.append(self.NAME)
            await self.source._start_over()
            return None


def _touched(names) -> list[str]:
    return [name for name in names or () if not _ignored(name)]


async def _request_lines(requests: _Requests, edges: list[dict]) -> list[dict]:
    """The lines as the request log measured them: the requests of tools on the way from the skills into the API,
    the dashboard's requests, the requests behind the two triggers' lines (a second figure, said in the hover
    text), and the requests that read or wrote a table of a store group, beside its rows written."""
    groups, callers = await requests.groups(), await requests.callers()
    kinds, log = _MEASURED["callers"], _t(RequestLog)
    of = lambda kind: [row for row in callers or [] if row["caller"] == kinds[kind]]  # noqa: E731
    total = lambda rows: sum(row["requests"] for row in rows)  # noqa: E731
    lines = {(edge["kind"], edge["source"], edge["target"]): edge for edge in edges}
    by_skill = Counter()
    for skill, tool, _, _, _, _, _, count, _, _ in groups or []:
        if skill and tool:
            by_skill[skill] += int(count)
    asked = total(of("tool")) if callers is not None else sum(by_skill.values())
    if asked:  # the tool calls stood for these requests while none was stored
        what = (f"Requests of tools the API served in the period, by skill ({log}). Until requests were stored, this line "
                "carried the tool calls that stood for them.")
        for pair in (("skills", "api_client"), ("api_client", GUARDS_BOX), (GUARDS_BOX, "api")):
            lines.pop(("tool", *pair), None)
            lines[("request", *pair)] = _edge(*pair, "request", dict(by_skill), what, count=asked)
    if total(of("dashboard")):
        parts = Counter()
        for row in of("dashboard"):
            parts[f"{row['method']} {row['route']}"] += row["requests"]
        lines[("dashboard", "operator", "api")] = _edge(
            "operator", "api", "dashboard", dict(parts), f"Requests of the dashboard the API served in the period, by route ({log}).")
    chat = tuple(_LOG["chat_routes"])
    seconds = (
        (("schedule", "engine", TURN), "Requests of the scheduler the API served on the chat endpoint",
         None if callers is None else total([row for row in of("scheduler") if row["route"].startswith(chat)])),
        (("chat", _FLOW["entry_else"], TURN), "Requests of the chat page the API served", None if callers is None else total(of("operator_chat"))),
    )
    for key, label, count in seconds:
        if key in lines:
            lines[key] = {**lines[key], "measured": {"label": label, "count": count},
                          "what": f"{lines[key]['what']} The second figure: {label[0].lower()}{label[1:]} in the period ({log})."}
    if groups is not None:
        whole, by_store = Counter(), {}
        for _, _, _, _, _, read, written, count, _, _ in groups:
            read, written = _touched(read), _touched(written)
            whole.update({access: int(count) for access, names in (("read", read), ("write", written)) if names})
            whole["requests"] += int(count) if read or written else 0
            for store in {_store_of(name) for name in [*read, *written]} - {None}:
                held = by_store.setdefault(store, Counter())
                held["requests"] += int(count)
                held.update({access: int(count) for access, names in (("read", read), ("write", written))
                             if any(_store_of(name) == store for name in names)})
        parts = lambda held: {access: held[access] for access in ("read", "write") if held[access]}  # noqa: E731
        what = (f"Requests the API served in the period that read or wrote a table of this group through the ORM ({log}); a request "
                "that did both is one request. Not the rows written: a request may create many rows, or none.")
        lines[("touched", "api", "orm")] = _edge("api", "orm", "touched", parts(whole), what.replace("of this group ", ""), count=whole["requests"])
        for store, held in by_store.items():
            lines[("touched", "orm", store)] = _edge("orm", store, "touched", parts(held), what, count=held["requests"])
    return list(lines.values())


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
        *await _entry_edges(source, since),
        *await _model_edges(source, since),
        *await _schedule_edges(source, since, agents),
        *await _trigger_edges(source, since),
        *await _delegation_edges(source, since, agents),
        *await _tool_edges(source, since, agents),
        *await _write_edges(source, since),
        *await _recall_edges(source, since),
        *await _post_edges(source, since),
        *await _ticket_edges(source, since, agents),
    ]
    requests = _Requests(source, since, until)
    recording = await requests.recording()
    if recording:
        edges = await _request_lines(requests, edges)
    return {
        "period": {"minutes": minutes, "since": since.isoformat(), "until": until.isoformat()},
        "periods": _FLOW["periods"],
        "refresh_seconds": _FLOW["refresh_seconds"],
        "layers": [{"key": layer["key"], "label": layer["label"], **({"outside": True} if layer.get("outside") else {})}
                   for layer in _FLOW["layers"]],
        "kinds": [{"key": key, "label": label, "heading": heading, "what": what, "colour": _COLOUR[key], "both": key in _BOTH}
                  for key, label, heading, what in KINDS],
        "legend": _FLOW["legend"],
        # What the page can do with this answer: which boxes the idle switch folds or mutes, and that GET /flow/trace answers a trace.
        "idle": _FLOW["idle"],
        "trace": {"by": "route"},
        # Since when requests are measured, and the sentence of a page about it ({since}: that time).
        "recording": {"since": recording, "words": _MEASURED["since"] if recording else _MEASURED["not_yet"]},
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


def model_serving() -> tuple[dict, list] | None:
    """({model id: its provider}, the ids of the embedding models) as the catalog of models gives them through its
    loader. The provider is the entry's provider_label (a hosted provider or a local runtime), not its field
    `provider`, which names the LiteLLM service and is the same for every model. None: it cannot be read."""
    try:
        from aria_models.loader import get_provider_label
        from routers.models_config import _load_catalog

        catalog = _load_catalog()
        models = catalog.get("models") or {}
        return ({key: get_provider_label(key, catalog) for key in models},
                [key for key, entry in models.items() if "embedding" in (entry.get("type"), *(entry.get("tasks") or []))])
    except Exception as exc:
        logger.warning("flow: the providers of the models could not be read: %s", exc)
        return None


def model_routes() -> dict | None:
    """{model id: whether its calls pass the model service}, from the catalog of models: an entry's routeSkill is one of
    the values the workspace catalog names for the service (flow.gateway.service_routes). None: it cannot be read."""
    try:
        from routers.models_config import _load_catalog

        return {key: entry.get("routeSkill") in _GATES["service_routes"] for key, entry in (_load_catalog().get("models") or {}).items()}
    except Exception as exc:
        logger.warning("flow: the routes of the models could not be read: %s", exc)
        return None


def _via_service(entry, routes: dict | None) -> bool:
    """Whether a model call passes the model service: what the catalog says for its entry. A model the catalog does not
    hold, and every model while the catalog cannot be read, passes it: the service is the one door to the providers."""
    return (routes or {}).get(_name(entry), True)


def _served_embedding() -> str:
    """Where an embedding goes from the model service on, as the catalog of models gives it."""
    providers, embedding = model_serving() or ({}, [])
    names = model_names() or {}
    served = ", ".join(f"{names.get(key, key)} at {providers.get(key) or 'a provider the catalog does not name'}" for key in embedding)
    return ("The model service forwards an embedding to the runtime that serves the embedding model"
            f"{f' ({served})' if served else ''}, as the catalog of models gives it. Embedding requests are not in the usage "
            "rows: declared, not counted.")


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
# A table whose rows are not counted: a dash where its figure would stand and, as its title, why.
DASH = "\u2014"
NOT_COUNTED = "not counted: a count would read the whole table"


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
        return await _unlisted_inside(node_id, source, since, agents) if node_id in (OTHER_AGENTS, NO_AGENT) else None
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
            _group("sub_agents", "Sub-agents", f"Agents whose parent is this agent ({_t(EngineAgentState)}).",
                   [_row(agents.name(other["agent_id"]), node=f"agent:{other['agent_id']}", sub=other.get("focus_type") or "") for other in subs]),
            _group("delegated_to", "Delegated to", "Sessions its sessions started for another agent in the period.", to and _busiest(to)),
            _group("delegated_by", "Delegated by", "Sessions another agent's session started for it in the period.", by and _busiest(by)),
            _group("skills", "Skills", "The skills its row lists, with its tool calls and failures of the period "
                   f"({_t(SkillInvocation)}).", skills),
            _group("sessions", "Sessions of the period", f"Its sessions created in the period, by kind ({_t(EngineChatSession)}).",
                   None if sessions is None else _busiest([_row(kind, count=count) for kind, count in sessions.items()])),
        ],
        "children": [], "edges": [],
    }


async def _unlisted_inside(node_id: str, source: _Source, since: datetime, agents: _Agents) -> dict:
    """The tool calls of the period of the ids the agent list does not hold, by id and by skill (an agent made at
    run time is such an id); or, for the node of no agent, the tool calls whose row holds no agent id, by skill."""
    ids, nobody = sorted(agents.ids), node_id == NO_AGENT
    who = [SkillInvocation.agent_id.is_(None)] if nobody else [] if agents.listed is None else [
        SkillInvocation.agent_id.isnot(None), *([SkillInvocation.agent_id.notin_(ids)] if ids else [])]
    rows = await source.rows("tool calls", _grouped(
        (SkillInvocation.agent_id, SkillInvocation.skill_name), SkillInvocation.created_at >= since, *who))
    by_skill, by_id = _by(rows, 1), _by(rows, 0)
    total = None if by_skill is None else sum(by_skill.values())
    listed = lambda counted: None if counted is None else _busiest([_row(name, count=count) for name, count in counted.items()])  # noqa: E731
    words = agents.nobody_words(total or 0) if nobody else {
        key: value for key, value in agents.other_words(by_id or Counter()).items() if key != "count"}
    return {
        "kind": "agent", **words,
        "figures": [_figure("Tool calls of the period", total), *([] if nobody else [_figure("Ids", None if by_id is None else len(by_id))])],
        "groups": [
            *([] if nobody else [_group("ids", "The ids these rows name", "Each id the agent list does not hold, with its tool calls of the "
                                        f"period ({_t(SkillInvocation)}): an agent made at run time is not in the list.", listed(by_id))]),
            _group("skills", "By skill", ("Tool calls of the period whose row holds no agent id" if nobody else
                                          "Tool calls of the period whose row names an id the agent list does not hold")
                   + f" ({_t(SkillInvocation)}).", listed(by_skill)),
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
    what = f"Tool calls this agent made with this skill ({_t(SkillInvocation)})."
    return {
        "kind": "skills", "label": "Skills", "sub": "tools of the agents",
        "figures": [
            _figure("Skills", None if registry is None else len(registry)), _figure("Called in the period", None if calls is None else len(calls)),
            _figure("Tool calls of the period", _total(calls)), _figure("Failed tool calls", _total(calls, 1)),
        ],
        "groups": [_group("skills", "Skills", "Each skill of the manifests (aria_skills/*/skill.json): layer, tools, agents whose row "
                          f"lists it, with its tool calls and failures of the period ({_t(SkillInvocation)}).",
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
                   f"({_t(SkillInvocation)}).", _busiest(tools)),
            _group("agents", "Agents that hold it", f"Agents whose row lists the skill ({_t(EngineAgentState)}).",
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
        "kind": "engine", "label": _box("engine")["label"], "sub": _box("engine")["sub"],
        "figures": [
            _figure("Scheduled jobs", None if jobs is None else len(jobs)),
            _figure("Enabled", None if jobs is None else sum(1 for job in jobs if job[3])),
            _figure("Sessions running now", None if busy is None else len(busy)),
            _figure("Runs open now", None if runs is None else sum(int(row[-1]) for row in runs)),
        ],
        "groups": [
            _group("jobs", "Scheduled jobs", "Each job with its agent, whether it is enabled, its last state and its last run "
                   f"({_t(EngineCronJob)}).", None if ordered is None else [
                       _row(job[1] or job[0], sub=f"{agents.name(job[2])} · {state(job)}", time=_iso(job[4])) for job in ordered]),
            _group("running", "Sessions running now", "Agents the engine holds with a session of their own at this moment (the agent list).",
                   None if busy is None else [_row(agents.name(agent["agent_id"]), node=f"agent:{agent['agent_id']}",
                                                   sub=agent.get("status") or "") for agent in busy]),
            _group("runs", "Runs open now", f"Runs without an end, by agent and kind ({_t(EngineRun)}).",
                   None if runs is None else _busiest([_row(f"{agents.name(agent_id)} · {_name(kind)}", count=int(count))
                                                       for agent_id, kind, count in runs])),
        ],
        # A job says its runs of the period, as a skill says its calls; its state is its title and in the panel.
        "children": [_child(f"job:{job[0]}", job[1] or job[0], state(job) if runs_of(job) is None else f"{runs_of(job)} runs",
                            runs_of(job), role="job", title=state(job))
                     for job in sorted(ordered or [], key=lambda job: -(runs_of(job) or 0))],
        "edges": [],
    }


def _usage(since: datetime):
    return (select(ModelUsage.call_kind, ModelUsage.model, ModelUsage.response_model, ModelUsage.provider,
                   func.coalesce(func.sum(ModelUsage.input_tokens), 0),
                   func.coalesce(func.sum(ModelUsage.output_tokens), 0), func.count())
            .where(ModelUsage.created_at >= since, *_A_MODEL, _REACHED)
            .group_by(ModelUsage.call_kind, ModelUsage.model, ModelUsage.response_model, ModelUsage.provider))


NOT_IN_USAGE = "its requests are not in the usage rows"
NOT_RECORDED = "no row records it"


ANSWER_NOT_RECORDED = "model that answered not recorded"
ROUTE = "the models that answered"


async def answer_recorded(source: _Source, since: datetime) -> tuple[str | None, str | None]:
    """The times of the oldest and of the newest model row of the period that say which model answered: read when
    rows say none. Not before the first: the column is younger. Not after the last: the model service answers with the
    name that was asked for, so a call that passes it leaves no name of the model that answered."""
    rows = await source.rows("when the model that answered is recorded", select(
        func.min(ModelUsage.created_at), func.max(ModelUsage.created_at)).where(
        ModelUsage.created_at >= since, ModelUsage.response_model.isnot(None), *_A_MODEL))
    first, last = rows[0][:2] if rows and len(rows[0]) > 1 else (None, None)
    return tuple(moment.isoformat() if isinstance(moment, datetime) else None for moment in (first, last))


def _route_group(entry: str, shown: str, answers: Counter) -> dict:
    """An entry of the catalog of models is the route a call was asked through, not a model: its display name, then the
    models that answered through it with their rows."""
    return _group(f"route:{entry}", f"{shown} → {ROUTE}", "The model rows of the period asked through this entry of the catalog of "
                  "models, by the model that answered; a row older than the recording names none.",
                  _busiest([_row(label, count=count) for label, count in answers.items()]))


async def _models_inside(node_id: str, source: _Source, since: datetime) -> dict:
    """The providers, and the models behind them: the model rows of the period that reached a provider. A model is
    the model that answered, as the row names it; a row that names none counts under the entry of the catalog it
    was asked through, by that entry's display name (never its alias), as "not recorded". A provider is the one the
    catalog gives the entry, else the one the row names. What the catalog names and no row does stands at 0."""
    names, serving, box, routes = model_names(), model_serving(), _box(node_id), model_routes()
    if names is None:
        source.unavailable.append("the model catalog")
    providers, embedding = serving or ({}, [])
    rows = await source.rows("provider requests", _usage(since))
    by_model = node_id == MODELS_BOX
    shown = lambda entry: (names or {}).get(entry, entry)  # noqa: E731
    used: dict = {}
    labels: dict = {}

    def one(key: str, label: str) -> dict:
        return used.setdefault(key, {"label": label, "count": 0, "in": 0, "out": 0, "with": set(), "unrecorded": False})

    # The rows of each provider and model together (a line from a provider to one of its models), of each provider by
    # the way they reached it (from the model service; or straight from her gateway for a model the catalog routes so),
    # and of each route by who answered.
    pairs, through, aside, asked = Counter(), Counter(), Counter(), {}
    beside = {gate["kind"] for gate in _GATES["beside"]}
    for kind, entry, answered, provider, tokens_in, tokens_out, count in rows or []:
        entry = _name(entry)
        served = providers.get(entry) or _name(provider)
        key, label = (answered, answered) if answered else (entry, shown(entry))
        labels[key] = label
        held = one(key, label) if by_model else one(served, served)
        held["count"], held["in"], held["out"] = held["count"] + int(count), held["in"] + int(tokens_in), held["out"] + int(tokens_out)
        held["with"].add(served if by_model else label)
        held["unrecorded"] = held["unrecorded"] or (by_model and not answered)
        if by_model and answered:  # on its box a model that answered is named without its vendor: the title and the lists say it whole
            held["short"] = answered.rsplit("/", 1)[-1]
        pairs[served, key] += int(count)
        (aside if kind in beside or _via_service(entry, routes) else through)[served] += int(count)
        asked.setdefault((served, entry), Counter())[label if answered else ANSWER_NOT_RECORDED] += int(count)
    for entry, provider in providers.items():
        labels.setdefault(entry, shown(entry))
        (one(entry, shown(entry)) if by_model else one(provider, provider))["with"].add(provider if by_model else shown(entry))
    silent = set(embedding) if by_model else set()
    first, last = await answer_recorded(source, since) if any(held["unrecorded"] for held in used.values()) else (None, None)
    when = (f"it is recorded from {first} to {last}: not before, and not since the calls pass the model service, which answers with "
            "the name that was asked for") if first else ""

    def row(key: str, held: dict) -> dict:
        beside_it = ", ".join(sorted(held["with"]))
        if key in silent and not held["count"]:
            return _row(held["label"], key=key, count=None, sub=beside_it, uncounted=NOT_IN_USAGE)
        words = [ANSWER_NOT_RECORDED] if held["unrecorded"] else []
        return _row(held["label"], count=held["count"], key=key, tokens_in=held["in"], tokens_out=held["out"],
                    sub=" · ".join([*words, f"{held['in']} tokens in · {held['out']} out", beside_it]),
                    **({"unrecorded": True} if held["unrecorded"] else {}), **({"short": held["short"]} if held.get("short") else {}))

    # Most-used first; the models that answered before the rows that do not say which model answered.
    listed = None if rows is None else sorted(_busiest([row(key, held) for key, held in used.items()]), key=lambda row: bool(row.get("unrecorded")))
    prefix = "model" if by_model else "provider"
    what = f"Model rows of the period that reached a provider ({_t(ModelUsage)}: every model row but those her gateway kept back)."

    def lists(key: str) -> list[dict]:
        """What the panel of a child lists: a model its provider; a provider its models, then each route through it."""
        if by_model:
            mine = [_row(provider, count=count) for (provider, model), count in pairs.items() if model == key]
            mine = mine or [_row(provider) for provider in sorted(used[key]["with"])]
            return [_group("providers", "Its provider", "The provider that answers for this model, with the model rows of the period.", _busiest(mine))]
        return [_group("models", "Its models", "The models that answered behind this provider, with the model rows of the period of each; "
                       f"\"{ANSWER_NOT_RECORDED}\": the row is older than the recording.",
                       _busiest([_row(labels[model], count=count) for (provider, model), count in pairs.items() if provider == key])),
                *(_route_group(entry, shown(entry), answers) for (provider, entry), answers in asked.items() if provider == key)]

    def child(row: dict) -> dict:
        node, label, count = f"{prefix}:{row['key']}", row["label"], row["count"]
        if "uncounted" in row:
            return _child(node, label, DASH, None, role=prefix, counted=False, title=f"{row['sub']}: {NOT_IN_USAGE}", groups=lists(row["key"]))
        if row.get("unrecorded"):
            # Its name is the display name of the catalog's entry; which model answered these rows was not recorded: its
            # title, its tip and the lists say so (a child is one line: its name and its figure).
            return _child(node, label, f"{count:,}", count, role=prefix, groups=lists(row["key"]), note=ANSWER_NOT_RECORDED,
                          title=f"{label}: {ANSWER_NOT_RECORDED} for {count:,} model rows of the period" + (f"; {when}" if when else ""))
        # Its figure alone beside its name: the name of a provider or a model needs the room; the title says both whole.
        return _child(node, row.get("short", label), f"{count:,}", count, role=prefix, title=f"{label}: {count:,} model rows of the period",
                      groups=lists(row["key"]))

    # The lines of an open box. Models: from each provider to each of its models (the box of the providers stands for a
    # provider while it is closed). Providers: into each provider from her gateway and from the model service, and from
    # each provider on to the box of the models (the models' own lines take over when that box is open too).
    from_provider = lambda provider, target, count: {  # noqa: E731
        **_edge(f"provider:{provider}", target, "model", None, what, count=count), "source_box": "provider"}
    if by_model:
        edges = [from_provider(provider, f"model:{model}", count) for (provider, model), count in pairs.items() if count]
    else:
        edges = [*(_edge("gateway", f"provider:{provider}", "model", None, what, count=count) for provider, count in through.items() if count),
                 *(_edge(MODEL_SERVICE, f"provider:{provider}", "model", None, what, count=count) for provider, count in aside.items() if count),
                 *(from_provider(provider, MODELS_BOX, through[provider] + aside[provider])
                   for provider in dict.fromkeys([*through, *aside]) if through[provider] + aside[provider])]
    return {
        "kind": "models", "label": box["label"], "sub": box["sub"],
        "figures": [
            _figure("Models used" if by_model else "Providers used", None if rows is None else sum(1 for held in used.values() if held["count"])),
            _figure("Model calls", None if rows is None else sum(one["count"] for one in used.values())),
            _figure("Tokens in", None if rows is None else sum(one["in"] for one in used.values())),
            _figure("Tokens out", None if rows is None else sum(one["out"] for one in used.values())),
            *([_figure("Models of the catalog", None if names is None else len(names))] if by_model else []),
            *([_figure("Model that answered recorded from", first, time=True), _figure("Model that answered recorded to", last, time=True)]
              if by_model and first else []),
        ],
        "groups": [_group("models" if by_model else "providers", "Models" if by_model else "Providers",
                          f"{what} A model is the model that answered, as the row names it; where the row names none, the entry of the "
                          "catalog it was asked through, by its display name. A provider is the one the catalog gives the entry, else the "
                          "one the row names. Which model answered is recorded from the first to the last row of the period that "
                          "names one (the figures above): not before, and not since the calls pass the model service, which answers "
                          "with the name that was asked for.", listed)],
        "children": [child(row) for row in listed or []],
        "edges": edges,
    }


async def _gateway_inside(source: _Source, since: datetime) -> dict:
    """Her model gateway: every model row of the period whose call entered it, by class or kind; of them the requests
    counted against her allowance and what kept a call back (the catalog names the kinds); what holds one back
    without a row; and the kinds whose calls go beside her gateway."""
    box = _box("gateway")
    rows = await source.rows("model rows", _model_rows(since))
    beside = {gate["kind"] for gate in _GATES["beside"]}
    through = None if rows is None else [row for row in rows if row[0] not in beside]
    by_kind = _split(through, lambda row: row[0])
    by_part = _split(through, lambda row: _part(row[0], row[1]))
    recorded = await kind_recorded_since(source, since) if by_kind and by_kind.get(None) else None
    held = _busiest([_row(gate["label"], key=gate["kind"], sub=gate["what"], count=None if by_kind is None else by_kind.get(gate["kind"], 0))
                     for gate in _GATES["refusals"]])
    silent = [_row(gate["label"], key=gate["key"], sub=gate["what"], count=None, uncounted=NOT_RECORDED) for gate in _GATES["unstored"]]
    aside = [_row(gate["kind"], sub=gate["what"], count=None if rows is None else sum(int(row[-1]) for row in rows if row[0] == gate["kind"]))
             for gate in _GATES["beside"]]

    def child(row: dict) -> dict:
        quiet = "uncounted" in row
        sub = DASH if quiet else "not available" if row["count"] is None else f"{row['count']} kept back"
        return _child(f"gate:{row['key']}", row["label"], sub, row["count"], role="gate",
                      title=f"{row['sub']} ({NOT_RECORDED})" if quiet else row["sub"], **({"counted": False} if quiet else {}))

    # The routes: an entry of the catalog is what a call was asked through; the models that answered are behind it.
    names, routes = model_names() or {}, {}
    for kind, entry, answered, _, _, _, count in await source.rows("provider requests", _usage(since)) or []:
        if kind not in beside:
            routes.setdefault(_name(entry), Counter())[answered or ANSWER_NOT_RECORDED] += int(count)
    table = _t(ModelUsage)
    return {
        "kind": "gateway", "label": box["label"], "sub": box["sub"],
        "figures": [
            _figure("Model rows of the period", None if by_kind is None else sum(by_kind.values())),
            _figure("Requests counted against her allowance", None if by_kind is None else sum(by_kind.get(kind, 0) for kind in PROVIDER_REQUEST_KINDS)),
            _figure("Kept back or refused", None if by_kind is None else sum(row["count"] for row in held)),
            _figure("Kind not recorded", None if by_kind is None else by_kind.get(None, 0)),
            *([_figure("Kind recorded since", recorded, time=True)] if recorded else []),
        ],
        "groups": [
            _group("guards", "Guards of a model call", "What kept a call back in the period, by the kind of the usage row that "
                   f"records it ({table}); then what holds one back and writes no row.", [*held, *silent]),
            _group("classes", "Model rows by class or kind", f"Every model row of the period whose call entered her gateway ({table}), by "
                   f"request class where one is stored, else by the kind of the row as stored, else \"{KIND_NOT_RECORDED}\": the class and the "
                   "kind are stored only since the time above. The requests counted against her allowance are a part of them.",
                   None if by_part is None else _busiest([_row(name, count=count) for name, count in by_part.items()])),
            _group("beside", "Beside her gateway", f"Model rows of the period whose calls do not pass her gateway, by kind ({table}).", aside),
            *(_route_group(entry, names.get(entry, entry), answers) for entry, answers in routes.items()),
        ],
        "children": [child(row) for row in [*held, *silent]], "edges": [],
    }


def _api_routes(routes) -> list:
    """The routes of the application's routers. An included router is held whole by a FastAPI that
    keeps it (``original_router``) and as its routes by one that copies them; a mount holds ``routes``."""
    found = []
    for route in routes:
        inner = getattr(getattr(route, "original_router", None), "routes", None) or getattr(route, "routes", None)
        found.extend([route] if isinstance(route, APIRoute) else _api_routes(inner or []))
    return found


def _api_inside(app, callers: list[dict] | None = None) -> dict:
    """The routers of the application with their number of routes, read from the application itself, and, when the
    request log records (``callers``: its requests of the period by route), the requests the API served on the
    routes of each, with those it refused or that failed. Without it a router has no count."""
    routes = _api_routes(app.routes)
    router_of = {declared_code.route_key(method, route.path): route.endpoint.__module__.rsplit(".", 1)[-1]
                 for route in routes for method in route.methods or ()}
    counted: Counter = Counter(route.endpoint.__module__.rsplit(".", 1)[-1] for route in routes)
    box = {"kind": "api", "label": _box("api")["label"], "sub": _box("api")["sub"], "edges": []}
    figures = [_figure("Routers", len(counted)), _figure("Routes", sum(counted.values()))]
    what = "The modules whose routes the application serves, with their number of routes"
    if callers is None:
        routers = _busiest([_row(name, count=count) for name, count in counted.items()])
        return {**box, "figures": figures, "groups": [_group("routers", "Routers", f"{what}.", routers)],
                "children": [_child(f"router:{row['label']}", row["label"], f"{row['count']} routes", None, role="router", no_count=True)
                             for row in routers]}
    served, elsewhere = {name: [0, 0] for name in counted}, [0, 0]
    for row in callers:
        pair = served.get(router_of.get(declared_code.route_key(row["method"], row["route"])), elsewhere)
        pair[0], pair[1] = pair[0] + row["requests"], pair[1] + row["failures"]
    routers = _busiest([_row(name, count=pair[0], failures=pair[1], sub=f"{counted[name]} routes") for name, pair in served.items()])
    sub = lambda row: f"{row['count']} · {row['failures']} failed" if row["failures"] else f"{row['count']} requests"  # noqa: E731
    return {
        **box,
        "figures": [*figures, _figure("Requests of the period", sum(pair[0] for pair in served.values()) + elsewhere[0]),
                    _figure("Failed requests", sum(pair[1] for pair in served.values()) + elsewhere[1]),
                    _figure("Requests on no route of a router", elsewhere[0])],
        "groups": [_group("routers", "Routers", f"{what} and the requests the API served on them in the period, with those it "
                          f"refused or that failed ({_t(RequestLog)}).", routers)],
        "children": [_child(f"router:{row['label']}", row["label"], sub(row), row["count"], role="router", failures=row["failures"],
                            **({"title": f"{row['count']} requests, {row['failures']} of them refused or failed"} if row["failures"] else {}))
                     for row in routers],
    }


NOT_STORED = "declared in the code: its refusals are not stored"


def _refusal_reading():
    """The reading of GET /security-events/guards: the guards that store their refusals with their words, the
    rows of one guard and what one row counts; None when it cannot be had here."""
    try:
        from aria_engine import guard_events
        from routers.security import _guard_rows, _refusals

        return dict(guard_events.GUARDS), _guard_rows, _refusals
    except Exception as exc:
        logger.warning("flow: the reading of the guards could not be had: %s", exc)
        return None


async def _guards_inside(source: _Source, since: datetime) -> dict:
    """The entrance of the API: each guard that stores its refusals with those of the period, then what stores
    none: the security middleware (the catalog names it) and a guard the code declares (declared_map.py)."""
    box, reading = _box(GUARDS_BOX), _refusal_reading()
    if reading is None:
        source.unavailable.append("the guards that store their refusals")
    stored, of_guard, refusals = reading or ({}, None, None)
    counted = {}
    for guard in stored:
        rows = await source.rows("refusals of the guards", select(func.coalesce(func.sum(refusals(SecurityEvent)), 0)).where(
            of_guard(guard, SecurityEvent), SecurityEvent.created_at >= since))
        counted[guard] = None if rows is None else int(rows[0][0] or 0) if rows else 0
    known = [count for count in counted.values() if count is not None]
    unstored = (*((one["key"], one["label"], one["what"]) for one in _FLOW["entrance"]),
                *((guard, guard, words) for guard, words in declared_code.GUARDS.items() if guard not in stored))
    rows = _busiest([_row(guard, key=guard, count=counted[guard], sub=words) for guard, words in stored.items()]) + [
        _row(label, key=key, count=None, sub=words, uncounted=NOT_STORED) for key, label, words in unstored]

    def child(row: dict) -> dict:
        silent = "uncounted" in row
        sub = DASH if silent else "not available" if row["count"] is None else f"{row['count']} refused"
        return _child(f"guard:{row['key']}", row["label"], sub, row["count"], role="guard",
                      title=f"{row['sub']} ({NOT_STORED})" if silent else row["sub"], **({"counted": False} if silent else {}))

    return {
        "kind": GUARDS_BOX, "label": box["label"], "sub": box["sub"],
        "figures": [
            _figure("Guards", len(rows)), _figure("Guards that store their refusals", len(stored) if reading else None),
            _figure("Refusals of the period", sum(known) if len(known) == len(stored) and reading else None),
            _figure("Guards that refused", sum(1 for count in known if count) if len(known) == len(stored) and reading else None),
        ],
        "groups": [_group("guards", "Guards", "Each guard that stores its refusals with those of the period "
                          f"({_t(SecurityEvent)}: a row is one refusal, or as many as it counts of the same one), then the "
                          "guards the code declares that store none.", rows)],
        "children": [child(row) for row in rows], "edges": [],
    }


def _estimates(schemas: list[str]):
    """The rows of each table as the database's own statistics estimate them: no table is counted."""
    return (select(column("schemaname"), column("relname"), column("n_live_tup"))
            .select_from(table("pg_stat_user_tables")).where(column("schemaname").in_(schemas)))


async def _store_inside(node_id: str, source: _Source, since: datetime) -> dict | None:
    group = next((group for group in STORE_GROUPS if _store(group[0]) == node_id), None)
    if group is None:
        return None
    _, label, held = group
    counted = [column_ for _, column_ in held if column_ is not None]
    written = _by(await source.rows(f"rows written: {label}", union_all(*(_created(column_, since) for column_ in counted))), 0) if counted else None
    stats = await source.rows("row estimates", _estimates(sorted({name.split(".")[0] for name, _ in held})))
    estimate = None if stats is None else {f"{schema}.{name}": int(rows) for schema, name, rows in stats}
    about = lambda name: "estimate not available" if estimate is None or name not in estimate else f"about {estimate[name]} rows"  # noqa: E731
    # A table whose rows are not counted (the catalog's rule) says so; it is neither idle nor busy.
    tables = [_row(name, count=None if column_ is None or written is None else written.get(name, 0), sub=about(name),
                   estimate=None if estimate is None else estimate.get(name),
                   **({} if column_ is not None else {"uncounted": NOT_COUNTED})) for name, column_ in held]
    what = "Rows created in this table in the period."
    return {
        "kind": "store", "label": label, "sub": f"{len(held)} tables",
        "figures": [
            _figure("Tables", len(held)),
            _figure("Rows, estimated", None if estimate is None else sum(estimate.get(name, 0) for name, _ in held)),
            _figure("Rows written in the period", None if written is None else sum(written.values())),
        ],
        "groups": [_group("tables", "Tables", "Each table the ORM maps into this group (the catalog's rule) with the rows the "
                          "database's own statistics estimate (pg_stat_user_tables, not a count) and, where the catalog "
                          "counts them, the rows created in the period.", tables)],
        "children": [_child(f"table:{row['label']}", row["label"].split(".")[-1],
                            DASH if "uncounted" in row else f"{row['count']} written", row["count"], role="table",
                            **({"counted": False, "title": NOT_COUNTED} if "uncounted" in row else {}))
                     for row in _busiest(tables) if row["count"] is not None or "uncounted" in row],
        "edges": [_edge("orm", f"table:{row['label']}", "write", None, what, count=row["count"]) for row in tables if row["count"]],
    }


async def _endpoint_inside(node_id: str, source: _Source, since: datetime) -> dict | None:
    """An endpoint outside Aria: the tool calls of the period of the skills that reach it, by tool, with their
    failures, and the posts sent on its platforms. Which site or address a call asked for is not read: the row
    of a tool call does not say it, and the arguments of a call are not read from the messages."""
    end = next((end for end in _FLOW["endpoints"] if _endpoint(end["key"]) == node_id), None)
    if end is None:
        return None
    registry = skill_registry()
    if registry is None:
        source.unavailable.append("the skill registry")
    rows = await source.rows("tool calls", _tool_calls(SkillInvocation.skill_name, SkillInvocation.tool_name, where=(
        SkillInvocation.skill_name.in_(end["skills"]), SkillInvocation.created_at >= since)))
    called: dict = {}
    for skill, tool, success, count in rows or []:
        pair = called.setdefault((_name(skill), _name(tool)), [0, 0])
        pair[0], pair[1] = pair[0] + int(count), pair[1] + (int(count) if success is False else 0)
    declared_tools = [(skill["name"], tool) for skill in registry or [] if skill["name"] in end["skills"] for tool in skill.get("tools") or []]
    tools = None if rows is None else _busiest([
        _row(tool, sub=skill, count=called.get((skill, tool), [0, 0])[0], failures=called.get((skill, tool), [0, 0])[1],
             trace=f"tool:{skill}:{tool}") for skill, tool in [*declared_tools, *sorted(set(called) - set(declared_tools))]])
    posts = None
    if end.get("platforms"):
        posts = _by(await source.rows("posts sent", _grouped(
            (SocialPost.platform,), SocialPost.posted_at >= since, SocialPost.platform.in_(end["platforms"]))), 0)
    return {
        "kind": "endpoint", "label": end["label"], "sub": end["sub"],
        "figures": [
            _figure("Tool calls of the period", None if rows is None else sum(pair[0] for pair in called.values())),
            _figure("Failed tool calls", None if rows is None else sum(pair[1] for pair in called.values())),
            *([_figure("Posts sent in the period", None if posts is None else sum(posts.values()))] if end.get("platforms") else []),
        ],
        "groups": [
            _group("tools", "Calls by tool", f"The tools of the skills that reach it, with their calls and failures of the period "
                   f"({_t(SkillInvocation)}). Which site or address a call asked for is not stored with it.", tools),
            _group("skills", "Skills that reach it", "The skills the catalog names for this endpoint; each calls it itself, not through the API.",
                   [_row(skill, node=f"skill:{skill}") for skill in end["skills"]]),
        ],
        "children": [], "edges": [],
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
    if node_id == "gateway":
        return await _gateway_inside(source, since)
    if node_id in ("provider", MODELS_BOX):
        return await _models_inside(node_id, source, since)
    if node_id == "api":
        requests = _Requests(source, since, datetime.now(timezone.utc))
        return _api_inside(app, await requests.callers() if await requests.recording() else None)
    if node_id == GUARDS_BOX:
        return await _guards_inside(source, since)
    if node_id.startswith("store:"):
        return await _store_inside(node_id, source, since)
    if node_id.startswith("endpoint:"):
        return await _endpoint_inside(node_id, source, since)
    return _plain_inside(node_id, agents)


def _drawn(inside: dict) -> dict:
    """The children a page draws under the open node, within the catalog's number, and the edges that reach them."""
    kept = inside["children"][:_FLOW["children"]]
    ids = {child["id"] for child in kept}
    # idle: the children whose count of the period is 0 and those that are not counted, drawn or not: what
    # "Hide idle" of a page hides. limit: the children a page draws under one node at most.
    return {"children": kept, "more_children": len(inside["children"]) - len(kept), "limit": _FLOW["children"],
            "idle": sum(1 for child in inside["children"] if child.get("count") == 0 or child.get("counted") is False),
            "edges": [edge for edge in inside["edges"] if (edge["target"] in ids or edge["source"] in ids) and edge["count"]]}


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
        "what": next((one.get("what") for one in [*_FLOW["boxes"], *({**end, "id": _endpoint(end["key"])} for end in _FLOW["endpoints"])]
                      if one["id"] == node_id), None),
        "link": links.get(node_id) or links.get(inside["kind"]),
        "unavailable": [*([] if listed is not None else ["the agent list"]), *source.unavailable],
    }


# ── The trace (16-T): one item followed through every layer, both ways ───────────────────────────

MEASURED, DECLARED = "measured", "declared"
BY_AGENT = "by agent and time"
BY_REQUEST = "in the request log"
BY_MODEL_ROW = "of the model rows"
_TRACE = _FLOW["trace"]
# The two bases of a step and the groups of a path, with the words of the catalog. A page draws a
# measured step solid with its count, a declared one dashed with none.
BASES = tuple((key, _TRACE["bases"][key]["label"], _TRACE["bases"][key]["what"]) for key in (MEASURED, DECLARED))
SESSION_BASES = {MEASURED: _TRACE["bases"]["session_measured"]}
PATH = tuple((group["key"], group["label"]) for group in _TRACE["path"])
TRACE_NOTE = (
    "A measured step is counted from stored rows of the period and carries its count: runs, sessions, tool calls and, "
    "since the request log records (recording_since), the requests of a tool on a route and the tables a request read "
    "or wrote. A declared step is read from the code and carries none: it says the code can go that way, not that "
    "anything went; a step of that half stays declared where the log holds no row of the period for it."
)
_WHAT = {
    "run": f"Runs of this job the scheduler started for this agent ({_t(EngineRun)}; a skipped cycle is not counted).",
    "delegation": "Sessions a session of the first agent started for the second (sessions that name their starter).",
    "tool": f"Calls of this tool stored with the messages of the sessions ({_t(EngineChatMessage)} and its archive).",
    "gone": f"Calls of this tool by this agent between the start and the end of the runs ({_t(SkillInvocation)}). "
            "The messages of the session are gone and the row names the agent, not the session: this is by agent and time.",
    "chat": f"Messages written to her in this conversation ({_t(EngineChatMessage)}); her answer goes back the same way.",
    "model_answers": f"Answers of the model stored in this conversation ({_t(EngineChatMessage)}): one for each step of hers. A request that "
                     "failed leaves none.",
    "holds": "The agent's row lists the skill of this tool (the agent list). Not a call.",
    "job": f"The job is scheduled for this agent ({_t(EngineCronJob)}). Not a run.",
    "request": "The tool's handler calls this route (read from the code of the skill). The request log holds no row of the period for it.",
    "leaves": "Calls of this tool, whose skill reaches this endpoint itself (the catalog names the skills of an endpoint): the "
              "tool calls stored with the messages where it is measured. What the endpoint answered is not stored.",
    "read": "The route's handler reads this table (read from the code of the router).",
    "write": "The route's handler writes this table (read from the code of the router).",
    "model": f"Model rows of the runs of this trace ({_t(ModelUsage)}; a row is tied to a run by its run id, {_t(EngineRun)}). "
             "A call her gateway kept back stops at her gateway.",
    # Measured (16-R): what the request log stored in the period.
    "request_measured": f"Requests of this tool the API served on this route in the period ({_t(RequestLog)}).",
    "read_measured": f"Requests the API served on this route in the period that read this table through the ORM ({_t(RequestLog)}).",
    "write_measured": f"Requests the API served on this route in the period that wrote this table through the ORM ({_t(RequestLog)}).",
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


def _runs(since, *where):
    """Runs by job, agent and session, with their first start, their last end and their number."""
    return (select(EngineRun.job_id, EngineRun.agent_id, EngineRun.session_id, EngineRun.kind, func.min(EngineRun.started_at),
                   func.max(func.coalesce(EngineRun.ended_at, func.now())), func.count())
            .where(*([EngineRun.started_at >= since] if since is not None else []),
                   EngineRun.outcome.is_distinct_from(engine_runs.SKIPPED), *where)
            .group_by(EngineRun.job_id, EngineRun.agent_id, EngineRun.session_id, EngineRun.kind).limit(_TRACE["runs"]))


def _run_models(since, *where):
    """The model rows of the runs that match, by kind, provider and model: rows, those that failed, tokens in and out.
    A model row is tied to a run by its run id; a row without one belongs to no trace."""
    return (select(ModelUsage.call_kind, ModelUsage.provider, ModelUsage.model, ModelUsage.response_model, func.count(),
                   func.count().filter(ModelUsage.success.is_(False)),
                   func.coalesce(func.sum(ModelUsage.input_tokens), 0), func.coalesce(func.sum(ModelUsage.output_tokens), 0))
            .select_from(ModelUsage).join(EngineRun, EngineRun.id == ModelUsage.run_id)
            .where(*_A_MODEL, *([ModelUsage.created_at >= since] if since is not None else []), *where)
            .group_by(ModelUsage.call_kind, ModelUsage.provider, ModelUsage.model, ModelUsage.response_model).limit(_TRACE["runs"]))


def _model_answers(sessions):
    """The answers of the model in these chats, as _run_models answers its rows: for a chat turn, whose model rows name no run."""
    message = EngineChatMessage
    return (select(literal(None), literal(None), message.model, literal(None), func.count(), literal(0),
                   func.coalesce(func.sum(message.tokens_input), 0), func.coalesce(func.sum(message.tokens_output), 0))
            .where(message.session_id.in_(sessions), message.role == "assistant", message.model.isnot(None), message.tokens_input > 0)
            .group_by(message.model).limit(_TRACE["runs"]))


async def untied_model_rows(source: _Source, since: datetime, until: datetime | None = None) -> int | None:
    """The model rows of that time that have no run (an operator's chat turn, a row older than the runs): they cannot be tied to an item."""
    rows = await source.rows("model rows without a run", select(func.count()).select_from(ModelUsage).where(
        ModelUsage.run_id.is_(None), *_A_MODEL, ModelUsage.created_at >= since,
        *([ModelUsage.created_at <= until] if until is not None else [])))
    return None if rows is None else int(rows[0][0]) if rows else 0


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
        # The tables a trace that began at a table keeps to.
        self.only: set | None = None
        # The sessions on the way down (those of the item and those they started), and the time of one conversation.
        self.sessions: set = set()
        self.span: tuple | None = None
        self._counted_calls: set = set()

    # The nodes of a path: each names the boxes of the drawing it stands in, nearest first.
    def node(self, node_id: str, kind: str, label, sub: str = "", at=(), **more) -> str:
        self.nodes.setdefault(node_id, {"id": node_id, "kind": kind, "label": _name(label), "sub": sub or "", "at": list(at), **more})
        return node_id

    def job(self, job_id) -> str:
        name = (self.jobs.get(job_id) or (None,))[0]
        return self.node(f"job:{job_id}", "job", name or job_id, at=(f"job:{job_id}", "engine"))

    def agent(self, agent_id) -> str:
        node = self.agents.node(agent_id)
        return self.node(node, "agent", self.agents.words(node, agent_id), at=(node,))

    def tool(self, tool_id: str) -> str:
        _, skill, tool = tool_id.split(":", 2)
        return self.node(tool_id, "tool", tool, sub=skill, at=(f"skill:{skill}", "skills"))

    def route(self, key: str) -> str:
        route = self.mapped["routes"][key]
        return self.node(route["id"], "route", key, sub=route["router"], at=(f"router:{route['router']}", "api"))

    def table(self, name: str) -> str:
        return self.node(f"table:{name}", "table", name, at=[box for box in (f"table:{name}", _store_of(name)) if box],
                         short=name.split(".")[-1])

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

    def _once(self, session_id, tool_calls):
        """The calls of a message that no other message named: the last message of a turn holds all calls of the turn again."""
        if isinstance(tool_calls, str):
            try:
                tool_calls = json.loads(tool_calls)
            except ValueError:
                return []
        fresh = []
        for call in tool_calls if isinstance(tool_calls, list) else []:
            key = (str(session_id), call["id"]) if isinstance(call, dict) and call.get("id") else None
            if key is None or key not in self._counted_calls:
                fresh.append(call)
                self._counted_calls.add(key)
        return fresh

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
            tools = [tool for tool in map(_tool_id, _called(self._once(session_id, tool_calls))) if wanted is None or wanted(tool)]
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
            self.sessions.update(level)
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
        self.span = (began, last)
        sessions = {str(ids[0]): self.agent(agent_id)}
        self.label = f"Conversation of {self.agents.name(agent_id)}"
        for door, count in (await _entries(self.source, session=ids[0]) or {}).items():
            box = next((end for end in _FLOW["endpoints"] if _endpoint(end["key"]) == door), None) or _box(door)
            self.step(self.node(door, "entry", box["label"], sub=box["sub"], at=(door,)), sessions[str(ids[0])], "chat", MEASURED, _WHAT["chat"], count)
        await self.up(sessions)
        await self.down(sessions, [])
        # Whether a call failed is stored by agent, not by session (the rows of the tool calls).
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
            if (only is None or link["table"] in only) and not _ignored(link["table"]):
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
        for end in _FLOW["endpoints"]:
            self.leaves(end)

    def leaves(self, end: dict) -> None:
        """The tools of the trace whose skill reaches this endpoint go on to it: measured where their calls are."""
        tools = [node["id"] for node in list(self.nodes.values()) if node["kind"] == "tool" and node["sub"] in end["skills"]]
        if not tools:
            return
        target = self.node(_endpoint(end["key"]), "endpoint", end["label"], sub=end["sub"], at=(_endpoint(end["key"]),))
        for tool_id in tools:
            called = sum(step["count"] for key, step in self.steps.items() if key[0] == "tool" and key[2] == tool_id and key[3] == MEASURED)
            self.step(tool_id, target, "leaves", MEASURED if called else DECLARED, _WHAT["leaves"], called)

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

    # ── The model calls of the runs (16-X) ──
    def models(self, rows: list[tuple] | None, words: str = "model") -> None:
        """A trace ends with its model calls: the model rows of its runs, from the turn to her gateway, on to the
        model service, the provider and the model, measured. As in the layers: a call her gateway kept back stops at
        her gateway, a model the catalog routes otherwise goes from her gateway straight to its provider, and a kind
        that enters beside her gateway starts where the catalog says, at the model service."""
        names, providers, routes = model_names() or {}, (model_serving() or ({}, []))[0], model_routes()
        beside = {gate["kind"]: gate for gate in _GATES["beside"]}
        box = lambda box_id, kind: self.node(box_id, kind, _box(box_id)["label"], at=(box_id,))  # noqa: E731
        for kind, provider, model, answered, count, failed, tokens_in, tokens_out in rows or []:
            gate, entry = beside.get(kind), _name(model)
            start = box(gate["from"], "box") if gate else box(TURN, "turn")
            door = box(MODEL_SERVICE, "service") if gate else box("gateway", "gateway")
            step = lambda *way, words=words: self._model_step(*way, words=words)  # noqa: E731
            step(start, door, count, failed, () if gate else _TURN_GUARDS)
            if kind in _UNSENT:
                continue
            if not gate and _via_service(entry, routes):  # her gateway hands the call to the model service, as the catalog routes its model
                step(door, box(MODEL_SERVICE, "service"), count, failed)
                door = MODEL_SERVICE
            behind = providers.get(entry) or _name(provider)
            there = self.node(f"provider:{behind}", "provider", behind, at=(f"provider:{behind}", "provider"))
            # The model is the one that answered; where the row names none, the catalog's entry by its display name.
            key, label, sub = (answered, answered, behind) if answered else (entry, names.get(entry, entry), f"{behind} · {ANSWER_NOT_RECORDED}")
            model_node = self.node(f"model:{key}", "model", label, sub=sub, at=(f"model:{key}", MODELS_BOX), tokens_in=0, tokens_out=0,
                                   short=label.rsplit("/", 1)[-1] if answered else label)
            step(door, there, count, failed)
            step(there, model_node, count, failed)
            held = self.nodes[model_node]
            held["tokens_in"], held["tokens_out"] = held["tokens_in"] + int(tokens_in), held["tokens_out"] + int(tokens_out)

    def _model_step(self, source: str, target: str, count, failed, guards=(), words: str = "model") -> None:
        self.step(source, target, "model", MEASURED, _WHAT[words], count, guards)
        if failed:
            held = self.steps[("model", source, target, MEASURED)]
            held.update(failures=held.get("failures", 0) + int(failed), failures_by=BY_MODEL_ROW)

    # ── Measured by the request log (16-R) ──
    def measure(self, groups: list[tuple] | None) -> None:
        """What the request log stored makes the declared half measured: a step tool → route carries the requests of
        the tool on the route, a step route → table the requests on the route that read or wrote the table; read or
        write is what the row says, not what the code reads. A step the log holds no row for stays declared.
        Taken: the requests of a tool of the trace and those on a route of the trace."""
        for skill, tool, _, method, route, read, written, requests, failures, _ in groups or []:
            key = declared_code.route_key(method, route)
            if key not in self.mapped["routes"]:
                continue
            # The log names a tool as the model called it, with its skill before it.
            entry, tool_id = self.mapped["routes"][key], f"tool:{skill}:{tool.removeprefix(f'{skill}__')}" if skill and tool else None
            if tool_id not in self.nodes and entry["id"] not in self.nodes:
                continue
            self.route(key)
            if tool_id:
                self._counted(self.tool(tool_id), entry["id"], "request", requests, failures, entry["guards"])
            for access, names in (("read", read), ("write", written)):
                for name in _touched(names):
                    if name in Memory.metadata.tables and (self.only is None or name in self.only):
                        self._counted(entry["id"], self.table(name), access, requests, failures)

    def _counted(self, source: str, target: str, kind: str, requests, failures, guards=()) -> None:
        self.steps.pop((kind, source, target, DECLARED), None)
        self.step(source, target, kind, MEASURED, _WHAT[f"{kind}_measured"], requests, guards)
        if failures:
            held = self.steps[(kind, source, target, MEASURED)]
            held.update(failures=held.get("failures", 0) + int(failures), failures_by=BY_REQUEST)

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
        tables = [rest] if kind == "table" and rest in Memory.metadata.tables and not _ignored(rest) else [
            name for key, _, held in STORE_GROUPS if kind == "store" and key == rest for name, _ in held]
        if not tables:
            return False
        for name in tables:
            trace.table(name)
        trace.only = set(tables)
        tools = trace.back(sorted({link["route"] for name in tables for link in mapped["table_routes"].get(name, [])}), set(tables))
        if tools:
            await trace.callers(tools.__contains__)
        trace.holders(tools)
    elif kind == "endpoint":
        end = next((end for end in _FLOW["endpoints"] if end["key"] == rest), None)
        if end is None:
            return False
        tools = [tool for skill in end["skills"] for tool in mapped["skills"].get(skill, [])]
        for skill in end["skills"]:
            await trace.callers(lambda tool, skill=skill: tool.startswith(f"tool:{skill}:"), f'"{skill}__')
        for tool_id in tools:
            trace.tool(tool_id)
        trace.holders(tools)
        trace.node(_endpoint(rest), "endpoint", end["label"], sub=end["sub"], at=(_endpoint(rest),))
        trace.leaves(end)
    elif kind == "session":
        if not await trace.from_session(rest):
            return False
        trace.onward()
        return True
    else:
        return False
    trace.scheduled()
    return True


def _as_served(mapped: dict, app) -> dict:
    """The map without the routes of a router that main.py includes under a condition and that this
    application does not serve: whether the condition holds, only the application knows."""
    doubtful = {key for key, route in mapped["routes"].items() if route.get("included_if")}
    served = {declared_code.route_key(method, route.path) for route in _api_routes(app.routes) for method in route.methods} if doubtful else set()
    gone = doubtful - served
    if not gone:
        return mapped
    kept = lambda links: [link for link in links if link["route"] not in gone]  # noqa: E731
    return {**mapped, "routes": {key: route for key, route in mapped["routes"].items() if key not in gone},
            "route_tools": {key: tools for key, tools in mapped["route_tools"].items() if key not in gone},
            "table_routes": {name: kept(links) for name, links in mapped["table_routes"].items()},
            "tools": {tool_id: {**tool, "routes": kept(tool["routes"])} for tool_id, tool in mapped["tools"].items()}}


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
        *(item(_store(key), "store", label, f"{len(held)} tables") for key, label, held in STORE_GROUPS),
        *(item(f"table:{name}", "table", name) for name in sorted(Memory.metadata.tables) if not _ignored(name)),
        *(item(_endpoint(end["key"]), "endpoint", end["label"], end["sub"]) for end in _FLOW["endpoints"]),
    ]


@router.get("/flow/trace")
async def flow_trace(
    start: str | None = Query(None, alias="from", max_length=300, description=(
        "What to trace: job:<id>, agent:<id>, skill:<name>, tool:<skill>:<tool>, router:<name>, "
        "route:<METHOD> <path>, table:<schema.table>, store:<group>, endpoint:<key>, or session:<id> for one conversation "
        "(from its own rows, whatever the period). Without it: the list of what can be traced.")),
    request: Request = None,
    minutes: int | None = Query(None, ge=1, description="Length of the period in minutes, ending now."),
    db: AsyncSession = Depends(get_db),
    listed: list | None = Depends(agent_list),
    mapped: dict = Depends(declared),
):
    """One item followed through every layer, in both directions. Every step says its ``basis``:
    ``measured`` (stored rows of the period, with a ``count``) or ``declared`` (read from the code, no count).
    Reads only, within the catalog's limits. 404: nothing the flow knows by that id, or a private session."""
    minutes, since, until = _period(minutes)
    source, agents, mapped = _Source(db), _Agents(listed), _as_served(mapped, request.app)
    rows = await source.rows("scheduled jobs", select(EngineCronJob.id, EngineCronJob.name, EngineCronJob.agent_id, EngineCronJob.enabled))
    jobs = None if rows is None else {job_id: (name, agent_id, enabled) for job_id, name, agent_id, enabled in rows}
    whole = {
        "period": {"minutes": minutes, "since": since.isoformat(), "until": until.isoformat()},
        "bases": [{"key": key, "label": label, "what": what} for key, label, what in BASES],
        "kinds": [{"key": kind["key"], "label": kind["label"], "colour": kind["colour"], "through": kind.get("through"),
                   "back": bool(kind.get("back")), "both": bool(kind.get("both"))} for kind in _TRACE["kinds"]],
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
    # A trace that has runs on its way ends with their model calls; what has no run is counted and said, not drawn.
    untied = None
    if kind in ("job", "agent", "session"):
        of_item = {"job": [EngineRun.job_id == rest], "agent": [EngineRun.agent_id == rest]}.get(kind, [])
        sessions = _uuids(sorted(trace.sessions)[:_TRACE["sessions"]])
        of_chat = False
        if of_item or sessions:
            of_runs = await source.rows("model rows of the runs", _run_models(
                None if one else since, or_(*of_item, *([EngineRun.session_id.in_(sessions)] if sessions else []))))
            trace.models(of_runs)
            if one and of_runs == []:
                answers = await source.rows("answers of the model", _model_answers(sessions))
                trace.models(answers, "model_answers")
                of_chat = bool(answers)
        began, last = trace.span if one and trace.span else (since, None)
        count = None if of_chat else await untied_model_rows(source, began, last)
        if count:
            untied = {"count": count, "words": f"{count} model rows of {'the time of this conversation' if one else 'the period'} "
                                               "have no run and cannot be tied to an item."}
    # The declared half becomes measured where the request log holds rows: of this conversation, of this agent, else of the period.
    requests = _Requests(source, _EPOCH if one else since, until)
    recording = await requests.recording()
    if recording:
        trace.measure(await requests.groups(**({"session": rest} if one else {"agent": rest} if kind == "agent" else {})))
        if requests.cut:
            trace.cut.append(f"requests: the first {_LOG['read']['max_groups']} groups of the request log")
    if one:  # a conversation is measured from its own rows, not from those of a period
        whole = {**whole, "period": None, "bases": [{"key": key, "label": SESSION_BASES.get(key, label), "what": what}
                                                      for key, label, what in BASES]}
    return {
        "from": {"id": start, "kind": kind, "label": trace.label or (trace.nodes.get(start) or {}).get("label") or rest},
        **whole, **trace.answer(), "cut": trace.cut, "recording_since": recording, "model_rows": untied, "unavailable": [*missing, *source.unavailable],
    }


try:  # built when the API starts; a request finds it in memory
    declared()
except Exception as exc:  # the trace then answers its measured part and names what is missing
    logger.warning("flow: the declared map could not be built: %s", exc)
