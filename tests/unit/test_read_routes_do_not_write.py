"""E13-S181a: a read route sends no INSERT, UPDATE or DELETE; what depended on the write still happens.

Each of the four routes is called over HTTP on a session that records what it is sent. The goals
board is also run on a real (SQLite) table beside the code it replaces, to show the same board.
"""
import sys
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import JSON, MetaData, String, create_engine, func, or_, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

NOW = datetime.now(timezone.utc)


def _answer(rows):
    result = MagicMock()
    result.all.return_value = result.scalars.return_value.all.return_value = list(rows)
    result.scalar.return_value = rows[0] if rows else None
    return result


class _Recorder:
    """A session that records what it is sent. ``answers``: (text found in the SQL, rows) pairs."""

    def __init__(self, *answers):
        self.answers, self.sent, self.added, self.commits = answers, [], [], 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, statement, params=None):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = " ".join(str(compiled).split())
        self.sent.append((sql, compiled.params))
        return _answer(next((rows for marker, rows in self.answers if marker in sql), []))

    def add(self, row):
        self.added.append(row)

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        pass

    @property
    def writes(self):
        """Everything that is not a read: write statements, added rows, commits."""
        statements = [sql for sql, _ in self.sent if sql.split(" ", 1)[0] in ("INSERT", "UPDATE", "DELETE")]
        return statements + self.added + ["COMMIT"] * self.commits


@pytest.fixture
def api(monkeypatch):
    """The routers on the real models; ``api.record`` is the session a background task opens."""
    for name in list(sys.modules):  # other unit tests leave a MagicMock in place of the `db` package
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.models as models
    import db.session
    from routers import goals, memories, working_memory

    for router, names in (
        (memories, ("SemanticMemory", "WorkingMemory", "Memory", "Thought", "LessonLearned", "CacheMetricSnapshot")),
        (working_memory, ("WorkingMemory", "WorkingMemoryCheckpoint")),
        (goals, ("Goal",)),
    ):
        for name in names:
            monkeypatch.setattr(router, name, getattr(models, name))
    record = _Recorder()
    monkeypatch.setattr(db.session, "AsyncSessionLocal", lambda: record)
    monkeypatch.setattr(working_memory, "AsyncSessionLocal", lambda: record)
    monkeypatch.setattr(memories, "generate_embedding", AsyncMock(return_value=[0.1] * 768))
    return SimpleNamespace(models=models, goals=goals, memories=memories, working_memory=working_memory, record=record)


def _http(router, session):
    from deps import get_db

    async def _session():
        yield session

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = _session
    return TestClient(app)


def _columns(model):
    return {column.name for column in model.__table__.columns}


# ── GET /memory-search/item ──────────────────────────────────────────────────

def test_opening_an_item_reads_its_row_whole_and_counts_no_access(api):
    Memory = api.models.SemanticMemory
    stored = Memory(id=uuid.uuid4(), content="the whole text " * 40, summary="a summary", category="note", importance=0.8,
                    source="work_cycle", metadata_json={"goal": "g-1"}, created_at=NOW - timedelta(days=9),
                    accessed_at=NOW - timedelta(days=3), access_count=4)
    request = _Recorder(("FROM aria_data.semantic_memories", [stored]))
    http = _http(api.memories.router, request)

    item = http.get("/memory-search/item", params={"type": "semantic_memory", "id": str(stored.id)}).json()

    assert request.writes == [] and api.record.sent == []  # no write in the request, none after it
    assert [sql.split(" ", 1)[0] for sql, _ in request.sent] == ["SELECT"]
    assert (item["text"], item["source"], item["category"], item["importance"]) == (stored.content, "work_cycle", "note", 0.8)
    assert (item["title"], item["metadata"], item["updated_at"]) == ("a summary", {"goal": "g-1"}, None)
    assert item["created_at"] and item["accessed_at"] and item["access_count"] == 4 == stored.access_count

    note = api.models.Memory(id=uuid.uuid4(), key="nas/backup", value={"day": "sunday"}, category="ops", created_at=NOW, updated_at=NOW)
    kept = _http(api.memories.router, _Recorder(("FROM aria_data.memories", [note]))).get(
        "/memory-search/item", params={"type": "kv_memory", "id": str(note.id)}).json()
    assert (kept["title"], kept["category"], kept["importance"]) == ("nas/backup", "ops", None) and '"day": "sunday"' in kept["text"]

    assert http.get("/memory-search/item", params={"type": "nothing", "id": str(stored.id)}).status_code == 400
    assert http.get("/memory-search/item", params={"type": "thought", "id": "not-an-id"}).status_code == 422
    empty = _Recorder()
    assert _http(api.memories.router, empty).get("/memory-search/item", params={"type": "thought", "id": str(uuid.uuid4())}).status_code == 404
    assert empty.writes == []


# ── GET /memories/search ─────────────────────────────────────────────────────

def test_search_writes_nothing_and_records_the_access_after_the_answer_only_when_asked(api):
    Memory = api.models.SemanticMemory
    seen = Memory(id=uuid.uuid4(), content="a note", summary="a", category="note", importance=0.8, source="test",
                  metadata_json={}, created_at=NOW - timedelta(days=9), accessed_at=NOW - timedelta(days=3), access_count=4)
    fresh = Memory(id=uuid.uuid4(), content="b note", summary="b", category="note", importance=0.5, source="test",
                   metadata_json={}, created_at=NOW - timedelta(days=1), accessed_at=None, access_count=0)
    request = _Recorder(("FROM aria_data.semantic_memories", [(seen, 0.25), (fresh, 0.5)]))
    http = _http(api.memories.router, request)

    plain = http.get("/memories/search", params={"query": "what did we learn"}).json()

    assert request.writes == [] and api.record.sent == []  # a bare GET changes nothing, anywhere
    assert list(plain) == ["memories", "query", "withheld"] and plain["withheld"] == {}  # S-175: nothing kept back
    shape = (_columns(Memory) - {"embedding"}) | {"similarity", "effective_importance"}
    assert all(set(memory) == shape for memory in plain["memories"])
    assert [(m["access_count"], m["similarity"], m["effective_importance"]) for m in plain["memories"]] == [
        (4, 0.75, 0.6859), (0, 0.5, 0.475),  # 0.8 × 0.95³ and 0.5 × 0.95¹: the stored last access decides
    ]

    asked = http.get("/memories/search", params={"query": "what did we learn", "touch_access": "true"}).json()

    assert request.writes == []  # nothing in the request's transaction
    assert (seen.access_count, fresh.accessed_at) == (4, None)  # the rows of the request are not touched
    # Today's answer: both columns as the record leaves them; everything else as without the record.
    assert [m["access_count"] for m in asked["memories"]] == [5, 1]
    assert [{**m, "access_count": None, "accessed_at": None} for m in asked["memories"]] == [
        {**m, "access_count": None, "accessed_at": None} for m in plain["memories"]]
    ((sql, bound),) = api.record.sent  # one statement, in a session of its own
    assert sql.startswith("UPDATE aria_data.semantic_memories SET accessed_at=")
    assert "access_count=(coalesce(aria_data.semantic_memories.access_count, " in sql
    assert sql.endswith("WHERE aria_data.semantic_memories.id IN (__[POSTCOMPILE_id_1])")
    assert bound["id_1"] == [seen.id, fresh.id] and api.record.commits == 1
    assert {m["accessed_at"] for m in asked["memories"]} == {bound["accessed_at"].isoformat()}


# ── GET /working-memory/context ──────────────────────────────────────────────

def test_context_writes_nothing_and_records_the_access_after_the_answer_only_when_asked(api):
    Row = api.models.WorkingMemory
    rows = [
        Row(id=uuid.uuid4(), category="goal", key=key, value=f"value of {key}", importance=importance, ttl_hours=None,
            source="test", checkpoint_id=None, created_at=NOW - timedelta(days=2), updated_at=NOW - timedelta(hours=5),
            accessed_at=NOW - timedelta(hours=7), access_count=count)
        for key, importance, count in (("often read", 0.5, 9), ("important", 0.9, 0))
    ]
    request = _Recorder(("FROM aria_data.working_memory", rows))
    http = _http(api.working_memory.router, request)

    plain = http.get("/working-memory/context").json()  # touch_access is false unless asked

    assert request.writes == [] and api.record.sent == []
    assert list(plain) == ["context", "count"] and plain["count"] == 2
    assert all(set(item) == _columns(Row) | {"relevance"} for item in plain["context"])
    # Nine reads outrank the higher importance: the access share of the ranking is at work.
    assert [(item["key"], item["access_count"]) for item in plain["context"]] == [("often read", 9), ("important", 0)]

    asked = http.get("/working-memory/context", params={"touch_access": "true"}).json()

    assert request.writes == [] and [row.access_count for row in rows] == [9, 0]
    assert [(item["key"], item["access_count"]) for item in asked["context"]] == [("often read", 10), ("important", 1)]
    ((sql, bound),) = api.record.sent
    assert sql.startswith("UPDATE aria_data.working_memory SET accessed_at=") and "updated_at" not in sql  # not a write of the item
    assert "access_count=(coalesce(aria_data.working_memory.access_count, " in sql
    assert sorted(bound["id_1"], key=str) == sorted((row.id for row in rows), key=str) and api.record.commits == 1
    assert {item["accessed_at"] for item in asked["context"]} == {bound["accessed_at"].isoformat()}
    assert [item["relevance"] for item in asked["context"]] == [item["relevance"] for item in plain["context"]]


@pytest.mark.asyncio
async def test_her_clients_ask_for_the_record_and_the_dashboard_and_the_scheduler_do_not():
    import inspect

    import httpx
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig, SkillResult, SkillStatus
    from aria_skills.working_memory import WorkingMemorySkill

    client = AriaAPIClient(SkillConfig(name="api_client", config={"api_url": "http://test-api:8000/api", "max_retries": 1}))
    client._client = AsyncMock(spec=httpx.AsyncClient)
    client._client.request.return_value = MagicMock(status_code=200, json=lambda: {"memories": [], "context": []})
    await client.search_memories_semantic(query="q", limit=3)
    await client.get_working_memory_context(limit=7)
    skill = WorkingMemorySkill(SkillConfig(name="working_memory", config={}))
    skill._api, skill._status = AsyncMock(), SkillStatus.AVAILABLE
    skill._api.get.return_value = SkillResult.ok({"context": [], "count": 0})
    await skill.get_context(limit=10)

    sent = [(call.args[1], call.kwargs["params"]) for call in client._client.request.call_args_list]
    assert sent == [
        ("/memories/search", {"query": "q", "limit": 3, "touch_access": True}),
        ("/working-memory/context", {"limit": 7, "touch_access": True}),
    ]
    assert skill._api.get.call_args.kwargs["params"]["touch_access"] is True
    assert httpx.QueryParams({"touch_access": True})["touch_access"] == "true"  # what the route parses

    from aria_engine import scheduler
    from pathlib import Path

    assert '"touch_access": "false"' in inspect.getsource(scheduler.EngineScheduler._dispatch_to_agent)
    templates = Path(scheduler.__file__).resolve().parents[1] / "src" / "web" / "templates"
    assert "/working-memory/context?limit=20&touch_access=false" in (templates / "working_memory.html").read_text()
    assert "touch_access" not in (templates / "memory_explorer.html").read_text()  # the page's search is a bare GET


# ── GET /memory-cache/analytics ──────────────────────────────────────────────

ANALYTICS_KEYS = [
    "cache_stats", "cache_stats_source", "processes", "totals", "tier_analytics", "access_log_recent", "latency_stats", "vector_health", "timeseries",
    "memory_totals", "category_distribution", "source_distribution", "top_accessed", "recent_memories",
    "memory_timeline", "period_hours",
]


def _cache(hits):
    stats = {"total_hits": hits, "total_misses": hits, "total_items": 7, "overall_hit_rate": 0.5}
    latency = {"embedding": {"all": {"p50": 1.0, "p95": 2.0, "p99": 3.0}}}
    return SimpleNamespace(
        stats=stats, get_access_log=lambda limit: [{"tier": "embedding", "result": "hit"}],
        get_latency_stats=lambda: latency, get_vector_health=lambda: {"healthy": True},
        get_timeseries=lambda last_n: [{"time": "2026-12-18T10:00", "embedding_hits": hits}] if hits else [],
    )


def test_cache_analytics_writes_nothing_and_the_counters_are_kept_when_the_api_stops(api, monkeypatch):
    import asyncio

    from aria_engine import memory_cache

    monkeypatch.setattr(memory_cache, "get_memory_cache", lambda: _cache(hits=3))
    _fresh_api_process(api, monkeypatch)
    request = _Recorder()
    http = _http(api.memories.router, request)

    for _ in range(3):  # the page polls
        looked = http.get("/memory-cache/analytics").json()

    assert request.writes == [] and api.record.writes == []
    # live counters: the only snapshot read is the engine's, the other process (S-15K)
    assert [params["details_1"] for sql, params in request.sent if "cache_metric_snapshots" in sql] == ["process"] * 3
    assert list(looked) == ANALYTICS_KEYS and looked["cache_stats"]["total_hits"] == 3
    assert looked["cache_stats_source"] == "live" and [p["source"] for p in looked["processes"]] == ["live", "not_available"]

    assert asyncio.run(api.memories.persist_memory_cache_snapshot()) is True  # what the lifespan calls at shutdown
    (snapshot,) = api.record.added
    assert (snapshot.cache_type, snapshot.total_hits, snapshot.hit_rate, snapshot.latency_p95) == ("memory", 3, 0.5, 2.0)
    assert set(snapshot.details) == {"cache_stats", "latency_stats", "vector_health", "timeseries_tail", "process", "written_at"}
    assert snapshot.details["process"] == "api"
    assert api.record.commits == 1

    # After a restart the counters are empty: nothing is kept, and the page draws its chart from
    # the snapshot, as it did when the snapshots came from the page's own polling.
    monkeypatch.setattr(memory_cache, "get_memory_cache", lambda: _cache(hits=0))
    assert asyncio.run(api.memories.persist_memory_cache_snapshot()) is False and len(api.record.added) == 1
    restarted = _Recorder(("FROM aria_data.cache_metric_snapshots", [snapshot]))
    after = _http(api.memories.router, restarted).get("/memory-cache/analytics").json()
    assert after["timeseries"] == [{"time": "2026-12-18T10:00", "embedding_hits": 3}] and restarted.writes == []
    assert after["cache_stats_source"] == "snapshot" and after["cache_stats"]["total_hits"] == 3  # S-15K: not the zeros


def _fresh_api_process(api, monkeypatch):
    from aria_engine import cache_snapshots

    writer = cache_snapshots.CounterSnapshots(cache_snapshots.API, api.memories._snapshot_session)
    monkeypatch.setattr(api.memories, "_api_counters", writer)


def test_after_a_restart_the_route_answers_the_newest_snapshot_of_each_process_and_says_so(api, monkeypatch):
    """S-15K. 19 December, 13:09 UTC: zeros came back although a snapshot of 13:02 held 0 hits and 12 misses."""
    from aria_engine import memory_cache

    Snapshot = api.models.CacheMetricSnapshot
    written = Snapshot(  # by the API before S-15K: it names no process and has no hit
        cache_type="memory", total_hits=0, total_misses=12, total_items=4, hit_rate=0.0, created_at=NOW - timedelta(days=3),
        details={"cache_stats": {"total_hits": 0, "total_misses": 12, "total_items": 4, "overall_hit_rate": 0.0,
                                 "started_at": "2026-12-19T12:10:00+00:00"},
                 "latency_stats": {"embedding": {"all": {"p95": 9.0}}}},
    )
    engine = Snapshot(
        cache_type="memory", total_hits=3, total_misses=5, total_items=6, hit_rate=0.375,
        details={"cache_stats": {"total_hits": 3, "total_misses": 5, "total_items": 6, "overall_hit_rate": 0.375,
                                 "started_at": "2026-12-19T13:03:00+00:00"},
                 "process": "engine", "written_at": "2026-12-19T13:08:00+00:00"},
    )
    monkeypatch.setattr(memory_cache, "get_memory_cache", lambda: _cache(hits=0))
    restarted = _Recorder(("coalesce(", [written]), ("FROM aria_data.cache_metric_snapshots", [engine]))

    after = _http(api.memories.router, restarted).get("/memory-cache/analytics?hours=1").json()

    assert restarted.writes == [] and after["cache_stats_source"] == "snapshot"
    assert (after["cache_stats"]["total_hits"], after["cache_stats"]["total_misses"]) == (0, 12)
    assert after["latency_stats"] == {"embedding": {"all": {"p95": 9.0}}}
    newest, in_period = [sql for sql, _ in restarted.sent if "coalesce(" in sql]
    assert "created_at >=" not in newest and "created_at >=" in in_period  # the newest one, whatever its age
    assert after["processes"] == [
        {"process": "api", "source": "snapshot", "started_at": "2026-12-19T12:10:00+00:00",
         "as_of": (NOW - timedelta(days=3)).isoformat(), "total_hits": 0, "total_misses": 12, "total_items": 4, "hit_rate": 0.0},
        {"process": "engine", "source": "snapshot", "started_at": "2026-12-19T13:03:00+00:00",
         "as_of": "2026-12-19T13:08:00+00:00", "total_hits": 3, "total_misses": 5, "total_items": 6, "hit_rate": 0.375},
    ]
    assert after["totals"] == {"total_hits": 3, "total_misses": 17, "total_items": 10, "hit_rate": 0.15,
                               "processes": ["api", "engine"]}


def test_the_api_keeps_the_cache_counters_at_shutdown_and_on_a_timer_between_two_stops():
    from pathlib import Path

    main = (Path(__file__).resolve().parents[2] / "src" / "api" / "main.py").read_text()
    stop = main.index("    # Graceful shutdown")

    assert main.count("await persist_memory_cache_snapshot()") == 1
    assert stop < main.index("await persist_memory_cache_snapshot()") < main.index("await async_engine.dispose()")
    started = main.index("cache_snapshot_task = asyncio.create_task(memory_cache_snapshot_loop())")  # S-15K
    assert started < main.index("    yield\n") < main.index("cache_snapshot_task.cancel()") < stop


# ── GET /knowledge-graph/cache-analytics ─────────────────────────────────────

def test_knowledge_query_analytics_answer_the_queries_only_and_write_nothing(api, monkeypatch):
    """S-15K: the route wrote a 'kg' snapshot when the page was looked at, and answered cache figures that were empty."""
    from routers import knowledge

    for name in ("KnowledgeQueryLog", "KnowledgeEntity", "KnowledgeRelation"):
        monkeypatch.setattr(knowledge, name, getattr(api.models, name))
    counted = SimpleNamespace(query_type="search", count=42, avg_results=2.0, source="api", bucket=NOW, type="skill")
    request = _Recorder(("GROUP BY", [counted]))

    answer = _http(knowledge.router, request).get("/knowledge-graph/cache-analytics?hours=24").json()

    assert request.writes == [] and api.record.writes == []
    assert not any("cache_metric_snapshots" in sql for sql, _ in request.sent)
    assert list(answer) == ["period_hours", "total_queries", "entity_count", "relation_count", "query_volume",
                            "query_timeline", "query_sources", "entity_types", "recent_queries"]
    assert answer["total_queries"] == 42 and answer["query_sources"] == [{"source": "api", "count": 42}]
    source = (Path(knowledge.__file__)).read_text()
    assert "CacheMetricSnapshot" not in source and "estimated_cache" not in source


# ── GET /goals/board ─────────────────────────────────────────────────────────

BOARD_COLUMNS = ["backlog", "todo", "doing", "on_hold", "done"]


def test_board_read_sends_two_selects_and_no_write(api):
    Goal = api.models.Goal
    goal = Goal(id=uuid.uuid4(), goal_id="goal-1", title="a goal", status="completed", priority=1, progress=100,
                created_at=NOW, updated_at=NOW, completed_at=None, sprint="sprint-7", board_column="doing", position=0)
    request = _Recorder(("SELECT aria_data.goals.sprint FROM", ["sprint-7"]), ("CASE WHEN", [(goal, "done")]))

    board = _http(api.goals.router, request).get("/goals/board").json()

    assert request.writes == [] and api.record.sent == []
    assert [sql.split(" ", 1)[0] for sql, _ in request.sent] == ["SELECT", "SELECT"]
    assert list(board) == ["sprint", "columns", "counts", "total"] and list(board["columns"]) == BOARD_COLUMNS
    (shown,) = board["columns"]["done"]
    assert set(shown) == _columns(Goal) and shown["board_column"] == "done" and shown["completed_at"] is not None
    assert (board["sprint"], board["counts"]["done"], board["total"]) == ("sprint-7", 1, 1)
    assert (goal.board_column, goal.completed_at) == ("doing", None)  # the row of the request is not touched


async def _board_before_s181a(db, Goal, sprint):
    """GET /goals/board as it was before S-181a, kept here as the reference: it writes, then reads."""
    latest = await db.execute(select(Goal.sprint).where(Goal.sprint != "backlog").order_by(Goal.created_at.desc()).limit(1))
    sprint = latest.scalar() or "sprint-1"
    updated = 0
    for status_val, col_val in {"completed": "done", "paused": "on_hold", "on_hold": "on_hold", "cancelled": "done"}.items():
        updated += (await db.execute(
            update(Goal).where(Goal.status == status_val, Goal.board_column != col_val).values(board_column=col_val)
        )).rowcount
    updated += (await db.execute(
        update(Goal).where(Goal.status.in_(["completed", "cancelled"]), Goal.completed_at.is_(None))
        .values(completed_at=func.now())
    )).rowcount
    archive_cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    updated += (await db.execute(
        update(Goal).where(
            Goal.status.in_(["completed", "cancelled"]), Goal.completed_at.isnot(None),
            Goal.completed_at < archive_cutoff, Goal.board_column != "archived",
        ).values(board_column="archived")
    )).rowcount
    await db.commit()
    stmt = select(Goal).where(
        or_(Goal.sprint.in_([sprint, "backlog"]), Goal.sprint.is_(None)), Goal.board_column != "archived",
    ).order_by(Goal.position.asc(), Goal.priority.asc())
    columns = {name: [] for name in BOARD_COLUMNS}
    for g in (await db.execute(stmt)).scalars().all():
        col = g.board_column or "backlog"
        if col in columns:
            columns[col].append(g.to_dict())
    board = {"sprint": sprint, "columns": columns, "counts": {k: len(v) for k, v in columns.items()},
             "total": sum(len(v) for v in columns.values())}
    return board, updated


class _Async:
    """An AsyncSession's face on a synchronous session, for a table held in SQLite."""

    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        self.session.rollback()
        return False

    async def execute(self, statement):
        return self.session.execute(statement)

    async def commit(self):
        self.session.commit()


def _goals_table(Goal):
    """A SQLite database holding every combination the board has rules for, and one session on it."""
    table = Goal.__table__.to_metadata(MetaData(), schema=None)
    table.c.tags.type, table.c.id.type = JSON(), String(32)  # SQLite would read some hex ids as numbers
    for column in table.columns:
        column.server_default = None
    engine = create_engine("sqlite://").execution_options(schema_translate_map={"aria_data": None})
    table.create(engine)
    session, number = Session(engine, expire_on_commit=False), 0
    for status in ("pending", "active", "in_progress", "completed", "cancelled", "paused", "on_hold"):
        for column in (None, "", "backlog", "todo", "doing", "on_hold", "done", "archived", "elsewhere"):
            for completed in (None, NOW - timedelta(hours=1), NOW - timedelta(hours=30)):
                for sprint in ("sprint-7", "backlog", None, "sprint-6"):
                    number += 1
                    session.add(Goal(
                        id=uuid.UUID(int=number), goal_id=f"goal-{number}", title=f"goal {number}", status=status, priority=number % 5 + 1,
                        progress=0, created_at=NOW - timedelta(minutes=number if sprint != "sprint-7" else 0),
                        updated_at=NOW, completed_at=completed, sprint=sprint, board_column=column, position=number,
                    ))
    session.commit()
    return session


def _stored(session, Goal):
    session.expire_all()
    return {g.goal_id: (g.status, g.board_column, g.completed_at) for g in session.execute(select(Goal)).scalars()}


@pytest.mark.asyncio
async def test_board_is_the_board_the_writing_route_showed_and_settling_stores_what_it_stored(api, monkeypatch):
    Goal = api.models.Goal
    before, after = _goals_table(Goal), _goals_table(Goal)  # the same 756 goals, twice
    untouched = _stored(after, Goal)

    reference, written = await _board_before_s181a(_Async(before), Goal, "current")
    board = await api.goals.goal_board(sprint="current", db=_Async(after))

    assert _stored(after, Goal) == untouched and not after.dirty and not after.new  # the read wrote nothing
    assert written > 0 and reference["total"] > 100  # the old route did write, and the board is not empty
    # The same board: sprint, counts, the goals of each column in the same order, and every field of
    # every goal. completed_at is compared apart where the old route had just set it.
    backfilled = {key for key, (status, _, completed) in untouched.items()
                  if status in ("completed", "cancelled") and completed is None}

    def comparable(answer):
        shown = {name: [{**g, "completed_at": bool(g["completed_at"]) if g["goal_id"] in backfilled else g["completed_at"]}
                        for g in goals] for name, goals in answer["columns"].items()}
        return {**answer, "columns": shown}

    assert comparable(board) == comparable(reference)
    assert all(g["completed_at"] for goals in board["columns"].values() for g in goals if g["goal_id"] in backfilled)

    # The explicit path: what the old read stored is stored by settle_goal_board(), each row once.
    import db.session

    monkeypatch.setattr(db.session, "AsyncSessionLocal", lambda: _Async(after))
    changed = await api.goals.settle_goal_board()

    def state(stored):  # completed_at: set or not (the two runs backfill at different instants)
        return {key: (status, column, completed is not None) for key, (status, column, completed) in stored.items()}

    assert changed > 0 and state(_stored(after, Goal)) == state(_stored(before, Goal))
    assert await api.goals.settle_goal_board() == 0  # nothing left to settle: no row is rewritten
    _, rewritten = await _board_before_s181a(_Async(before), Goal, "current")
    assert rewritten > 0  # the old read rewrote archived goals on every call: the 242,142 updates
    assert (await api.goals.goal_board(sprint="current", db=_Async(after)))["counts"] == board["counts"]


@pytest.mark.asyncio
async def test_board_is_settled_on_a_period_by_the_api_and_a_failed_run_is_only_logged(api, monkeypatch, caplog):
    import asyncio
    from pathlib import Path

    import config

    events, real_settle = [], api.goals.settle_goal_board

    async def sleep(seconds):
        events.append(f"sleep {seconds}")
        if len(events) == 3:
            raise asyncio.CancelledError  # the API stops

    async def settle():
        events.append("settle")

    monkeypatch.setattr(api.goals.asyncio, "sleep", sleep)
    monkeypatch.setattr(api.goals, "settle_goal_board", settle)
    await api.goals.goal_board_settle_loop(interval_seconds=300)
    await api.goals.goal_board_settle_loop(interval_seconds=0)  # switched off

    assert events == ["sleep 300", "settle", "sleep 300"] and config.GOAL_BOARD_SETTLE_INTERVAL_SECONDS == 300
    main = (Path(__file__).resolve().parents[2] / "src" / "api" / "main.py").read_text()
    assert "board_settle_task = asyncio.create_task(goal_board_settle_loop())" in main

    class _Broken:
        async def __aenter__(self):
            raise RuntimeError("database is away")

        async def __aexit__(self, *exc):
            return False

    import db.session

    monkeypatch.setattr(db.session, "AsyncSessionLocal", _Broken)  # the real settle, on a database that is away
    with caplog.at_level("WARNING", logger=api.goals.logger.name):
        assert await real_settle() == 0
    assert "Goal board not settled: RuntimeError" in caplog.text


def test_no_goal_write_route_changed_and_the_board_route_takes_no_write_helper(api):
    import inspect

    board = inspect.getsource(api.goals.goal_board)
    assert "update(" not in board and "commit" not in board and "settle_goal_board()" in board.split('"""')[1]
    for write in (api.goals.create_goal, api.goals.update_goal, api.goals.move_goal):
        assert "settle" not in inspect.getsource(write)
