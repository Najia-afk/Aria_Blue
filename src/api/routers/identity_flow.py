"""
Soul and identity: the answers the page /identity-flow draws, in the shape of GET /flow and GET /memory-flow.

    GET /identity-flow             who she is, how she works, what the server adds, the session it becomes, who receives
                                   it, what comes back, and the hard rules, with the lines between them
    GET /identity-flow/node/{id}   the panel of one box: its size, its last change, who received it; for the focus
                                   profiles, the jobs and the files in no prompt also what is under the box

Where each figure comes from: a file's size and last change from the file as aria_engine/prompts.py loads it; who gets
a file, a focus and which skills from the agent table; sessions from the session tables and their archive; turns and
recalls from the recall log (each turn of a kept session leaves one row about semantic memory, whatever came of it); runs
from the run table; what an agent left behind from the request log; refusals from the security events. The words, and
nothing else, are the catalog's (section `identity_flow`): what it does not describe has its own name.
A pure read: sizes, counts and times only. No text of a file, a profile, a notice or a job is selected or answered, and
a private session is not counted. What cannot be read is ``null`` and named in ``unavailable``, never 0.
"""
import asyncio
import logging
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

import request_flow
from aria_engine import conversation_summary, deferred, directions, guard_events, operator_notice, private_session, recall_policy
from aria_engine import runs as engine_runs
from aria_engine.config import EngineConfig
from aria_engine.prompts import ACTIVE_GOAL_STATUSES, PromptAssembler
from aria_engine.tool_registry import metadata_marks_isolated
from aria_models import workspace as workspace_catalog
from db.models import (
    ArtifactIndex, Direction, EngineAgentState, EngineChatSession, EngineChatSessionArchive, EngineCronJob, EngineRun,
    FocusProfileEntry, Goal, Memory, RecallLog, RequestLog, SecurityEvent,
)
from deps import get_db
from routers.flow import (
    DECLARED, MEASURED, STORE_GROUPS, _Agents, _child, _edge, _figure, _group, _iso, _row, _stated, _t, skill_registry,
)
from routers.memory_flow import NONE_YET, _Bounded, _in_words, _moment, _newest, _one, _parted, _sum

logger = logging.getLogger("aria.api.identity_flow")
router = APIRouter(tags=["Flow"])

_MAP = workspace_catalog.value("identity_flow")
_ROLES = {layer["key"]: layer["role"] for layer in _MAP["layers"]}
_BOXES = {box["id"]: box for box in _MAP["boxes"]}
_WORDS = _MAP["files"]
START, TURN, AGENTS_LAYER, OTHER_RESULT = "start", "turn", "agents", "result:other"
RESULTS = tuple(box for box in _MAP["boxes"] if _ROLES[box["layer"]] == "result")
_MOMENTS = {name: moment for _, _, tables in STORE_GROUPS for name, moment in tables}
_CLAIMED = {name: box["id"] for box in RESULTS for name in box.get("tables", ())}
_WRITE_ROUTES = {tuple(route.split(" ", 1)): box["id"] for box in RESULTS for route in box.get("routes", ())}
# What an isolated agent does not get (prompts.py, directions.py, memory_cache.py, scheduler.py and operator_notice.py of the engine).
WITHHELD = ("goals", "notice", "directions", "recall", "briefing")
NOT_NAMED = "no agent recorded"


# ── The files, as a prompt loads them ────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _assembler() -> PromptAssembler:
    return PromptAssembler(EngineConfig())


def _file(name: str) -> dict | None:
    """What is known of one mind file: its characters, those a prompt carries, its last change, whether the instance has
    its own version and whether it leaves a place for the operator profile. None: it could not be read. Its text stays here."""
    held = _assembler()
    try:
        own = held._instance_file(name)
        path, text = own or held._product_file(name), held._load_soul_file(name)
        if path is None or text is None:
            return None
        carried = deferred.split_mind_file(name, text, held.config)[0] if deferred.is_on(held.config) else text
        return {"chars": len(text), "carried": len(carried), "own": own is not None, "places": "{{ " in path.read_text(encoding="utf-8"),
                "changed": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)}
    except Exception as exc:
        logger.warning("identity flow: a mind file could not be read: %s", type(exc).__name__)
        return None


def _mind_files() -> list[str]:
    """The names of the files in the folder of her mind."""
    try:
        return sorted(path.name for path in Path(_assembler().config.soul_path).parent.glob("*.md") if path.is_file())
    except OSError:
        return []


def _file_box(name: str, layer: str, number: int) -> dict:
    """The box of a mind file. A file that only the instance has is not named: its name is the instance's."""
    words = _WORDS.get(name)
    known = words is not None or _assembler()._product_file(name) is not None
    words = words or {"label": name if known else f"A file of this instance ({number})", "what": "A file of her mind that the catalog does not describe."}
    ends = "that she lives by it is hers." if layer == "who" else "no code holds her to it."
    return {"id": f"file:{name if known else number}", "layer": layer, "icon": _MAP["file_icon"], "link": _MAP["file_link"], **words,
            "what": f"{words['what']} She cannot change this file: the folder of her mind is read-only for her. The model reads what it says; {ends}"}


# ── One reading ──────────────────────────────────────────────────────────────────────────────────

def _sessions(since: datetime):
    """Kept sessions that began in the period with a system prompt, by agent and type, live and archived."""
    def one(model, *where):
        group = (model.agent_id, model.session_type)
        return select(*group, func.count()).where(model.created_at >= since, model.system_prompt.is_not(None), *where).group_by(*group)

    return union_all(one(EngineChatSession, private_session.kept_sessions()),
                     one(EngineChatSessionArchive, EngineChatSessionArchive.archived_at >= since))


def _refused(since: datetime):
    """One row: the refusals of the period of each guard that stores them, in the order of the code."""
    from routers.security import _guard_rows, _refusals

    counts = (func.sum(_refusals(SecurityEvent)).filter(_guard_rows(guard, SecurityEvent)) for guard in guard_events.GUARDS)
    return select(*(func.coalesce(count, 0) for count in counts)).where(SecurityEvent.created_at >= since)


def _written(since: datetime):
    """The answered writes of the agents' tools: who, on which route, which tables."""
    group = (RequestLog.agent_id, RequestLog.method, RequestLog.route, RequestLog.tables_written)
    return (select(*group, func.count())
            .where(RequestLog.at >= since, RequestLog.caller == "tool", RequestLog.method != "GET",
                   RequestLog.status < request_flow.FAILURE_STATUS).group_by(*group))


def _dated(box: dict) -> dict:
    """{table: the column that dates its rows} of a result: the one the box names, else the first the store groups know."""
    found = {name: Memory.metadata.tables[name].c[box["moment"]] if box.get("moment") else _MOMENTS.get(name) for name in box.get("tables", ())}
    return {name: moment for name, moment in found.items() if moment is not None}


async def _read(db: AsyncSession, minutes: int) -> SimpleNamespace:
    """Every figure of both routes, in short statements over small tables or over an index of time."""
    until = datetime.now(timezone.utc)
    since, source = until - timedelta(minutes=minutes), _Bounded(db)
    agent, focus, job = EngineAgentState, FocusProfileEntry, EngineCronJob
    about_her = or_(*(ArtifactIndex.path.like(pattern.replace("_", "\\_").replace("*", "%"), escape="\\") for pattern in _BOXES["notes"]["patterns"]))
    dated = {name: moment for box in RESULTS for name, moment in _dated(box).items()}
    held = {
        # Of a text that somebody wrote (an agent's own, a focus, a job) only its length is asked.
        "agents": ("the agents", select(
            agent.agent_id, agent.display_name, agent.parent_agent_id, agent.focus_type, agent.skills, agent.metadata_json["mind_files"],
            agent.metadata_json["isolated"], func.length(agent.system_prompt), agent.updated_at).where(agent.enabled.is_(True)).order_by(agent.agent_id)),
        "profiles": ("the focus profiles", select(focus.focus_id, focus.display_name, func.length(focus.system_prompt_addon), focus.updated_at)
                     .where(focus.enabled.is_(True)).order_by(focus.focus_id)),
        "jobs": ("scheduled jobs", select(job.id, job.name, job.agent_id, job.enabled, func.length(job.payload), job.last_run_at)
                 .where(job.payload_type == "prompt").order_by(job.id)),
        "runs": ("job runs", select(EngineRun.job_id, EngineRun.agent_id, func.count()).where(
            EngineRun.kind == engine_runs.CRON, EngineRun.started_at >= since,
            EngineRun.outcome.is_distinct_from(engine_runs.SKIPPED)).group_by(EngineRun.job_id, EngineRun.agent_id)),
        "sessions": ("sessions", _sessions(since)),
        "recalls": ("the recall log", select(RecallLog.agent_id, RecallLog.session_type, RecallLog.kind, RecallLog.outcome, func.count())
                    .where(RecallLog.created_at >= since).group_by(RecallLog.agent_id, RecallLog.session_type, RecallLog.kind, RecallLog.outcome)),
        "directions": ("directions", select(Direction.kind, func.count(), func.max(Direction.updated_at))
                       .where(directions.in_force()).group_by(Direction.kind)),
        "goals": ("goals", select(func.count(), func.max(Goal.updated_at)).where(Goal.status.in_(ACTIVE_GOAL_STATUSES))),
        "briefing": ("requests for working memory", select(func.count()).select_from(RequestLog).where(
            RequestLog.at >= since, RequestLog.route == _BOXES["briefing"]["route"], RequestLog.caller == "scheduler",
            RequestLog.status < request_flow.FAILURE_STATUS)),
        "summaries": ("chat summaries", select(func.count()).select_from(EngineChatSession).where(
            EngineChatSession.updated_at >= since, private_session.kept_sessions(),
            EngineChatSession.metadata_json.has_key(conversation_summary.KEY))),
        "notes": ("notes on herself", select(func.count(), func.sum(ArtifactIndex.size_bytes), func.max(ArtifactIndex.modified_at)).where(about_her)),
        "refused": ("refusals of the guards", _refused(since)),
        "recording": ("since when requests are recorded", select(func.min(RequestLog.at))),
        "written": ("the request log", _written(since)),
        **{f"rows:{name}": (name, select(func.count(), func.max(moment)).where(moment >= since)) for name, moment in dated.items()},
    }
    rows = {key: await source.rows(name, stmt) for key, (name, stmt) in held.items()}
    kept = {name: rows.pop(f"rows:{name}") for name in dated}
    facts = SimpleNamespace(minutes=minutes, since=since, until=until, unavailable=source.unavailable, rows=kept, **rows)
    return await asyncio.to_thread(_completed, facts)


def _declared_agents() -> list[tuple]:
    """While the table cannot be read: the agents as AGENTS.md declares them."""
    from agents_sync import declared_agents

    return [(one["agent_id"], one["display_name"], one["parent_agent_id"], one["focus_type"], one["skills"], one["mind_files"], one["isolated"], None, None)
            for one in declared_agents().values()]


def _completed(facts) -> SimpleNamespace:
    """The reading with what follows from it: each agent with its files, the files with their size, the notice."""
    facts.who = {}
    for agent_id, shown, parent, focus, skills, files, isolated, chars, changed in facts.agents if facts.agents is not None else _declared_agents():
        named = [name for name in files if isinstance(name, str)] if isinstance(files, list) else []
        facts.who[agent_id] = SimpleNamespace(
            id=agent_id, label=shown or agent_id, parent=parent, focus=focus, skills=list(skills or []), chars=chars, changed=changed,
            isolated=metadata_marks_isolated({"isolated": isolated}), files=named or list(PromptAssembler.MIND_FILE_SECTIONS))
    carried, order = {name for one in facts.who.values() for name in one.files}, list(PromptAssembler.MIND_FILE_SECTIONS)
    listed = [name for name in _MAP["who_files"] if name in carried]
    listed += sorted(carried - set(listed), key=lambda name: (order.index(name) if name in order else len(order), name))
    facts.files = {}
    for name in listed[:len(_WORDS) + _MAP["own_names"]["files"]]:
        state = _file(name)
        if state is not None or name in _WORDS:
            facts.files[name] = {**_file_box(name, "who" if name in _MAP["who_files"] else "how", len(facts.files) + 1), "state": state}
    facts.library = {name: _file(name) for name in _mind_files() if name not in carried}
    config = _assembler().config
    try:
        # Only how much of the notice is sent, never what it says.
        sent, whole = operator_notice._read(config)[2:]
        facts.notice = (sent, whole, datetime.fromtimestamp(Path(config.operator_notice_path).stat().st_mtime, timezone.utc) if whole else None)
    except Exception as exc:
        logger.warning("identity flow: the notice could not be measured: %s", type(exc).__name__)
        facts.notice = None
        facts.unavailable.append("the operator notice")
    return facts


_kept: dict[int, tuple[float, SimpleNamespace]] = {}
_reading = asyncio.Lock()


async def _facts(db: AsyncSession, minutes: int | None) -> SimpleNamespace:
    """The reading of a period: the one of the last seconds, else a new one. A reading that misses a figure is not kept."""
    minutes = min(minutes or _MAP["default_minutes"], _MAP["max_minutes"])
    async with _reading:
        now = time.monotonic()
        for old in [key for key, (at, _) in _kept.items() if now - at > _MAP["cache_seconds"]]:
            del _kept[old]
        if minutes in _kept:
            return _kept[minutes][1]
        facts = await _read(db, minutes)
        if not facts.unavailable:
            _kept[minutes] = (now, facts)
        return facts


# ── What the rows say ────────────────────────────────────────────────────────────────────────────

def _by_first(rows: list[tuple] | None, pick=lambda row: True) -> Counter | None:
    """{first column: the sum of the last one} of the rows picked; None when they could not be read."""
    if rows is None:
        return None
    counted: Counter = Counter()
    for row in rows:
        if pick(row):
            counted[row[0]] += int(row[-1] or 0)
    return counted


def _started(facts, *types) -> Counter | None:
    """Sessions of the period by agent that began with the files; of the given types only, when some are given."""
    return _by_first(facts.sessions, lambda row: row[1] not in _MAP["without_files"] and (not types or row[1] in types))


def _turns(facts) -> Counter | None:
    """Turns of the period by agent: each turn of a kept session leaves one row about semantic memory."""
    return _by_first(facts.recalls, lambda row: row[2] == recall_policy.SEMANTIC)


def _recalled(facts) -> Counter | None:
    return _by_first(facts.recalls, lambda row: row[3] == recall_policy.SENT)


def _shares(facts, counted: Counter | None, pick) -> dict | None:
    """The part of a count that falls on the agents picked, by their name."""
    return None if counted is None else _parted((one.label, counted[one.id]) for one in facts.who.values() if pick(one))


def _profiles(facts) -> dict | None:
    """{focus: (its label, its characters, its last change)} of the profiles that add a text."""
    return None if facts.profiles is None else {key: (shown or key, int(chars), changed) for key, shown, chars, changed in facts.profiles if chars}


def _with_places(facts) -> set[str] | None:
    """The files that leave a place open for the operator profile; None when a file could not be read."""
    states = {name: box["state"] for name, box in facts.files.items()}
    return None if None in states.values() else {name for name, state in states.items() if state["places"]}


def _contracts(facts) -> dict | None:
    """Runs of the period of jobs with a text, by agent."""
    if facts.runs is None or facts.jobs is None:
        return None
    texts, names = {row[0] for row in facts.jobs}, {one.id: one.label for one in facts.who.values()}
    return _parted((names.get(agent) or agent or NOT_NAMED, count) for job, agent, count in facts.runs if job in texts)


def _part_lines(facts) -> list[dict]:
    """From each part to the start of a session or to its turns, with what the period says of it."""
    started, turns, profiles, places = _started(facts), _turns(facts), _profiles(facts), _with_places(facts)
    if facts.notice is None:
        noticed = None
    else:  # no notice: nothing was given, and the box is idle
        noticed = _shares(facts, _started(facts, engine_runs.SCHEDULED_SESSION_TYPE), lambda one: not one.isolated) if facts.notice[0] else {}
    began = f"Sessions that began in the period ({_t(EngineChatSession)} and its archive), by agent"
    each = f"({_t(RecallLog)}: one row for each turn)"
    lines = [(box["id"], START, _shares(facts, started, lambda one, name=name: name in one.files), f"{began}, as its row lists the file now.")
             for name, box in facts.files.items()]
    lines += [
        ("profile", START, None if places is None else _shares(facts, started, lambda one: bool(places & set(one.files))),
         f"{began}: those with a file that leaves a place open for the profile."),
        ("instructions", START, None if facts.agents is None else _shares(facts, started, lambda one: bool(one.chars)), f"{began}: those with a text of their own now."),
        ("notice", START, noticed, "Scheduled sessions that began in the period of an agent that is not isolated, while there is a notice."),
        ("focus", TURN, None if profiles is None else _shares(facts, turns, lambda one: one.focus in profiles), f"Turns of the period of an agent whose focus adds a text now {each}."),
        ("recall", TURN, None if facts.recalls is None else _parted((row[2], row[-1]) for row in facts.recalls if row[3] == recall_policy.SENT),
         f"Recalls of the period that added something, by the store asked ({_t(RecallLog)})."),
        ("briefing", TURN, None if facts.briefing is None else {"scheduler": _one(facts.briefing)}, f"Requests of the scheduler for the notes of a job in the period ({_t(RequestLog)})."),
        ("contract", TURN, _contracts(facts), f"Runs of jobs with a text, started in the period, by agent ({_t(EngineRun)})."),
        ("summary", TURN, None if facts.summaries is None else {"chats": _one(facts.summaries)},
         "Kept chats with a message in the period that hold a summary. How many of their turns had it is not stored."),
    ]
    return [{**_edge(source, target, target, parts, what), "carries": [source]} for source, target, parts, what in lines]


def _empty(facts, part: str) -> bool:
    """Whether a part that no row counts has nothing to give now."""
    held = {"goals": _one(facts.goals), "directions": _sum(facts.directions, 1), "library": len(facts.library), "notes": _one(facts.notes)}
    return held.get(part, 1) == 0


def _known_lines(facts) -> list[dict]:
    """The lines nothing counts. A part that is empty now has a 0 on its way into a session: nothing was given."""
    lines = []
    for line in _MAP["lines"]:
        ends = (line["from"], line["to"], line["kind"])
        nothing = _BOXES[line["to"]]["layer"] == "session" and _empty(facts, line["from"])
        lines.append({**(_edge(*ends, None, "There is nothing to give now.", count=0) if nothing else _stated(*ends, line["what"])), "carries": [line["from"]]})
    return lines


def _received(facts, one) -> tuple[list[str], list[str]]:
    """What one agent gets at the start of a session, and with a turn: the boxes and their children, by id."""
    files = [facts.files[name]["id"] for name in one.files if name in facts.files]
    places = _with_places(facts)
    start = [*files, *(["profile"] if places is None or places & set(one.files) else []), *(["instructions"] if one.chars else []),
             *([] if one.isolated else ["goals", "notice"])]
    jobs = [f"job:{row[0]}" for row in facts.jobs or [] if row[2] == one.id]
    turn = [*(["focus", f"focus:{one.focus}"] if one.focus in (_profiles(facts) or {}) else []), "skills", *(["contract", *jobs] if jobs else []), "summary",
            *([] if one.isolated else ["directions", "recall", "briefing", "library", "notes"])]
    return start, turn


def _left(facts) -> Counter | None:
    """{(agent, result): requests that wrote there}: by the route, else by the tables of the request."""
    if facts.written is None:
        return None
    counted: Counter = Counter()
    for agent, method, route, tables, count in facts.written:
        found = {_WRITE_ROUTES[method, route]} if (method, route) in _WRITE_ROUTES else {_CLAIMED.get(name, OTHER_RESULT) for name in tables or ()}
        counted.update({(agent, result): int(count) for result in found})
    return counted


def _others(facts) -> list[tuple[str, int]]:
    """The tables no box describes that a tool wrote to in the period, the most written first."""
    counted: Counter = Counter()
    for *_, tables, count in facts.written or []:
        counted.update({name: int(count) for name in tables or () if name not in _CLAIMED})
    return counted.most_common(_MAP["own_names"]["tables"])


def _agent_lines(facts) -> list[dict]:
    """From the session to each agent, and from the agent to what it left behind."""
    started, turns, left, lines = _started(facts), _turns(facts), _left(facts), []
    wrote = f"Requests of its tools in the period that wrote here ({_t(RequestLog)})."
    count = lambda counted, one: None if counted is None else counted[one.id]  # noqa: E731
    for one in facts.who.values():
        node, (start, turn) = f"agent:{one.id}", _received(facts, one)
        lines += [
            {**_edge(START, node, START, None, "Sessions of this agent that began in the period with its files.", count=count(started, one)), "carries": start},
            {**_edge(TURN, node, TURN, None, f"Turns of this agent in the period ({_t(RecallLog)}: one row for each turn of a kept session).", count=count(turns, one)), "carries": turn},
            *(_edge(node, result, "made", None, wrote, count=number) for (agent, result), number in (left or {}).items() if agent == one.id)]
    # A result nobody wrote to in the period keeps one line: at 0, not available, or declared until requests are recorded.
    first, met = next((f"agent:{one.id}" for one in facts.who.values() if one.parent is None), None), {line["target"] for line in lines}
    recorded = facts.recording is None or _one(facts.recording) is not None
    lines += [_edge(first, box["id"], "made", None, wrote, count=None if left is None else 0) if recorded else _stated(first, box["id"], "made", wrote)
              for box in RESULTS if first and box["id"] not in met and box["id"] != OTHER_RESULT]
    return lines


# ── The hard rules ───────────────────────────────────────────────────────────────────────────────

def rules(guards=None) -> list[dict]:
    """The boxes of the hard rules: those of the catalog, then each guard of the code it does not name, in the words of the code."""
    known = {rule.get("guard") for rule in _MAP["rules"]} | set(_MAP["not_hers"])
    return [*_MAP["rules"], *({"id": f"rule:{key}", "guard": key, "label": _in_words(key), "sub": "not described yet", "icon": _MAP["rule_icon"],
                               "holds": [], "what": f"{words}."} for key, words in (guards or guard_events.GUARDS).items() if key not in known)]


def _refusals_of(facts) -> dict:
    """{guard: its refusals of the period}; without an entry: they could not be read."""
    return {guard: int(count or 0) for guard, count in zip(guard_events.GUARDS, facts.refused[0], strict=True)} if facts.refused else {}


def _held_by(facts, rule: dict) -> list[str]:
    """The boxes a rule stands before."""
    isolated = [f"agent:{one.id}" for one in facts.who.values() if one.isolated]
    return [end for held in rule["holds"] for end in (isolated if held == "@isolated" else [held])]


def _rule_lines(facts) -> list[dict]:
    refused, lines, drawn = _refusals_of(facts), [], {box["id"] for box in facts.files.values()} | {*_BOXES, *(f"agent:{one}" for one in facts.who)}
    for rule in rules():
        for at, end in enumerate(end for end in _held_by(facts, rule) if end in drawn):
            if at == 0 and rule.get("guard"):
                lines.append(_edge(rule["id"], end, "rule", None, f"What this rule refused in the period ({_t(SecurityEvent)}).", count=refused.get(rule["guard"])))
            else:
                counted = "Its refusals are counted on its first line." if rule.get("guard") else "Its refusals are not stored."
                lines.append(_stated(rule["id"], end, "rule", f"This rule stands before the box. {counted}"))
    return lines


# ── The answer ───────────────────────────────────────────────────────────────────────────────────

def _tokens(chars: int | None) -> int | None:
    return None if chars is None else round(chars / _MAP["chars_per_token"])


def _short(chars: int | None) -> str:
    """The size for a narrow line: 2.5k is about 2,500 tokens."""
    tokens = _tokens(chars)
    return "not available" if tokens is None else f"{tokens / 1000:.1f}k" if tokens >= 1000 else str(tokens)


def _size(chars: int | None) -> str:
    return "not available" if chars is None else f"about {_short(chars)} tokens"


def _prompt_chars(facts, one) -> int | None:
    """The characters of an agent's files and its own text; None when one of them could not be read."""
    states = [facts.files[name]["state"] for name in one.files if name in facts.files]
    if facts.agents is None or None in states:
        return None
    return sum(state["chars" if one.isolated else "carried"] for state in states) + int(one.chars or 0)


def _nodes(facts) -> list[dict]:
    def node(box: dict, sub: str, **more) -> dict:
        return {"id": box["id"], "layer": box["layer"], "role": _ROLES[box["layer"]], "label": box["label"], "sub": sub, "icon": box["icon"],
                "opens": bool(box.get("opens")), **more}

    files = [node(box, _size(box["state"]["chars"] if box["state"] else None)) for box in facts.files.values()]
    fixed = [node(box, box["sub"]) for box in _MAP["boxes"] if box["id"] != OTHER_RESULT or _others(facts)]
    listed = _Agents([{"agent_id": one.id, "display_name": one.label, "parent_agent_id": one.parent, "isolated": one.isolated} for one in facts.who.values()])
    agents = []
    for one, drawn in zip(facts.who.values(), listed.nodes(), strict=True):
        chars = _prompt_chars(facts, one)
        agents.append({**drawn, "layer": AGENTS_LAYER, "icon": _MAP["agent_icon"], "sub": _short(chars) if drawn["parent"] else _size(chars),
                       "title": f"{one.label}: files and own text {_size(chars)}{', isolated' if one.isolated else ''}"})
    refused = _refusals_of(facts)
    # A stored guard that stands before no box here says itself what it refused.
    held = [node({**rule, "layer": "rules"}, rule["sub"], **({"moved": refused.get(rule["guard"])} if rule.get("guard") and not _held_by(facts, rule) else {}))
            for rule in rules()]
    return [*files, *fixed, *agents, *held]


@router.get("/identity-flow")
async def identity_flow(
    minutes: int | None = Query(None, ge=1, description="Length of the period in minutes, ending now."),
    db: AsyncSession = Depends(get_db),
):
    """How what she is becomes a session, as boxes and lines: each line with the sessions, turns, runs or requests of the
    last ``minutes`` minutes, or declared when no stored row counts it. Sizes, counts and times only."""
    facts = await _facts(db, minutes)
    recording = _one(facts.recording)
    return {
        "period": {"minutes": facts.minutes, "since": facts.since.isoformat(), "until": facts.until.isoformat()},
        "periods": _MAP["periods"],
        "refresh_seconds": _MAP["refresh_seconds"],
        "layers": _MAP["layers"],
        "spacing": _MAP["spacing"],
        "idle": _MAP["idle"],
        "trace": {"by": "lines", "matches": _MAP["trace"]["matches"], "note": _MAP["trace"]["note"],
                  "bases": [{"key": key, **_MAP["trace"]["bases"][key]} for key in (MEASURED, DECLARED)]},
        "panel_follows": True,
        "kinds": _MAP["kinds"],
        "legend": _MAP["legend"],
        "recording": {"since": _iso(recording), "words": _MAP["recording"]["since" if recording else "not_yet"]},
        "nodes": _nodes(facts),
        "edges": [*_part_lines(facts), *_known_lines(facts), *_agent_lines(facts), *_rule_lines(facts)],
        "unavailable": facts.unavailable,
        "note": _MAP["note"],
    }


# ── The panel of one box ─────────────────────────────────────────────────────────────────────────

def _agent_rows(facts, counted: Counter | None, pick=lambda one: True, zero: bool = False) -> list[dict] | None:
    """The agents with their share of a count, the largest first; those at 0 only when asked."""
    if counted is None:
        return None
    ordered = sorted((one for one in facts.who.values() if pick(one)), key=lambda one: -counted[one.id])
    return [_row(one.label, node=f"agent:{one.id}", count=counted[one.id]) for one in ordered if zero or counted[one.id]]


def _file_inside(facts, name: str) -> dict:
    state, started = facts.files[name]["state"], _started(facts)
    holds = lambda one: name in one.files  # noqa: E731
    chars = state["chars"] if state else None
    more = [_figure("Characters a prompt carries", state["carried"])] if state and state["carried"] != chars else []
    return {
        "figures": [
            _figure("Characters", chars), _figure("Tokens, about", _tokens(chars)), *more, _moment("Last change of the file", state["changed"] if state else None, False),
            _figure("Version", None if state is None else "this instance's own" if state["own"] else "the product's"),
            _figure("Sessions that began with it", None if started is None else sum(started[one.id] for one in facts.who.values() if holds(one)))],
        "groups": [_group("holders", "Who gets it", "The agents whose row lists this file, with their sessions of the period.", _agent_rows(facts, started, holds, zero=True))],
    }


def _agent_inside(facts, one) -> dict:
    left, chars = _left(facts), _prompt_chars(facts, one)
    parts = [part for held in _received(facts, one) for part in held if part in _BOXES]
    count = lambda counted: None if counted is None else counted[one.id]  # noqa: E731
    label = lambda box: _BOXES[box]["label"]  # noqa: E731
    withheld = [_group("withheld", "It does not get", "An isolated agent is given none of these.", [_row(label(part), node=part) for part in WITHHELD])]
    return {
        "figures": [
            _figure("Sessions that began", count(_started(facts))), _figure("Turns", count(_turns(facts))), _figure("Recalls that added something", count(_recalled(facts))),
            _figure("Characters of its files and its text", chars), _figure("Tokens, about", _tokens(chars)),
            _figure("Focus", ((_profiles(facts) or {}).get(one.focus) or (one.focus,))[0] if one.focus else "none"), _figure("Skills", len(one.skills)),
            _moment("Last change of its row", one.changed, False)],
        "groups": [
            _group("files", "Its files", "Those its row lists, with their characters.", [
                _row(facts.files[name]["label"], node=facts.files[name]["id"], count=(facts.files[name]["state"] or {}).get("chars")) for name in one.files if name in facts.files]),
            _group("parts", "It also gets", "What the server adds at the start of a session or with a turn, when there is something to add.", [_row(label(part), node=part) for part in parts]),
            *(withheld if one.isolated else []),
            _group("left", "What it left behind", "Requests of its tools in the period that wrote there.", None if left is None else [
                _row(label(result), node=result, count=number) for (agent, result), number in left.most_common() if agent == one.id])],
    }


def _focus_inside(facts) -> dict:
    profiles, turns = _profiles(facts), _turns(facts)
    if profiles is None:
        return {"figures": [_figure("Profiles that add a text", None)]}
    holders = {key: [one for one in facts.who.values() if one.focus == key] for key in profiles}
    counts = {key: None if turns is None else sum(turns[one.id] for one in held) for key, held in holders.items()}
    said = "Turns of the period of the agents that have this focus now."
    return {
        "figures": [_figure("Profiles that add a text", len(profiles)), _figure("Agents with one", sum(len(held) for held in holders.values()))],
        "groups": [_group("profiles", "By profile", said, [_row(label, count=counts[key], sub=_size(chars)) for key, (label, chars, _) in profiles.items()])],
        "children": [_child(f"focus:{key}", label, _short(chars), counts[key], role="focus", title=f"{label}: {_size(chars)}", groups=[
            _group("size", "Its text", "Its size and its last change.", [_row("Characters", count=chars), _row("Last change", time=_iso(changed))]),
            _group("holders", "Who has it", "The agents with this focus.", [_row(one.label, node=f"agent:{one.id}") for one in holders[key]])])
            for key, (label, chars, changed) in profiles.items()],
        "edges": [{**_edge(f"focus:{key}", TURN, TURN, None, said, count=count), "carries": [f"focus:{key}"], "source_box": "focus"} for key, count in counts.items()],
    }


def _contract_inside(facts) -> dict:
    if facts.jobs is None:
        return {"figures": [_figure("Jobs with a text", None)]}
    counts = _by_first(facts.runs)
    runs = lambda key: None if counts is None else counts[key]  # noqa: E731
    jobs = [(key, shown or _in_words(key), agent, enabled, int(chars or 0), last) for key, shown, agent, enabled, chars, last in facts.jobs[:_MAP["own_names"]["jobs"]]]
    return {
        "figures": [_figure("Jobs with a text", len(facts.jobs)), _figure("Runs of the period", None if counts is None else sum(counts[row[0]] for row in facts.jobs))],
        "groups": [_group("jobs", "By job", "Runs of the period, the size of the text and the last run.", [
            _row(label, count=runs(key), sub=_size(chars) + ("" if enabled else " · off"), time=_iso(last)) for key, label, _, enabled, chars, last in jobs])],
        "children": [_child(f"job:{key}", label, _short(chars), runs(key), role="job", title=f"{label}: {_size(chars)}", groups=[
            _group("job", "This job", "Who runs it, how long its text is and when it last ran.", [
                *([_row(facts.who[agent].label, node=f"agent:{agent}")] if agent in facts.who else []),
                _row("Characters", count=chars), _row("Last run", time=_iso(last), sub="" if last else NONE_YET)])])
            for key, label, agent, _, chars, last in jobs],
        "edges": [{**_edge(f"job:{key}", TURN, TURN, None, "Runs of this job started in the period.", count=runs(key)), "carries": [f"job:{key}"], "source_box": "contract"} for key, *_ in jobs],
    }


def _library_inside(facts) -> dict:
    label = lambda name: _WORDS.get(name, {}).get("label") or name  # noqa: E731
    chars = {name: (state or {}).get("chars") for name, state in facts.library.items()}
    # Which file a call opened is not stored: a child here says its size and is never idle.
    return {
        "figures": [_figure("Files", len(chars)), _figure("Characters", None if None in chars.values() else sum(chars.values()))],
        "groups": [_group("files", "The files", "Each with its characters and its last change.", [
            _row(label(name), count=chars[name], time=_iso((state or {}).get("changed")), sub=_WORDS.get(name, {}).get("what", "")) for name, state in facts.library.items()])],
        "children": [_child(f"file:{name}", label(name), _short(size), None, role="file", title=f"{name}: {_size(size)}") for name, size in chars.items()],
    }


def _skills_inside(facts) -> dict:
    listed = {skill["name"]: len(skill["tools"] or []) for skill in skill_registry() or []}
    return {
        "figures": [_figure("Skills an agent holds", len({skill for one in facts.who.values() for skill in one.skills})), _figure("Skills with a manifest", len(listed) or None)],
        "groups": [_group("agents", "By agent", "The skills its row lists, with the tools of their manifests.", [
            _row(one.label, node=f"agent:{one.id}", count=len(one.skills), sub=f"{sum(listed.get(skill, 0) for skill in one.skills)} tools" if listed else "")
            for one in facts.who.values()])],
    }


def _result_inside(facts, box: dict) -> dict:
    left, names = _left(facts), {one.id: one.label for one in facts.who.values()}
    rows = [facts.rows[name] for name in _dated(box)]
    whole = None if None in rows else [row for held in rows for row in held]
    other = box["id"] == OTHER_RESULT
    figures = [] if other else [_figure("Rows of the period, whoever wrote them", _sum(whole, 0)),
                                _moment("Newest of the period", None if whole is None else _newest(row[1] for row in whole), whole is not None)]
    here = [] if left is None else [(agent, count) for (agent, result), count in left.most_common() if result == box["id"]]
    return {
        "figures": [*figures, _figure("Requests of tools that wrote here", None if left is None else sum(count for _, count in here))],
        "groups": [
            *([_group("tables", "The tables", "Requests of the period that wrote to them.", [_row(name, count=count) for name, count in _others(facts)])] if other else []),
            _group("agents", "Who wrote", "Requests of the period by agent.", None if left is None else [
                _row(names.get(agent, NOT_NAMED), count=count, **({"node": f"agent:{agent}"} if agent in names else {})) for agent, count in here])],
    }


def _rule_inside(facts, rule: dict) -> dict:
    guard = rule.get("guard")
    words = guard_events.GUARDS.get(guard)
    return {"figures": [_figure("Kind", "hard: held by code"), _figure("Refused in the period", _refusals_of(facts).get(guard) if guard else "not stored")],
            "groups": [_group("words", "In the words of the code", "", [_row(words)])] if words else []}


def _box_inside(facts, box: dict) -> dict:
    """The figures of a fixed box."""
    started, turns, recalled, places = _started(facts), _turns(facts), _recalled(facts), _with_places(facts)
    total = lambda counted: None if counted is None else sum(counted.values())  # noqa: E731
    texts = None if facts.agents is None else [one for one in facts.who.values() if one.chars]
    lines = None if facts.directions is None else {kind: count for kind, count, _ in facts.directions}
    goals, notes, notice = facts.goals[0] if facts.goals else (None, None), facts.notes[0] if facts.notes else (None, None, None), facts.notice or (None, None, None)
    insides = {
        "profile": lambda: {"figures": [_figure("Files with a place for it", None if places is None else len(places))]},
        "notes": lambda: {"figures": [_figure("Files", notes[0]), _figure("Bytes", int(notes[1] or 0) if facts.notes else None), _moment("Last change", notes[2], facts.notes is not None)]},
        "seeds": lambda: {"groups": [_group("paths", "Where they are", "In the repository.", [_row(path) for path in box["paths"]])]},
        "instructions": lambda: {"figures": [_figure("Agents with a text", None if texts is None else len(texts))], "groups": [
            _group("texts", "By agent", "The characters of its text, and the last change of its row.", None if texts is None else [
                _row(one.label, node=f"agent:{one.id}", count=one.chars, time=_iso(one.changed)) for one in texts])]},
        "focus": lambda: _focus_inside(facts), "contract": lambda: _contract_inside(facts),
        "library": lambda: _library_inside(facts), "skills": lambda: _skills_inside(facts),
        "goals": lambda: {"figures": [_figure("Open goals", goals[0]), _moment("Last change", goals[1], facts.goals is not None)]},
        "notice": lambda: {"figures": [_figure("Characters sent", notice[0]), _figure("Characters of the file", notice[1]),
                                       _moment("Last change of the file", notice[2], facts.notice is not None)]},
        "directions": lambda: {"figures": [
            _figure("Active lines of the owner", None if lines is None else lines.get(directions.DIRECTION, 0)),
            _figure("Active lines of her own", None if lines is None else lines.get(directions.OWN, 0)),
            _moment("Last change", _newest(row[2] for row in facts.directions or []), lines is not None)]},
        "recall": lambda: {"figures": [_figure("Recalls that added something", total(recalled))], "groups": [
            _group("agents", "Who received one", "Recalls of the period that added something, by agent.", _agent_rows(facts, recalled))]},
        "briefing": lambda: {"figures": [_figure("Requests of the scheduler", _one(facts.briefing))]},
        "summary": lambda: {"figures": [_figure("Chats of the period with a summary", _one(facts.summaries))]},
        START: lambda: {"figures": [_figure("Sessions that began", total(started))], "groups": [
            _group("agents", "Whose sessions", "Sessions of the period by agent.", _agent_rows(facts, started))]},
        TURN: lambda: {"figures": [_figure("Turns of the period", total(turns))], "groups": [
            _group("agents", "Whose turns", "Turns of the period by agent.", _agent_rows(facts, turns))]},
    }
    return insides[box["id"]]()


def _panel(facts, node_id: str) -> tuple[dict, dict] | None:
    """The box of one id and what is in it; None: there is no such box."""
    for name, box in facts.files.items():
        if box["id"] == node_id:
            return {**box, "sub": name if node_id == f"file:{name}" else ""}, _file_inside(facts, name)
    one = facts.who.get(node_id.removeprefix("agent:")) if node_id.startswith("agent:") else None
    if one is not None:
        what = ("Isolated: it reads what strangers write, so it is given its files, its task and its own tools, and nothing of her memory." if one.isolated
                else "An agent with the files its row lists.")
        return {"layer": AGENTS_LAYER, "label": one.label, "sub": "isolated" if one.isolated else "", "what": what,
                "link": {"href": "/agents", "label": "Agents"}}, _agent_inside(facts, one)
    if (rule := next((rule for rule in rules() if rule["id"] == node_id), None)) is not None:
        return {**rule, "layer": "rules"}, _rule_inside(facts, rule)
    if (box := _BOXES.get(node_id)) is None:
        return None
    return box, _result_inside(facts, box) if box in RESULTS else _box_inside(facts, box)


@router.get("/identity-flow/node/{node_id}")
async def identity_flow_node(
    node_id: str,
    minutes: int | None = Query(None, ge=1, description="Length of the period in minutes, ending now."),
    db: AsyncSession = Depends(get_db),
):
    """The panel of one box of GET /identity-flow: its size, its last change and who received it, with what is under
    it as ``children``. Sizes, counts and times only. 404: no such box."""
    facts = await _facts(db, minutes)
    found = _panel(facts, node_id)
    if found is None:
        raise HTTPException(status_code=404, detail=f"No box '{node_id}' in the identity flow.")
    box, inside = found
    whole = {"figures": [], "groups": [], "children": [], "edges": [], **inside}
    return {
        "id": node_id, "kind": _ROLES[box["layer"]], "label": box["label"], "sub": box.get("sub", ""),
        "period": {"minutes": facts.minutes, "since": facts.since.isoformat(), "until": facts.until.isoformat()}, **whole,
        "more_children": 0, "limit": len(whole["children"]), "idle": sum(1 for child in whole["children"] if child["count"] == 0),
        "what": box["what"], "kept": None, "link": box.get("link"), "unavailable": facts.unavailable,
    }
