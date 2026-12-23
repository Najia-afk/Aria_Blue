"""
How memory works: the answers the page /memory-flow draws, in the shape of GET /flow.

    GET /memory-flow             the sources, the processing, the stores, the ways of reading and who uses
                                 them, and the lines between them with the counts of the period
    GET /memory-flow/node/{id}   the panel of one box: its rows, its newest entry, how long it is kept;
                                 for semantic memory also its kinds, which a page draws under it

Every box, line and word that is known is declared in the workspace catalog (section `memory_flow`); this
module reads the figures, and what the catalog does not describe appears by its own name: a kind of semantic
memory, a table that holds memory, a job of the job table whose text names a tool that writes or reads memory.
Both routes answer from one reading of the stores, kept for ``cache_seconds``.
A pure read: counts and times only. No text, key, title or name of a stored row is selected, and a
private session is not counted. What cannot be read is ``null`` and named in ``unavailable``, never 0.
"""
import asyncio
import logging
import re
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from fnmatch import fnmatchcase
from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

import declared_map
import request_flow
from aria_engine import knowledge_sources, memory_cache, memory_file_ingest, memory_scope, memory_v2, private_session, recall_policy
from aria_engine import runs as engine_runs
from aria_models import workspace as workspace_catalog
from aria_models.loader import get_embedding_dimensions, get_embedding_model
from db.models import (
    ActivityLog, ArtifactIndex, DataHealthDaily, EngineChatMessageArchive, EngineChatSession, EngineChatSessionArchive,
    EngineCronJob, EngineRun, KnowledgeEntity, KnowledgeQueryLog, KnowledgeRelation, LessonLearned, Memory, RecallLog,
    RequestLog, SemanticMemory, SkillInvocation, SocialPost, Thought, Ticket, WebsiteSource, WorkingMemory,
)
from deps import get_db
from routers.flow import (
    DECLARED, MEASURED, STORE_GROUPS, _child, _edge, _figure, _group, _iso, _row, _Source, _stated, _t, declared, model_names,
)
from routers.working_memory import _not_expired_clause

logger = logging.getLogger("aria.api.memory_flow")
router = APIRouter(tags=["Flow"])

_MAP = workspace_catalog.value("memory_flow")
_KINDS = {kind["key"]: kind for kind in _MAP["kinds_of_memory"]}
_OTHER = _MAP["other_kind"]
_ROLES = {layer["key"]: layer["role"] for layer in _MAP["layers"]}
SEMANTIC = "store:semantic"
STORES_LAYER = next(key for key, role in _ROLES.items() if role == "store")
JOBS_LAYER = next(key for key, role in _ROLES.items() if role == "job")
READERS = tuple(box for box in _MAP["boxes"] if box.get("routes"))
_WORDS = {job["name"]: job for job in _MAP["jobs"]}


def _in_words(name: str) -> str:
    """The own name of something the catalog has no label for."""
    return name.replace("_", " ").strip().capitalize()


def new_stores(groups, rule=_MAP["new_stores"], boxes=_MAP["boxes"]) -> dict:
    """{box id: (its box, its table, the column of its time or None)} of the stores that are counted by their table alone:
    the boxes of the catalog that say so, then the tables that hold memory and that no box claims: those of the named store
    group, and those whose name says so."""
    claimed = {name for box in boxes for name in box.get("tables", ())}
    described = {box["tables"][0]: box for box in boxes if box.get("rows") == "read"}
    found = {}
    for key, _, tables in groups:
        for name, moment in tables:
            short = name.split(".")[-1]
            if name in described:
                found[described[name]["id"]] = (described[name], name, moment)
            if name in claimed or not (key == rule["group"] or any(fnmatchcase(short, word) for word in rule["named"])):
                continue
            found[f"store:{short}"] = ({
                "id": f"store:{short}", "layer": STORES_LAYER, "label": _in_words(short), "sub": "not described yet", "icon": "\U0001F5C3\uFE0F",
                "tables": [name], "what": f"A table that holds memory and that the catalog does not describe yet ({name}).",
                "kept": "Not stated: the catalog does not describe this store."}, name, moment)
    return found


NEW_STORES = new_stores(STORE_GROUPS)
_BOXES = {**{box["id"]: box for box in _MAP["boxes"]}, **{key: box for key, (box, _, _) in NEW_STORES.items()}}
NONE_YET = "none yet"
NOT_NAMED = "not recorded"
# The kinds of request a caller of the request log is, by who that is on the diagram; a tool by its agent.
_CALLERS = {"dashboard": "pages", "scheduler": "jobs", "operator_chat": "chat"}


def _limits() -> dict:
    """The limits the words of the catalog name in braces, from the code or the setting that holds each."""
    kept = workspace_catalog.retention()
    prune = kept["memories"]["working_memory_prune_interval_seconds"]
    cache = memory_cache.get_memory_cache().stats
    return {
        "working_cleanup": (f"Expired items are exported and removed every {prune / 3600:g} hours." if prune
                            else "The clean-up is switched off: expired items stay in the table."),
        "semantic_kept": "There is no age limit." if kept["memories"]["semantic"] == "forever" else f"{kept['memories']['semantic']}.",
        "cycle_note_days": memory_v2.CYCLE_NOTE_DAYS, "interactive_days": kept["sessions"]["interactive_days"],
        "cron_days": kept["sessions"]["cron_days"], "recall_log_days": recall_policy.RECALL_LOG_KEEP_DAYS,
        "directions_days": workspace_catalog.value("directions", "inactive_days"),
        "recall_limit": memory_cache.SEMANTIC_MEMORY_LIMIT, "skill_days": knowledge_sources.SKILL_DAYS,
        "model_days": knowledge_sources.MODEL_DAYS, "embedding_minutes": cache["embedding_cache"]["ttl_seconds"] // 60,
        "semantic_seconds": cache["semantic_cache"]["ttl_seconds"], "graph_seconds": cache["graph_cache"]["ttl_seconds"],
    }


def _said(words: str | None, limits: dict) -> str | None:
    return words.format(**limits) if words else None


# ── The jobs that write or read memory ───────────────────────────────────────────────────────────

_TOOL = re.compile(r"\b([a-z][a-z0-9]*(?:_[a-z0-9]+)*)__([a-z][a-z0-9_]*)")
_CALL = re.compile(r"(?<![\w.])([a-z][a-z0-9_]*)\(")


def tools_named(payload: str | None, payload_type: str | None, known) -> set[str]:
    """The tools the text of a job names, as ``<skill>__<tool>``: written so, or a tool of the API client called by its
    bare name; for a skill job the one it calls. Naming is not calling: a run need not have used the tool."""
    text = str(payload or "")
    if payload_type == "skill":
        skill, _, tool = (text.split() or [""])[0].partition(".")
        return {f"{skill}__{tool}"} & known
    bare = {f"api_client__{name}" for name in _CALL.findall(text) if "__" not in name}
    return ({f"{skill}__{tool}" for skill, tool in _TOOL.findall(text)} | bare) & known


def _targets(mapped: dict) -> dict[str, list[str]]:
    """{tool: the boxes it writes or reads}, from the routes the code of the tool calls and the boxes that name these
    routes; a box that names the tool itself comes first. A new store is reached by the tables the route names."""
    by_tool, by_route = {}, {}
    for box in _MAP["boxes"]:
        for tool in box.get("tools", ()):
            by_tool.setdefault(tool, []).append(box["id"])
        for route in [*box.get("written_by", ()), *(f"GET {path}" for path in box.get("routes", ()))]:
            method, _, path = route.partition(" ")
            by_route.setdefault(declared_map.route_key(method, path), []).append(box["id"])
    of_table = {table: key for key, (_, table, _) in NEW_STORES.items()}
    found = {}
    for tool in mapped["tools"].values():
        routes = [link["route"] for link in tool["routes"]]
        touched = [of_table[link["table"]] for route in routes for link in mapped["routes"][route]["tables"] if link["table"] in of_table]
        name = f"{tool['skill']}__{tool['tool']}"
        found[name] = list(dict.fromkeys(by_tool.get(name) or [box for route in routes for box in by_route.get(route, ())] + touched))
    return found


_REACHED: dict = {}


def _reached() -> dict[str, list[str]]:
    """The boxes of every tool, read from the code once."""
    if not _REACHED:
        _REACHED.update(_targets(declared()))
    return _REACHED


def _jobs_of(rows: list[tuple] | None) -> list[dict]:
    """The jobs of the table that belong here, those with words of the catalog first: each with the boxes it writes or
    starts and those it reads. While the table cannot be read: the jobs the catalog has words for, without a line."""
    order = {name: at for at, name in enumerate(_WORDS)}
    if rows is None:
        return [{**words, "row": None, "writes": [], "reads": []} for words in _WORDS.values()]
    reached, found = _reached(), []
    for name, shown, schedule, enabled, last, status, payload_type, payload in rows:
        boxes = list(dict.fromkeys(box for tool in sorted(tools_named(payload, payload_type, reached.keys())) for box in reached[tool]))
        if boxes:
            reads = [box for box in boxes if _BOXES[box].get("routes")]
            found.append({"label": shown or _in_words(name), "what": "The catalog has no words for this job.", **_WORDS.get(name, {}), "name": name,
                          "row": (schedule, enabled, last, status), "writes": [box for box in boxes if box not in reads], "reads": reads})
    return sorted(found, key=lambda job: (order.get(job["name"], len(order)), job["label"]))[:_MAP["own_names"]["jobs"]]


# ── One reading of the stores ────────────────────────────────────────────────────────────────────

class _Bounded(_Source):
    """The reads of one answer, each within the catalog's time: a slow one is a missing figure, not a slow page."""

    limited = False

    async def rows(self, name: str, stmt) -> list[tuple] | None:
        if not self.limited:
            try:
                await memory_cache.set_transaction_setting(self.db, "statement_timeout", _MAP["statement_timeout_ms"])
                self.limited = True
            except Exception as exc:
                logger.warning("memory flow: no time limit was set: %s", type(exc).__name__)
                await self._start_over()
        return await super().rows(name, stmt)

    async def _start_over(self) -> None:
        self.limited = False  # the limit is the transaction's
        await super()._start_over()


def _tally(moment, since: datetime, *group, where=()):
    """The columns of a small store: its groups, its rows, those of the period and its newest moment."""
    stmt = select(*group, func.count(), func.count().filter(moment >= since), func.max(moment)).where(*where)
    return stmt.group_by(*group) if group else stmt


def _sessions(since: datetime):
    """Kept sessions with a message in the period by type, live and archived: a private one is never archived."""
    def one(model, *where):
        return (select(model.session_type, func.count(), func.max(model.updated_at))
                .where(model.updated_at >= since, *where).group_by(model.session_type))

    return union_all(one(EngineChatSession, private_session.kept_sessions()), one(EngineChatSessionArchive))


def _reads(since: datetime):
    """The answered requests of the routes that read memory: who asked, which route, which tables."""
    routes = sorted({route for box in READERS for route in box["routes"]})
    group = (RequestLog.caller, RequestLog.agent_id, RequestLog.route, RequestLog.tables_read)
    return (select(*group, func.count())
            .where(RequestLog.at >= since, RequestLog.method == "GET", RequestLog.route.in_(routes),
                   RequestLog.status < request_flow.FAILURE_STATUS).group_by(*group))


async def _read(db: AsyncSession, minutes: int) -> SimpleNamespace:
    """Every figure of both routes, in short statements over small tables or over an index of time."""
    until = datetime.now(timezone.utc)
    since, source = until - timedelta(minutes=minutes), _Bounded(db)
    records = KnowledgeEntity.properties["source"].astext == knowledge_sources.OWNED
    linked = KnowledgeRelation.properties["source"].astext == knowledge_sources.OWNED
    touched = func.coalesce(WorkingMemory.updated_at, WorkingMemory.created_at)
    started = (EngineRun.kind == engine_runs.CRON, EngineRun.started_at >= since)
    held = {
        "semantic": ("semantic memory", _tally(SemanticMemory.created_at, since, SemanticMemory.category, SemanticMemory.source,
                                               SemanticMemory.sensitivity, where=(memory_v2.in_use(SemanticMemory),))),
        "kv": ("key-value memory", _tally(Memory.created_at, since, Memory.sensitivity)),
        "working": ("working memory", select(func.count(), func.count().filter(touched >= since), func.max(touched),
                                             func.count().filter(_not_expired_clause()))),
        "entities": ("things of the graph", _tally(KnowledgeEntity.created_at, since, case((records, True), else_=False))),
        "relations": ("links of the graph", _tally(KnowledgeRelation.created_at, since, case((linked, True), else_=False))),
        "lessons": ("lessons", _tally(LessonLearned.created_at, since, case(
            (LessonLearned.context["derived"].astext == "true", True), else_=False))),
        "notes": ("the index of her files", _tally(ArtifactIndex.modified_at, since)),
        "tickets": ("tickets", _tally(Ticket.updated_at, since)),
        "news": ("news sites", _tally(WebsiteSource.last_used, since)),
        "sessions": ("sessions", _sessions(since)),
        "posts": ("posts", select(func.count(), func.max(SocialPost.posted_at)).where(
            SocialPost.posted_at >= since, SocialPost.platform.in_([*memory_v2.PUBLISHED, *memory_v2.READER_DIGESTS]),
            func.lower(func.coalesce(SocialPost.metadata_json["simulated"].astext, "")).notin_(("true", "1")))),
        # Large tables: the period by the index of its time, the newest moment by the same index, the rows once a day.
        "archived": ("messages archived", select(func.count()).select_from(EngineChatMessageArchive).where(
            EngineChatMessageArchive.archived_at >= since)),
        "archive_newest": ("the newest archived message", select(func.max(EngineChatMessageArchive.archived_at))),
        "thoughts": ("thoughts", select(func.count()).select_from(Thought).where(Thought.created_at >= since)),
        "thoughts_newest": ("the newest thought", select(func.max(Thought.created_at))),
        "activities": ("activities", select(func.count()).select_from(ActivityLog).where(ActivityLog.created_at >= since)),
        "activities_newest": ("the newest activity", select(func.max(ActivityLog.created_at))),
        "daily": ("the daily row counts", select(DataHealthDaily.counts, DataHealthDaily.created_at)
                  .order_by(DataHealthDaily.day.desc()).limit(1)),
        "calls": ("tool calls", select(func.count(), func.count().filter(SkillInvocation.success.is_(False)))
                  .where(SkillInvocation.created_at >= since)),
        "failed_runs": ("failed job runs", select(func.count()).select_from(EngineRun).where(
            *started, EngineRun.outcome == engine_runs.FAILED)),
        # The text of a job is read for the tools it names (tools_named) and goes no further.
        "job_rows": ("scheduled jobs", select(
            EngineCronJob.id, EngineCronJob.name, EngineCronJob.schedule, EngineCronJob.enabled, EngineCronJob.last_run_at,
            EngineCronJob.last_status, EngineCronJob.payload_type, EngineCronJob.payload).order_by(EngineCronJob.id)),
        "runs": ("job runs", select(EngineRun.job_id, EngineRun.outcome, func.count()).where(
            *started, EngineRun.outcome.is_distinct_from(engine_runs.SKIPPED)).group_by(EngineRun.job_id, EngineRun.outcome)),
        "recalls": ("the recall log", select(RecallLog.session_type, RecallLog.kind, RecallLog.outcome, func.count())
                    .where(RecallLog.created_at >= since).group_by(RecallLog.session_type, RecallLog.kind, RecallLog.outcome)),
        "recall_newest": ("the newest recall", select(func.max(RecallLog.created_at))),
        "queries": ("graph queries", select(func.count()).select_from(KnowledgeQueryLog).where(
            KnowledgeQueryLog.created_at >= since, KnowledgeQueryLog.query_type.in_(("kg_search", "kg_traverse")))),
        "recording": ("since when requests are recorded", select(func.min(RequestLog.at))),
        "reads": ("the request log", _reads(since)),
    }
    for key, (_, name, moment) in NEW_STORES.items():
        held[key] = (name, _tally(moment, since) if moment is not None else select(func.count()).select_from(Memory.metadata.tables[name]))
    rows = {key: await source.rows(name, stmt) for key, (name, stmt) in held.items()}
    return SimpleNamespace(
        minutes=minutes, since=since, until=until, unavailable=source.unavailable, jobs=_jobs_of(rows.pop("job_rows")),
        kinds=_own_kinds(rows["semantic"]), new={key: rows.pop(key) for key in NEW_STORES}, **rows)


_PLAIN = re.compile(r"[a-z][a-z0-9_]{1,39}")


def _own_kinds(rows: list[tuple] | None) -> dict:
    """The categories without a label that are shown by their own name: a plain word, of a memory that agents may read
    (never one that only the owner's personal memories carry), the largest first and at most as many as the catalog says."""
    counted: Counter = Counter()
    shown = memory_scope.classes_for(memory_scope.AGENT_WORK)
    for category, _, sensitivity, count, _, _ in rows or []:
        if category not in _KINDS and _PLAIN.fullmatch(category or "") and sensitivity in shown:
            counted[category] += int(count)
    return {name: {"key": name, "label": _in_words(name)} for name, _ in counted.most_common(_MAP["own_names"]["kinds"])}


_kept: dict[int, tuple[float, SimpleNamespace]] = {}
_reading = asyncio.Lock()


async def _facts(db: AsyncSession, minutes: int | None) -> SimpleNamespace:
    """The reading of a period: the one of the last seconds, else a new one. Of two that ask at once, one reads.
    A reading that misses a figure is not kept."""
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

def _one(rows: list[tuple] | None):
    """The first value of a statement of one row; None when it could not be read."""
    return rows[0][0] if rows else None


def _sum(rows: list[tuple] | None, index: int, *match) -> int | None:
    """The sum of a column over the grouped rows that begin with ``match``; None when they could not be read."""
    return None if rows is None else sum(int(row[index] or 0) for row in rows if row[:len(match)] == match)


def _newest(moments) -> datetime | None:
    return max((moment for moment in moments if isinstance(moment, datetime)), default=None)


def _writer(category: str | None, source: str | None) -> str:
    """The box of the processing that wrote a semantic memory, by its source and its kind."""
    if source in _MAP["summary_writers"]:
        return "compression"
    if source == memory_file_ingest.SOURCE_TAG:
        return "ingest"
    return _KINDS.get(category, {}).get("from", "refresh") if source == memory_v2.SOURCE else "rules"


def _kind(facts, category: str | None) -> dict:
    """The kind a page names a category by: its label, its own name where that may be shown, else the other kinds."""
    return _KINDS.get(category) or facts.kinds.get(category) or _OTHER


def _of_period(facts, *by) -> Counter | None:
    """Semantic memories of the period by the functions of (category, source) given."""
    if facts.semantic is None:
        return None
    counted: Counter = Counter()
    for category, source, _, _, recent, _ in facts.semantic:
        counted[tuple(one(category, source) for one in by)] += int(recent or 0)
    return counted


def _turn(session_type: str | None) -> str:
    """Whose turn a session of this type is."""
    return next((who for who in ("chat", "jobs") if session_type in _MAP["sessions"][who]), "specialists")


def _asker(caller: str, agent: str | None) -> str | None:
    """Who asked: a page, the scheduler, the owner's chat, or the agent of a tool call; None: the row names nobody."""
    if caller in _CALLERS:
        return _CALLERS[caller]
    return None if not agent else "herself" if agent in _MAP["herself"] else "specialists"


def _measured_reads(facts) -> dict | None:
    """{box: (its requests by store, by who asked, by route)}; None: the request log could not be read."""
    if facts.reads is None:
        return None
    of_route = {route: box for box in READERS for route in box["routes"]}
    counted = {box["id"]: (Counter(), Counter(), Counter()) for box in READERS}
    for caller, agent, route, tables, count in facts.reads:
        box = of_route[route]
        stores, askers, routes = counted[box["id"]]
        # The index of her files is not read for a file: every request of that box is a read of them.
        reads = {**box["reads"], **{key: [table] for key, (_, table, _) in NEW_STORES.items()}}
        stores.update({store: int(count) for store, names in reads.items() if not names or set(names) & set(tables or ())})
        askers[_asker(caller, agent)] += int(count)
        routes[route] += int(count)
    return counted


def _measures(facts) -> dict:
    """Every measure a line of the catalog can name: a count, a count by part, or None when it could not be read."""
    sessions = lambda who: None if facts.sessions is None else _parted(  # noqa: E731
        (kind, count) for kind, count, _ in facts.sessions if kind in _MAP["sessions"][who])
    written = _of_period(facts, _writer, lambda category, _: _kind(facts, category)["label"])
    recalls = lambda pick, part: None if facts.recalls is None else _parted((part(row), row[3]) for row in facts.recalls if pick(row))  # noqa: E731
    searched = (recall_policy.SENT, recall_policy.NOTHING)
    outcome, kind = (lambda row: str(row[2]).replace("_", " ")), (lambda row: row[1])
    owned = lambda flag: None if None in (facts.entities, facts.relations) else {  # noqa: E731
        "things": _sum(facts.entities, 2, flag), "links": _sum(facts.relations, 2, flag)}
    failed = facts.calls[0][1] if facts.calls else None
    return {
        "chats": sessions("chat"), "delegated": sessions("delegated"),
        "social": _one(facts.posts), "tickets": _sum(facts.tickets, 1), "thoughts": _one(facts.thoughts),
        "failures": None if failed is None or facts.failed_runs is None else {"tool calls": failed, "job runs": _one(facts.failed_runs)},
        "working": _sum(facts.working, 1), "kv": _sum(facts.kv, 2), "notes": _sum(facts.notes, 1),
        "graph_own": owned(False), "graph_records": owned(True),
        "lessons_own": _sum(facts.lessons, 2, False), "lessons_counted": _sum(facts.lessons, 2, True),
        "archived": _one(facts.archived),
        **{f"rows:{key}": _sum(rows, 1) for key, rows in facts.new.items() if NEW_STORES[key][2] is not None},
        **{f"written:{box}": None if written is None else _parted((part, count) for (who, part), count in written.items() if who == box)
           for box in ("rules", "refresh", "ingest", "compression")},
        "recalled:semantic": recalls(lambda row: row[1] == recall_policy.SEMANTIC and row[2] in searched, outcome),
        "recalled:archive": recalls(lambda row: row[1] == recall_policy.ARCHIVE and row[2] in searched, outcome),
        "recall_rows": recalls(lambda row: True, outcome),
        **{f"sent:{who}": recalls(lambda row, who=who: row[2] == recall_policy.SENT and _turn(row[0]) == who, kind)
           for who in ("chat", "jobs", "specialists")},
    }


def _parted(pairs) -> dict:
    """{part: its count} of (part, count); a part without a row is not named."""
    counted: Counter = Counter()
    for part, count in pairs:
        counted[str(part)] += int(count or 0)
    return {part: count for part, count in counted.items() if count}


def _line(line: dict, measures: dict, limits: dict) -> dict:
    """A line of the catalog: with its measure when it names one, else declared."""
    ends, what = (line["from"], line["to"], line["kind"]), _said(line["what"], limits)
    # Whose records are on the line: what the catalog says, else, for a line out of a source, that source.
    carries = line.get("carries") or ([line["from"]] if _ROLES[_BOXES[line["from"]]["layer"]] == "source" else None)
    carried = {"carries": carries} if carries else {}
    if "count" not in line:
        return {**_stated(*ends, what), **carried}
    held = measures[line["count"]]
    return {**(_edge(*ends, held, what) if isinstance(held, dict) else _edge(*ends, None, what, count=held)), **carried}


def _read_lines(facts) -> list[dict]:
    """The lines of the boxes that answer requests: from the stores they read and to who asked. While the request log
    holds no row at all the two are declared."""
    counted, recorded = _measured_reads(facts), _one(facts.recording) is not None or facts.recording is None
    lines = []
    for box in READERS:
        # A new store has a line where a request of the period read it.
        new = [store for store in NEW_STORES if store not in box["reads"] and counted and counted[box["id"]][0][store]]
        ways = [(store, box["id"], "read", 0, store, f"Requests of the period that read {_BOXES[store]['label'].lower()} here.") for store in [*box["reads"], *new]]
        ways += [(box["id"], who, "use", 1, who, f"Requests of the period that {_BOXES[who]['label']} made here.") for who in box["used_by"]]
        for source, target, kind, index, key, what in ways:
            what = f"{what} Counted in the request log ({_t(RequestLog)}), answered requests only."
            lines.append(_stated(source, target, kind, what) if not recorded else
                         _edge(source, target, kind, None, what, count=None if counted is None else counted[box["id"]][index][key]))
    return lines


def _runs(facts, name: str) -> dict | None:
    """The runs of a job started in the period, by outcome."""
    return None if facts.runs is None else _parted((outcome or "still open", count) for job, outcome, count in facts.runs if job == name)


def _run_lines(facts) -> list[dict]:
    """From each job to what it writes or starts; a job that only reads: to where it reads. A trace ends at a reader:
    what others found there is not the job's."""
    def one(job: dict, target: str, how: str) -> dict:
        return _edge(f"job:{job['name']}", target, "run", _runs(facts, job["name"]), (
            f"Runs of this job started in the period, by outcome ({_t(EngineRun)}). {job['what']} Its text names a tool that {how}; "
            "a run need not have used it."))

    return [line for job in facts.jobs for line in (
        [one(job, target, "writes here or starts this step") for target in job["writes"]]
        or [{**one(job, target, "reads here"), "stops": True} for target in job["reads"]])]


_DAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def schedule_words(schedule: str | None) -> str:
    """A schedule in words where it is a plain one (every n hours, daily, weekly, UTC); any other as it is written."""
    if str(schedule or "").startswith("CRON_TZ="):  # aria_engine/scheduler.py: the time zone comes first
        zone, _, rest = str(schedule).removeprefix("CRON_TZ=").partition(" ")
        return f"{schedule_words(rest)} {zone.rsplit('/', 1)[-1].replace('_', ' ')}"
    fields = str(schedule or "").split()
    if len(fields) == 1 and fields[0][:-1].isdigit() and fields[0][-1] in "mh":
        return f"every {fields[0][:-1]} {'min' if fields[0][-1] == 'm' else 'h'}"
    if len(fields) == 6 and fields[3:] == ["*"] * 3 and "," in fields[2] and fields[2].replace(",", "").isdigit():
        hours = [int(hour) for hour in fields[2].split(",") if hour]
        if hours == list(range(0, 24, 24 // len(hours))):
            return f"every {24 // len(hours)} h"
    if len(fields) != 6 or not fields[1].isdigit() or fields[3:5] != ["*", "*"]:
        return str(schedule or "")
    minute, hour, day = fields[1], fields[2], fields[5]
    if hour.startswith("*/") and hour[2:].isdigit() and day == "*":
        return f"every {hour[2:]} h"
    if not hour.isdigit() or not (day == "*" or day in "01234567"):
        return str(schedule)
    return f"{'daily' if day == '*' else _DAYS[int(day)][:3]} {int(hour):02d}:{int(minute):02d}"


def _moved(facts) -> dict:
    """What moved in a box in the period, for the boxes no line counts: with it such a box is busy or idle, not unknown.
    None: it could not be read, or nothing dates its rows; such a box is never idle."""
    moved = {"activities": _one(facts.activities), "news": _sum(facts.news, 1)}
    for job in facts.jobs:
        runs = _runs(facts, job["name"])
        moved[f"job:{job['name']}"] = None if runs is None or job["row"] is None else sum(runs.values())
    return {**moved, **{key: _sum(rows, 1) if NEW_STORES[key][2] is not None else None for key, rows in facts.new.items()}}


def _nodes(facts) -> list[dict]:
    moved = _moved(facts)

    def node(node_id: str, layer: str, label: str, sub: str, icon: str, **more) -> dict:
        return {"id": node_id, "layer": layer, "role": _ROLES[layer], "label": label, "sub": sub, "opens": False, "icon": icon, **more,
                **({"moved": moved[node_id]} if node_id in moved else {})}

    def state(row: tuple | None) -> str:
        return "not available" if row is None else f"{schedule_words(row[0])} · {(row[3] or 'never run') if row[1] else 'off'}"

    boxes = [node(box["id"], box["layer"], box["label"], box["sub"], box["icon"], opens=bool(box.get("opens")),
                  **({"open": True} if box.get("open") else {})) for box in _BOXES.values()]
    return [*boxes, *(node(f"job:{job['name']}", JOBS_LAYER, job["label"], state(job["row"]), _MAP["job_icon"]) for job in facts.jobs)]


@router.get("/memory-flow")
async def memory_flow(
    minutes: int | None = Query(None, ge=1, description="Length of the period in minutes, ending now."),
    db: AsyncSession = Depends(get_db),
):
    """How memory works, as boxes and lines: each line with what moved along it in the last ``minutes``
    minutes, or declared when no stored row counts it. Counts and times only."""
    facts, limits = await _facts(db, minutes), _limits()
    measures, recording = _measures(facts), _one(facts.recording)
    return {
        "period": {"minutes": facts.minutes, "since": facts.since.isoformat(), "until": facts.until.isoformat()},
        "periods": _MAP["periods"],
        "refresh_seconds": _MAP["refresh_seconds"],
        "layers": _MAP["layers"],
        "spacing": _MAP["spacing"],
        # What the page can do with this answer: which boxes the idle switch folds or mutes, how a trace is found, and
        # that a press on a phone leads to the panel beneath this long drawing.
        "idle": _MAP["idle"],
        "trace": {"by": "lines", "matches": _MAP["trace"]["matches"], "note": _MAP["trace"]["note"],
                  "bases": [{"key": key, **_MAP["trace"]["bases"][key]} for key in (MEASURED, DECLARED)]},
        "panel_follows": True,
        "kinds": _MAP["kinds"],
        "legend": _MAP["legend"],
        "recording": {"since": _iso(recording), "words": _MAP["recording"]["since" if recording else "not_yet"]},
        "nodes": _nodes(facts),
        "edges": [*(_line(line, measures, limits) for line in _MAP["lines"]), *_read_lines(facts), *_run_lines(facts)],
        "unavailable": facts.unavailable,
        "note": _MAP["note"],
    }


# ── The panel of one box ─────────────────────────────────────────────────────────────────────────

def _moment(label: str, moment, known: bool) -> dict:
    """A time of a panel: ``none yet`` when there is no such row, null when it could not be read."""
    return _figure(label, _iso(moment), time=True) if moment else _figure(label, NONE_YET if known else None)


def _tallied(rows: list[tuple] | None, at: int = 0, period: str = "From the period") -> list[dict]:
    """Rows, rows of the period and the newest moment of a tally whose counts start at column ``at``."""
    return [_figure("Rows", _sum(rows, at)), _figure(period, _sum(rows, at + 1)),
            _moment("Newest", None if rows is None else _newest(row[at + 2] for row in rows), rows is not None)]


def _daily(facts, model) -> list[dict]:
    """The rows of a large table as the daily count of the API found them, and when that was."""
    counts, at = facts.daily[0] if facts.daily else (None, None)
    rows = (counts or {}).get(_t(model))
    return [_figure("Rows, counted once a day", rows), _moment("Counted", at if rows is not None else None, False)]


def _classes(rows: list[tuple] | None, index: int, count: int) -> dict:
    parts = None if rows is None else _parted((row[index], row[count]) for row in rows)
    return _group("classes", "By class", "Who may read a row depends on its class.",
                  None if parts is None else [_row(name, count=parts.get(name, 0)) for name in memory_scope.classes()])


def _semantic_inside(facts, node_id: str) -> dict:
    """Semantic memory by kind: a child for each kind that has a row, and the lines that end on it."""
    rows, held = facts.semantic, {}
    for category, _, _, count, recent, newest in rows or []:
        one = held.setdefault(_kind(facts, category)["key"], [0, 0, None])
        one[0], one[1], one[2] = one[0] + int(count), one[1] + int(recent or 0), _newest((one[2], newest))
    ordered = [kind for kind in [*_KINDS.values(), *facts.kinds.values(), _OTHER] if kind["key"] in held]
    ordered.sort(key=lambda kind: -held[kind["key"]][0])
    written = _of_period(facts, _writer, lambda category, _: _kind(facts, category)["key"]) or {}
    what = {line["from"]: line["what"] for line in _MAP["lines"] if line["to"] == node_id and line["kind"] == "write"}
    child = lambda kind: _child(  # noqa: E731
        f"kind:{kind['key']}", kind["label"], f"{held[kind['key']][0]:,}", held[kind["key"]][1], role="kind",
        title=f"{kind['label']}: {held[kind['key']][0]:,} rows, {held[kind['key']][1]:,} from the period", groups=[_group(
            "kind", "This kind", "The rows of this kind and its newest one.",
            [_row("Rows", count=held[kind["key"]][0]), _row("From the period", count=held[kind["key"]][1]),
             _row("Newest", time=_iso(held[kind["key"]][2]), sub="" if held[kind["key"]][2] else NONE_YET)])])

    def carried(who: str, kind: str) -> dict:
        one = _KINDS.get(kind, {})
        made = ["own"] if who == "rules" else one.get("made_of") if one.get("from") == who else None
        return {"carries": made} if made else {}

    return {
        "figures": _tallied(rows, 3),
        "groups": [
            _group("kinds", "By kind", "The rows of each kind. A kind without a label has its own name where agents may read it; the rest are other kinds.", None if rows is None else [
                _row(kind["label"], count=held[kind["key"]][0], time=_iso(held[kind["key"]][2])) for kind in ordered]),
            _classes(rows, 2, 3),
        ],
        "children": [child(kind) for kind in ordered],
        "edges": [{**_edge(who, f"kind:{kind}", "write", None, what[who], count=count), **carried(who, kind)}
                  for (who, kind), count in written.items() if count],
    }


def _job_inside(facts, job: dict) -> dict:
    runs = _runs(facts, job["name"])
    of_period = _figure("Runs of the period", None if runs is None else sum(runs.values()))
    if job["row"] is None:
        return {"figures": [_figure("State", None), of_period]}
    schedule, enabled, last, status = job["row"]
    named = lambda key, label, what: _group(key, label, what, [_row(_BOXES[box]["label"], node=box) for box in job[key]])  # noqa: E731
    return {
        "figures": [
            _figure("Schedule" if str(schedule or "").startswith("CRON_TZ=") else "Schedule, UTC", schedule_words(schedule)),
            _figure("State", "on" if enabled else "off"), _moment("Last run", last, True), _figure("Last outcome", status or NONE_YET), of_period],
        "groups": [named("writes", "Writes to", "Its text names a tool that writes here or starts this step."),
                   named("reads", "Reads from", "Its text names a tool that reads here.")],
    }


def _reader_inside(facts, box: dict) -> dict:
    counted = _measured_reads(facts)
    recorded = _one(facts.recording) is not None
    _, askers, routes = counted[box["id"]] if counted is not None and recorded else (None, None, None)
    names = {who: _BOXES[who]["label"] for who in ("herself", "specialists", "chat", "jobs", "pages")}
    more = [_figure("Queries in the graph's own log", _one(facts.queries))] if box["id"] == "search_graph" else []
    return {
        "figures": [_figure("Requests of the period", None if routes is None else sum(routes.values())), *more],
        "groups": [
            _group("askers", "Who asked", "Answered requests of the period by who asked.", None if askers is None else [
                _row(names.get(who, NOT_NAMED), count=count, **({"node": who} if who else {})) for who, count in askers.most_common()]),
            _group("routes", "Routes", "The routes of the API that read here.", [
                _row(route, count=None if routes is None else routes[route]) for route in box["routes"]]),
        ],
    }


def _cache_inside(facts) -> dict:
    stats = memory_cache.get_memory_cache().stats
    tiers = (("embedding_cache", "Vectors"), ("semantic_cache", "Recall results"), ("graph_cache", "Drawing of the memory graph"))
    return {
        "figures": [_figure("Entries now", stats["total_items"]), _figure("Found in the cache", stats["total_hits"]),
                    _figure("Not found", stats["total_misses"]), _moment("Counted since", datetime.fromisoformat(stats["started_at"]), True)],
        "groups": [_group("tiers", "The caches", "Entries now, and how often a lookup found one since the API started.", [
            _row(label, count=stats[key]["size"], sub=f"{stats[key]['hits']} found · {stats[key]['misses']} not found") for key, label in tiers])],
    }


def _graph_inside(facts) -> dict:
    both = None if None in (facts.entities, facts.relations) else [*facts.entities, *facts.relations]
    return {
        "figures": [_figure("Things", _sum(facts.entities, 1)), _figure("Links", _sum(facts.relations, 1)), *_tallied(both, 1)[1:]],
        "groups": [_group("parts", "Where they come from", "The part counted from records, and the part added by hand or by her.", None if both is None else [
            _row("Counted from records", count=_sum(both, 1, True)), _row("Added", count=_sum(both, 1, False))])],
    }


def _recall_inside(facts) -> dict:
    by = lambda index: None if facts.recalls is None else [  # noqa: E731
        _row(name.replace("_", " "), count=count) for name, count in Counter(_parted((row[index], row[3]) for row in facts.recalls)).most_common()]
    return {"figures": [_figure("Recalls of the period", _sum(facts.recalls, 3)), _moment("Newest", _one(facts.recall_newest), facts.recall_newest is not None)],
            "groups": [_group("outcomes", "By outcome", "What came of each recall.", by(2)),
                       _group("asked", "By store asked", "Semantic memory, or the message archive.", by(1))]}


def _sessions_inside(facts, who: str) -> dict:
    rows = None if facts.sessions is None else [row for row in facts.sessions if row[0] in _MAP["sessions"][who]]
    return {"figures": [_figure("Active in the period", _sum(rows, 1)),
                        _moment("Newest of the period", _newest(row[2] for row in rows or []), rows is not None)], "groups": []}


def _embedding_inside() -> dict:
    key = get_embedding_model()
    return {"figures": [_figure("Model", (model_names() or {}).get(key, key)), _figure("Numbers per text", get_embedding_dimensions())], "groups": []}


def _user_inside(facts, who: str) -> dict:
    """What one user received: its recalls and its requests, by the box that answered them."""
    counted, recorded = _measured_reads(facts), _one(facts.recording) is not None
    asked = None if counted is None or not recorded else [
        _row(box["label"], node=box["id"], count=counted[box["id"]][1][who]) for box in READERS if counted[box["id"]][1][who]]
    sent = _measures(facts).get(f"sent:{who}", {})
    figures = [] if who in ("herself", "pages") else [_figure("Recalls that added something", None if sent is None else sum(sent.values()))]
    return {"figures": [*figures, _figure("Requests of the period", None if asked is None else sum(row["count"] for row in asked))],
            "groups": [_group("asked", "What it asked", "Answered requests of the period by where they were answered.", asked)]}


def _job(facts, node_id: str) -> dict | None:
    return next((job for job in facts.jobs if node_id == f"job:{job['name']}"), None)


def _inside(facts, node_id: str) -> dict | None:
    """The figures and lists of a box; None: there is no such box."""
    if (job := _job(facts, node_id)) is not None:
        return _job_inside(facts, job)
    if node_id in NEW_STORES:
        rows = facts.new[node_id]
        return {"figures": _tallied(rows) if NEW_STORES[node_id][2] is not None else [_figure("Rows", _sum(rows, 0))]}
    box = _BOXES.get(node_id)
    if box is None:
        return None
    if box.get("routes"):
        return _reader_inside(facts, box)
    if box["layer"] == "users":
        return _user_inside(facts, node_id)
    period, newest = "Of the period", lambda rows: _moment("Newest", _one(rows), rows is not None)
    measures = _measures(facts)
    own = lambda key: _figure(period, sum(measures[key].values()) if isinstance(measures[key], dict) else measures[key])  # noqa: E731
    calls = facts.calls[0] if facts.calls else (None, None)
    insides = {
        "chats": lambda: _sessions_inside(facts, "chat"), "delegated": lambda: _sessions_inside(facts, "delegated"),
        "tickets": lambda: {"figures": _tallied(facts.tickets, period="Made or changed in the period")},
        "thoughts": lambda: {"figures": [*_daily(facts, Thought), _figure(period, _one(facts.thoughts)), newest(facts.thoughts_newest)]},
        "activities": lambda: {"figures": [*_daily(facts, ActivityLog), _figure(period, _one(facts.activities)), newest(facts.activities_newest)]},
        "records": lambda: {"figures": [_figure("Tool calls of the period", calls[0]), _figure("Of them failed", calls[1]),
                                        _figure("Failed job runs of the period", _one(facts.failed_runs))]},
        "social": lambda: {"figures": [_figure(period, _one(facts.posts)), _moment(
            "Newest of the period", facts.posts[0][1] if facts.posts else None, facts.posts is not None)]},
        "news": lambda: {"figures": _tallied(facts.news, period="Used in the period")},
        "files": lambda: {"figures": [_figure("Sections in semantic memory", _sum(facts.semantic, 3, "souvenir"))]},
        "rules": lambda: {"figures": [], "groups": [{**_classes(facts.semantic, 2, 3), "key": "semantic", "label": "Semantic memory by class"},
                                                    {**_classes(facts.kv, 0, 1), "key": "kv", "label": "Key-value memory by class"}]},
        "embedding": _embedding_inside, "cache": lambda: _cache_inside(facts), "recall": lambda: _recall_inside(facts),
        "recall_log": lambda: {"figures": [*_daily(facts, RecallLog), own("recall_rows"), newest(facts.recall_newest)]},
        "store:working": lambda: {"figures": [*_tallied(facts.working, period="Written in the period"), _figure("Still valid", _sum(facts.working, 3))]},
        "store:kv": lambda: {"figures": _tallied(facts.kv, 1, "New keys of the period"), "groups": [_classes(facts.kv, 0, 1)]},
        "store:graph": lambda: _graph_inside(facts), "store:notes": lambda: {"figures": _tallied(facts.notes, period="Changed in the period")},
        "store:lessons": lambda: {"figures": _tallied(facts.lessons, 1), "groups": [_group("parts", "Where they come from", "Counted from repeated failures, or stored by a tool or a failed call.", None if facts.lessons is None else [
            _row("Counted from failures", count=_sum(facts.lessons, 1, True)), _row("Stored one by one", count=_sum(facts.lessons, 1, False))])]},
        "store:archive": lambda: {"figures": [*_daily(facts, EngineChatMessageArchive), _figure("Archived in the period", _one(facts.archived)),
                                              newest(facts.archive_newest)]},
        "archiving": lambda: {"figures": [_figure("Messages archived in the period", _one(facts.archived))]},
        "ingest": lambda: {"figures": [own("written:ingest")]}, "refresh": lambda: {"figures": [own("written:refresh")]},
        "compression": lambda: {"figures": [own("written:compression")]}, "graph_count": lambda: {"figures": [own("graph_records")]},
        "lesson_count": lambda: {"figures": [own("lessons_counted")]}, SEMANTIC: lambda: _semantic_inside(facts, node_id),
    }
    return insides.get(node_id, lambda: {"figures": []})()


@router.get("/memory-flow/node/{node_id}")
async def memory_flow_node(
    node_id: str,
    minutes: int | None = Query(None, ge=1, description="Length of the period in minutes, ending now."),
    db: AsyncSession = Depends(get_db),
):
    """The panel of one box of GET /memory-flow: its rows, its newest entry, how long it is kept and its page,
    with the kinds of semantic memory as ``children``. Counts and times only. 404: no such box."""
    facts, limits = await _facts(db, minutes), _limits()
    inside = _inside(facts, node_id)
    if inside is None:
        raise HTTPException(status_code=404, detail=f"No box '{node_id}' in the memory flow.")
    job = _job(facts, node_id)
    box = {**job, "link": _MAP["job_link"], "sub": "scheduled job"} if job else _BOXES[node_id]
    whole = {"groups": [], "children": [], "edges": [], **inside}
    return {
        "id": node_id, "kind": _ROLES[JOBS_LAYER if job else box["layer"]], "label": box["label"], "sub": box["sub"],
        "period": {"minutes": facts.minutes, "since": facts.since.isoformat(), "until": facts.until.isoformat()}, **whole,
        # Every kind is drawn, or folded by the idle switch of the page: idle is how many have nothing from the period.
        "more_children": 0, "limit": len(whole["children"]), "idle": sum(1 for child in whole["children"] if child["count"] == 0),
        "what": box["what"] if job else _said(box["what"], limits), "kept": _said(box.get("kept"), limits), "link": box.get("link"),
        "unavailable": facts.unavailable,
    }
