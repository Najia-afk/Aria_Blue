"""Offline API memory contracts; database and embedding transport are mocked."""
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from aria_engine import embeddings
from aria_engine.memory_cache import MemoryCacheManager
from aria_models.loader import get_embedding_dimensions, get_embedding_space
from routers import memories


@pytest.fixture(autouse=True)
def embedding_state(monkeypatch):
    """Every test starts with the breaker closed and the model warm; a test that needs another state sets it."""
    monkeypatch.setattr(embeddings, "_breaker_until", 0.0)
    monkeypatch.setattr(embeddings, "_last_vector_at", time.monotonic())
    monkeypatch.setattr(embeddings, "_cold_start_spent", False)


def _timeout_of(call) -> float:
    return call.kwargs["timeout"].read


def _answer_with(vector):
    response = MagicMock()
    response.json.return_value = {"data": [{"embedding": vector}]}
    return response


def repair_session(rows):
    selection = MagicMock()
    selection.scalars.return_value.all.return_value = rows
    updated = SimpleNamespace(rowcount=1)
    database = SimpleNamespace(execute=AsyncMock(side_effect=[selection, updated]), commit=AsyncMock(), rollback=AsyncMock())
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=database)
    context.__aexit__ = AsyncMock(return_value=False)
    return database, lambda: context


@pytest.mark.asyncio
async def test_zero_vector_repair_defaults_to_nonwriting_inventory(monkeypatch):
    from aria_engine import memory_file_ingest as ingest

    row = SimpleNamespace(id="controlled-memory", content="Original durable observation", source="seed_thoughts", category="general", metadata_json={"original_id": "event-one"}, embedding=[0.0] * 768)
    database, factory = repair_session([row])
    embedding = AsyncMock()
    monkeypatch.setattr(ingest, "_generate_embedding_batch", embedding)
    stats = await ingest.repair_zero_embeddings(factory, limit=1)
    assert stats["dry_run"] and stats["candidates"] == 1
    assert stats["repaired"] == 0
    embedding.assert_not_awaited()
    database.commit.assert_not_awaited()
    assert database.execute.await_count == 1


@pytest.mark.asyncio
async def test_zero_vector_repair_requires_audit_and_preserves_content(monkeypatch, tmp_path):
    import json
    from aria_engine import memory_file_ingest as ingest

    row = SimpleNamespace(id="controlled-memory", content="Original durable observation", source="seed_thoughts", category="general", metadata_json={"original_id": "event-one"}, embedding=[0.0] * 768)
    database, factory = repair_session([row])
    monkeypatch.setattr(ingest, "_generate_embedding_batch", AsyncMock(return_value=[1.0] + [0.0] * 767))
    with pytest.raises(ValueError, match="audit"):
        await ingest.repair_zero_embeddings(factory, limit=1, dry_run=False)
    audit = tmp_path / "repair.jsonl"
    stats = await ingest.repair_zero_embeddings(factory, limit=1, dry_run=False, audit_path=audit)
    assert stats["repaired"] == 1 and stats["errors"] == 0
    saved = json.loads(audit.read_text().splitlines()[0])
    assert saved["id"] == row.id
    assert saved["embedding"] == [0.0] * 768
    assert saved["metadata"] == row.metadata_json
    assert row.content == "Original durable observation"
    assert audit.stat().st_mode & 0o077 == 0
    database.commit.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("vector", [[0.0] * 768, [1.0] * 4, [float("nan")] * 768])
async def test_zero_vector_repair_rejects_invalid_embeddings(monkeypatch, tmp_path, vector):
    from aria_engine import memory_file_ingest as ingest

    row = SimpleNamespace(id="controlled-memory", content="Original durable observation", source="seed_thoughts", category="general", metadata_json={}, embedding=[0.0] * 768)
    database, factory = repair_session([row])
    monkeypatch.setattr(ingest, "_generate_embedding_batch", AsyncMock(return_value=vector))
    stats = await ingest.repair_zero_embeddings(factory, limit=1, dry_run=False, audit_path=tmp_path / "repair.jsonl")
    assert stats["repaired"] == 0 and stats["errors"] == 1
    database.commit.assert_not_awaited()
    assert database.execute.await_count == 1


@pytest.mark.asyncio
async def test_zero_vector_repair_skips_concurrently_changed_rows(monkeypatch, tmp_path):
    from aria_engine import memory_file_ingest as ingest

    row = SimpleNamespace(id="controlled-memory", content="Original observation", source="seed_thoughts", category="general", metadata_json={}, embedding=[0.0] * 768)
    database, factory = repair_session([row])
    selection = MagicMock()
    selection.scalars.return_value.all.return_value = [row]
    database.execute.side_effect = [selection, SimpleNamespace(rowcount=0)]
    monkeypatch.setattr(ingest, "_generate_embedding_batch", AsyncMock(return_value=[1.0] + [0.0] * 767))
    stats = await ingest.repair_zero_embeddings(factory, limit=1, dry_run=False, audit_path=tmp_path / "repair.jsonl")
    assert stats["repaired"] == 0 and stats["skipped"] == 1
    database.commit.assert_not_awaited()
    database.rollback.assert_awaited_once()


def _souvenir_tree(root, files, held="held_folders:\n  aria_v3_181226: [SOUVENIR_181226.md]\n"):
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    (root / "ingest_include.yaml").write_text(held, encoding="utf-8")


def _ingest_session(stored):
    selection = MagicMock()
    selection.all.return_value = stored
    database = SimpleNamespace(execute=AsyncMock(side_effect=[selection] + [MagicMock()] * 20), add=MagicMock(), commit=AsyncMock())
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=database)
    context.__aexit__ = AsyncMock(return_value=False)
    return database, lambda: context


def _statement_kinds(database):
    return [str(call.args[0]).split()[0] for call in database.execute.await_args_list]


def test_a_long_souvenir_is_chunked_whole_and_a_fitting_one_stays_as_it_was():
    from aria_engine import memory_file_ingest as ingest

    fitting = "# Note\n\nfits one row"
    assert ingest._chunks(fitting) == [fitting] and ingest._chunk_contents("aria_souvenirs/note.md", [fitting]) == [fitting]
    text = "# Title\n\nintro\n\n## Table\n\n" + "| a row of a long table |\n" * 400 + "\n## End\n\n```\n# not a heading\n```\nlast words"
    chunks = ingest._chunks(text)
    assert len(text) > ingest.MAX_CHARS and len(chunks) > 1
    assert all(len(chunk) <= ingest.MAX_CHARS - ingest.ANCHOR_CHARS for chunk in chunks)
    assert " ".join(chunks).split() == text.split()  # nothing is cut off
    assert chunks[-1].endswith("last words") and "# not a heading" in chunks[-1]


def test_souvenir_importance_stays_above_the_recall_floor_and_the_shipped_list_holds_the_folder():
    import re
    from datetime import date
    from pathlib import Path
    from aria_engine import memory_file_ingest as ingest

    cognition = (Path(ingest.__file__).resolve().parents[1] / "aria_mind" / "cognition.py").read_text(encoding="utf-8")
    recall_floors = [float(value) for value in re.findall(r"min_importance=([0-9.]+)", cognition)]
    assert recall_floors and max(recall_floors) < ingest.SNAPSHOT_IMPORTANCE_FLOOR
    assert ingest._importance_for("aria_v3_250926", today=date(2030, 1, 1)) == ingest.SNAPSHOT_IMPORTANCE_FLOOR

    held = ingest._held_folders()
    assert held["aria_v3_181226"] <= {"SOUVENIR_181226.md", "INDEX.md"}  # held whole, or to its two final files
    eligible = lambda *parts: ingest._eligible(parts, held)
    for final in ("SOUVENIR_181226.md", "INDEX.md"):  # eligible exactly when the list names it
        assert eligible("aria_v3_181226", final) == (final in held["aria_v3_181226"])
    assert not eligible("aria_v3_181226", "REVIEW-4-privacy-multiuser.md") and not eligible("aria_v3_181226", "docs", "INDEX.md")
    assert eligible("aria_v3_131226", "SOUVENIR_131226.md") and eligible("letter_to_past_aria.md")


@pytest.mark.asyncio
async def test_souvenir_ingest_stores_whole_files_in_chunks_and_never_a_held_file(monkeypatch, tmp_path):
    """S-159: the chunks of a changed file replace its stored rows and the surplus is deleted; a held file is not embedded."""
    from aria_engine import memory_file_ingest as ingest

    root = tmp_path / "aria_souvenirs"
    long_text = "".join(f"## Part {number}\n\n" + f"line {number}\n" * 500 for number in (1, 2)).strip()
    _souvenir_tree(root, {
        "aria_v3_181226/SOUVENIR_181226.md": "# Souvenir\n\nkept",
        "aria_v3_181226/REVIEW-4.md": "# Review\n\nprivate notes",
        "letter.md": "a letter",
        "long.md": long_text,
        "short_now.md": "now short",
    })
    monkeypatch.setattr(ingest, "SOUVENIRS_ROOT", root)

    def row(name, path, **metadata):
        return SimpleNamespace(id=name, importance=0.2, metadata_json={"file_path": f"aria_souvenirs/{path}", **metadata})

    database, factory = _ingest_session([
        row("letter", "letter.md", content_hash=ingest._content_hash("a letter"),
            embedding_space=get_embedding_space()),  # unchanged in the current space
        row("long", "long.md", content_hash="the hash of its first 6,000 characters"),  # written before S-159, was cut
        *(row(f"short-{index}", "short_now.md", file_hash="an older version", chunk_index=index) for index in range(3)),
    ])
    embedding = AsyncMock(return_value=[0.1] * get_embedding_dimensions())
    monkeypatch.setattr(ingest, "_generate_embedding_batch", embedding)

    stats = await ingest.ingest_markdown_memories(factory)

    assert stats == {"scanned": 5, "held": 1, "skipped": 1, "reweighted": 1, "inserted": 1, "updated": 2,
                     "chunks": 4, "removed": 2, "held_rows": 0, "remaining": 0, "errors": 0}
    embedded = [call.args[0] for call in embedding.await_args_list[1:]]  # the first call is the probe
    assert len(embedded) == 4 and not any("private notes" in text or text == "a letter" for text in embedded)
    assert len(long_text) > ingest.MAX_CHARS and all(len(text) <= ingest.MAX_CHARS for text in embedded)
    assert _statement_kinds(database) == ["SELECT", "UPDATE", "UPDATE", "UPDATE", "DELETE"]
    added = [call.args[0] for call in database.add.call_args_list]
    assert [(memory.metadata_json["file_path"], memory.metadata_json["chunk_index"], memory.metadata_json["chunk_count"])
            for memory in added] == [("aria_souvenirs/aria_v3_181226/SOUVENIR_181226.md", 0, 1), ("aria_souvenirs/long.md", 1, 2)]
    assert added[1].content.startswith("[aria_souvenirs/long.md — part 2 of 2]\n## Part 2")
    assert added[1].importance == ingest.STANDALONE_IMPORTANCE and added[0].importance >= ingest.SNAPSHOT_IMPORTANCE_FLOOR


@pytest.mark.asyncio
async def test_souvenir_ingest_is_bounded_runs_once_at_a_time_and_stops_without_its_include_list(monkeypatch, tmp_path):
    from aria_engine import memory_file_ingest as ingest

    root = tmp_path / "aria_souvenirs"
    _souvenir_tree(root, {"a.md": "one", "b.md": "two", "c.md": "three", "aria_v3_181226/held.md": "held"})
    monkeypatch.setattr(ingest, "SOUVENIRS_ROOT", root)
    embedding = AsyncMock(return_value=[0.1] * get_embedding_dimensions())
    monkeypatch.setattr(ingest, "_generate_embedding_batch", embedding)
    held_row = SimpleNamespace(id="old", importance=0.5, metadata_json={"file_path": "aria_souvenirs/aria_v3_181226/held.md"})

    database, factory = _ingest_session([held_row])
    stats = await ingest.ingest_markdown_memories(factory, max_files=1)
    assert (stats["inserted"], stats["remaining"], stats["held"], stats["held_rows"]) == (1, 2, 1, 1)
    assert _statement_kinds(database) == ["SELECT"]  # the row of a held file is reported, not deleted

    async with ingest._ingest_running:
        assert await ingest.ingest_markdown_memories(factory) == {"already_running": True}

    (root / "ingest_include.yaml").unlink()
    embedding.reset_mock()
    database, factory = _ingest_session([])
    stats = await ingest.ingest_markdown_memories(factory)
    assert stats["error"].startswith("include list not readable") and stats["inserted"] == 0
    embedding.assert_not_awaited()
    database.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_file_whose_rows_cannot_be_written_waits_for_the_next_run_and_the_next_file_is_taken(monkeypatch, tmp_path):
    from aria_engine import memory_file_ingest as ingest

    root = tmp_path / "aria_souvenirs"
    _souvenir_tree(root, {"a.md": "one", "b.md": "two"})
    monkeypatch.setattr(ingest, "SOUVENIRS_ROOT", root)
    monkeypatch.setattr(ingest, "_generate_embedding_batch", AsyncMock(return_value=[0.1] * get_embedding_dimensions()))
    database, factory = _ingest_session([])
    database.commit = AsyncMock(side_effect=[RuntimeError("connection lost"), None])
    database.rollback = AsyncMock()
    stats = await ingest.ingest_markdown_memories(factory)
    assert (stats["errors"], stats["inserted"], stats["chunks"]) == (1, 1, 1)
    database.rollback.assert_awaited_once()


def test_a_job_thought_holds_the_answer_in_whole_lines_and_a_tool_call_leaves_none():
    from aria_engine.seed_text import THOUGHT_ANSWER_CHARS, thought_text

    rows = "".join(f"| step {number} | done, evidence in path_{number}.md |\n" for number in range(60))
    thought = thought_text("work_cycle", "## Work Cycle Complete\n\n" + rows)
    assert thought.startswith("[work_cycle] ## Work Cycle Complete") and len(thought) > 1000  # S-163: it was cut at 500
    assert len(thought) <= THOUGHT_ANSWER_CHARS + len("[work_cycle] ") and thought.endswith(".md |")  # a whole row
    assert thought_text("work_cycle", '<tool_call>{"name": "api_client__get_goals"}</tool_call> and nothing else') is None
    assert thought_text("work_cycle", "ok") is None
    said = "A short answer that says what was done today."
    assert thought_text("daily_reflection", said) == f"[daily_reflection] {said}"


def test_an_activity_is_remembered_by_its_outcome_and_a_bare_label_is_not():
    from aria_engine.seed_text import activity_record

    assert activity_record("unified_search.search", "unified_search", {"method": "search", "duration_ms": 12}) is None
    assert activity_record("cron_execution", None, {"job": "memory_bridge", "estimated_tokens": 50}) is None
    assert activity_record("tool_call", "api_client", {"result_preview": "<tool_call>{}</tool_call>"}) is None
    previews = {"result_preview": "3 goals", "args_preview": '{"limit": 3}', "tool": "get_goals"}
    # An activity with previews only reads as it was stored before S-163: it is not stored a second time.
    assert activity_record("tool_call", "api_client", previews) == 'Action: tool_call | Skill: api_client | 3 goals | Args: {"limit": 3}'
    outcome = {
        "goal_id": "g-1", "goal_title": "Publish the weekly digest", "criterion": "the digest is saved as an artifact",
        "evidence": "write_artifact returned research/digest_w51.md", "status": "success", "progress_after": 60,
    }
    assert activity_record("goal_work", None, outcome) == (
        "Action: goal_work | goal_id: g-1 | goal_title: Publish the weekly digest"
        " | criterion: the digest is saved as an artifact"
        " | evidence: write_artifact returned research/digest_w51.md | status: success")


@pytest.mark.asyncio
async def test_seeding_stores_outcomes_and_counts_what_it_does_not_store(monkeypatch):
    from routers import analysis

    def thought(name, content):
        return SimpleNamespace(id=name, content=content, category="work_cycle", created_at=None)

    def activity(name, action, skill, details):
        return SimpleNamespace(id=name, action=action, skill=skill, details=details, success=True, created_at=None)

    result = MagicMock()
    result.scalars.return_value.all.side_effect = [
        [thought("t-1", '[work_cycle] <tool_call>{"name": "x"}</tool_call>'),
         thought("t-2", "[work_cycle] The digest was saved as research/digest_w51.md")],
        [activity("a-1", "unified_search.search", "unified_search", {"method": "search", "duration_ms": 12}),
         activity("a-2", "goal_work", None, {"goal_title": "Publish the weekly digest", "evidence": "research/digest_w51.md was written"})],
        [],
    ]
    result.scalar_one_or_none.return_value = None
    database = SimpleNamespace(execute=AsyncMock(return_value=result), add=MagicMock(), commit=AsyncMock())
    monkeypatch.setattr(analysis, "_generate_embedding", AsyncMock(return_value=[0.1] * get_embedding_dimensions()))
    monkeypatch.setattr("aria_engine.memory_v2.active", AsyncMock(return_value=False))

    answer = await analysis.seed_semantic_memories(limit=5, skip_existing=True, db=database)

    assert [call.args[0].content for call in database.add.call_args_list] == [
        "[work_cycle] The digest was saved as research/digest_w51.md",
        "Action: goal_work | goal_title: Publish the weekly digest | evidence: research/digest_w51.md was written",
    ]
    assert (answer["seeded"], answer["skipped"]) == (2, 2)
    assert answer["not_stored"] == {"already_stored": 0, "no_payload": 1, "tool_call_text": 1, "empty_or_too_short": 0}


def test_memory_library_aliases_reuse_read_only_handlers():
    from routers import admin

    routes = {route.path: route for route in admin.files_router.routes}
    assert routes["/files/memories"].endpoint is routes["/admin/files/memories"].endpoint
    assert routes["/files/memories/{path:path}"].endpoint is routes["/admin/files/memories/{path:path}"].endpoint
    assert routes["/files/memories"].methods == {"GET"}


def test_validated_engine_config_accepts_deployed_driver_without_leaking_secrets():
    from aria_engine.config import EngineConfig, HAS_PYDANTIC

    if not HAS_PYDANTIC:
        pytest.skip("pydantic-settings is required by the API image")
    database_url = "postgresql+psycopg://isolated:isolated@127.0.0.1:1/isolated"
    assert EngineConfig(DATABASE_URL=database_url).database_url == database_url
    with pytest.raises(ValueError) as error:
        EngineConfig(DATABASE_URL="unsupported://user:sensitive-password@localhost/database")
    assert "sensitive-password" not in str(error.value)


@pytest.mark.asyncio
async def test_embedding_outage_does_not_return_or_cache_a_substitute(monkeypatch):
    cache = MemoryCacheManager()
    monkeypatch.setattr("aria_engine.memory_cache.get_memory_cache", lambda: cache)
    transport = AsyncMock(side_effect=httpx.ConnectError("controlled outage"))
    with patch.object(httpx.AsyncClient, "post", transport):
        with pytest.raises(RuntimeError, match="embedding"):
            await memories.generate_embedding("a durable decision")
    assert cache.get_embedding("a durable decision") is None


@pytest.mark.asyncio
async def test_embedding_cooldown_is_explicit_and_does_not_call_transport(monkeypatch):
    monkeypatch.setattr("aria_engine.memory_cache.get_memory_cache", MemoryCacheManager)
    monkeypatch.setattr(embeddings, "_breaker_until", time.monotonic() + 60)
    with patch.object(httpx.AsyncClient, "post", AsyncMock()) as transport:
        with pytest.raises(RuntimeError, match="embedding"):
            await memories.generate_embedding("a durable decision")
    transport.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("vector", [[0.0] * 768, [1.0] * 4, [float("nan")] * 768])
async def test_invalid_remote_embedding_is_not_persistable(monkeypatch, vector):
    monkeypatch.setattr("aria_engine.memory_cache.get_memory_cache", MemoryCacheManager)
    response = MagicMock()
    response.json.return_value = {"data": [{"embedding": vector}]}
    with patch.object(httpx.AsyncClient, "post", AsyncMock(return_value=response)):
        with pytest.raises(RuntimeError, match="embedding"):
            await memories.generate_embedding("a durable decision")


@pytest.mark.asyncio
async def test_search_decay_uses_previous_access_time(monkeypatch):
    """S-181a: a search writes the access only when the caller passes touch_access=true, after the answer."""
    from fastapi import BackgroundTasks
    from aria_models import workspace

    statement = MagicMock()
    statement.where.return_value = statement
    statement.order_by.return_value = statement
    statement.limit.return_value = statement
    monkeypatch.setattr(memories, "SemanticMemory", MagicMock())
    monkeypatch.setattr(memories, "select", MagicMock(return_value=statement))
    monkeypatch.setattr(memories.memory_scope, "filtered", lambda statement, _model, _reader: statement)
    monkeypatch.setattr(memories.memory_scope, "withheld", AsyncMock(return_value=[]))

    old = datetime.now(timezone.utc) - timedelta(days=90)
    memory = SimpleNamespace(id="memory-one", accessed_at=old, access_count=0, created_at=old, importance=0.8, metadata_json={}, to_dict=lambda: {"importance": 0.8, "access_count": 0})
    result = MagicMock()
    result.all.return_value = [(memory, 0.1)]
    database = SimpleNamespace(execute=AsyncMock(return_value=result), commit=AsyncMock())
    monkeypatch.setattr(memories, "generate_embedding", AsyncMock(return_value=[0.1] * 768))
    written = []

    async def record(ids, when):
        written.append(ids)

    monkeypatch.setattr(memories, "_record_semantic_access", record)
    search = dict(query="a decision", limit=5, category=None, source=None, origin=None, min_importance=0, db=database)
    settings = workspace.value("semantic_weighting")
    decay = max(settings["minimum_decay"], settings["daily_decay"] ** 90)
    decayed = round(0.8 * decay, 4)

    tasks = BackgroundTasks()
    silent = (await memories.search_memories(**search, touch_access=False, background_tasks=tasks))["memories"][0]
    assert (silent["effective_importance"], silent["access_count"]) == (decayed, 0)
    assert tasks.tasks == []

    counted = (await memories.search_memories(**search, touch_access=True, background_tasks=tasks))["memories"][0]
    # The decay is computed from the access before this one; the answer shows this access as recorded.
    assert (counted["effective_importance"], counted["access_count"]) == (decayed, 1)
    assert written == [] and (memory.access_count, memory.accessed_at) == (0, old)
    await tasks()
    assert written == [["memory-one"]]
    database.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["pca", "tsne"])
async def test_projection_methods_return_finite_points(method):
    import math

    rows = [SimpleNamespace(id=str(index), embedding=[float(index + offset) for offset in range(8)], summary=f"item {index}", content="evidence", category="decision", importance=0.7, source="controlled", access_count=0, created_at=datetime.now(timezone.utc)) for index in range(12)]
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows
    database = SimpleNamespace(execute=AsyncMock(return_value=result))
    response = await memories.get_embedding_projection(limit=12, method=method, category=None, min_importance=0, dims=2, z_axis="pca", db=database)
    assert response["method"] == method
    assert len(response["points"]) == 12
    assert all(math.isfinite(point[coordinate]) for point in response["points"] for coordinate in ("x", "y"))
    assert response["sampling"] == "category_stratified"
    assert "unverified" in response["embedding_warning"]
    assert "row_number() OVER" in str(database.execute.await_args.args[0])


@pytest.mark.asyncio
@pytest.mark.parametrize(("spaces", "warning"), [
    (["space-a"] * 3, None),
    (["space-a", "space-a", "space-b"], "different"),
    (["space-a", "space-a", None], "unverified"),
])
async def test_projection_reports_when_embedding_spaces_may_not_be_comparable(spaces, warning):
    rows = [SimpleNamespace(
        id=str(index), embedding=[float(index + offset) for offset in range(8)],
        metadata_json={"embedding_space": space} if space else {},
        summary=f"item {index}", content="evidence", category="decision", importance=0.7,
        source="controlled", access_count=0, created_at=datetime.now(timezone.utc),
    ) for index, space in enumerate(spaces)]
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows
    database = SimpleNamespace(execute=AsyncMock(return_value=result))
    response = await memories.get_embedding_projection(
        limit=10, method="pca", category=None, min_importance=0, dims=2, z_axis="pca", db=database,
    )
    if warning is None:
        assert response["embedding_warning"] is None
    else:
        assert warning in response["embedding_warning"]


@pytest.mark.asyncio
async def test_delete_of_a_missing_key_answers_404_and_writes_nothing(monkeypatch):
    from fastapi import HTTPException

    statement = MagicMock()
    statement.where.return_value = statement
    statement.with_for_update.return_value = statement
    monkeypatch.setattr(memories, "Memory", MagicMock())
    monkeypatch.setattr(memories, "select", MagicMock(return_value=statement))
    monkeypatch.setattr(memories, "delete", MagicMock(return_value=statement))
    monkeypatch.setattr(memories.memory_scope, "is_withheld", lambda *_args: False)

    missing = SimpleNamespace(scalar_one_or_none=lambda: None)
    database = SimpleNamespace(execute=AsyncMock(return_value=missing), commit=AsyncMock())
    with pytest.raises(HTTPException) as refused:
        await memories.delete_memory("no-such-key", db=database)
    assert (refused.value.status_code, refused.value.detail) == (404, "No memory has this key")
    database.commit.assert_not_called()

    row = SimpleNamespace(id="row-id")
    database.execute.side_effect = [
        SimpleNamespace(scalar_one_or_none=lambda: row),
        SimpleNamespace(rowcount=1),
    ]
    assert await memories.delete_memory("a-key", db=database) == {"deleted": True, "key": "a-key"}
    database.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_delete_tool_says_that_nothing_was_deleted():
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    client = AriaAPIClient(SkillConfig(name="api_client"))
    missing = httpx.HTTPStatusError(
        "404", request=httpx.Request("DELETE", "http://api/memories/no-such-key"),
        response=httpx.Response(404, json={"detail": "No memory has this key"}),
    )
    client._request_with_retry = AsyncMock(side_effect=missing)
    answer = await client.delete_memory("no-such-key")
    assert not answer.success
    assert answer.error == "Nothing was deleted: the API answered HTTP 404: No memory has this key"


@pytest.mark.asyncio
async def test_first_embedding_after_idle_waits_and_its_timeout_leaves_the_breaker_closed(monkeypatch):
    monkeypatch.setattr("aria_engine.memory_cache.get_memory_cache", MemoryCacheManager)
    monkeypatch.setattr(embeddings, "_last_vector_at", time.monotonic() - embeddings.EMBED_IDLE_SECONDS - 1)
    transport = AsyncMock(side_effect=httpx.ReadTimeout("the model is loading"))
    with patch.object(httpx.AsyncClient, "post", transport):
        with pytest.raises(embeddings.EmbeddingError, match="did not answer in time"):
            await memories.generate_embedding("a question after a quiet hour")
        assert _timeout_of(transport.call_args) == embeddings.EMBED_COLD_START_TIMEOUT_SECONDS
        assert embeddings._breaker_until == 0.0
        # The wait is given once: the next call is a normal one, and its failure opens the breaker.
        with pytest.raises(embeddings.EmbeddingError):
            await memories.generate_embedding("a question after a quiet hour")
        assert _timeout_of(transport.call_args) == embeddings.EMBED_REMOTE_TIMEOUT_SECONDS
        assert embeddings._breaker_until > time.monotonic()
        with pytest.raises(embeddings.EmbeddingError, match="temporarily unavailable"):
            await memories.generate_embedding("a question after a quiet hour")
    assert transport.await_count == 2
    # When the breaker has closed, the wait is given again.
    monkeypatch.setattr(embeddings, "_breaker_until", 0.0)
    assert embeddings.is_cold()


@pytest.mark.asyncio
async def test_a_returned_vector_makes_the_next_call_a_warm_one(monkeypatch):
    monkeypatch.setattr("aria_engine.memory_cache.get_memory_cache", MemoryCacheManager)
    monkeypatch.setattr(embeddings, "_last_vector_at", float("-inf"))
    vector = [0.1] * get_embedding_dimensions()
    with patch.object(httpx.AsyncClient, "post", AsyncMock(return_value=_answer_with(vector))) as transport:
        assert await memories.generate_embedding("the first question after a start") == vector
        assert await memories.generate_embedding("the second question") == vector
    assert [_timeout_of(call) for call in transport.call_args_list] == [
        embeddings.EMBED_COLD_START_TIMEOUT_SECONDS, embeddings.EMBED_REMOTE_TIMEOUT_SECONDS,
    ]


@pytest.mark.asyncio
async def test_bulk_embedding_retries_and_stays_out_of_the_breaker(monkeypatch):
    monkeypatch.setattr("aria_engine.memory_cache.get_memory_cache", MemoryCacheManager)
    monkeypatch.setattr(embeddings, "EMBED_RETRY_BACKOFF_SECONDS", 0)
    monkeypatch.setattr(embeddings, "_breaker_until", time.monotonic() + 60)
    vector = [0.1] * get_embedding_dimensions()
    slow_then_there = AsyncMock(side_effect=[httpx.ReadTimeout("slow"), _answer_with(vector)])
    with patch.object(httpx.AsyncClient, "post", slow_then_there):
        assert await embeddings.embed_text("a souvenir file", timeout=30.0, retries=2) == vector
    assert slow_then_there.await_count == 2 and _timeout_of(slow_then_there.call_args) == 30.0
    assert embeddings._breaker_until == 0.0  # a vector came back: the service works
    with patch.object(httpx.AsyncClient, "post", AsyncMock(side_effect=httpx.ConnectError("down"))):
        with pytest.raises(embeddings.EmbeddingError, match="could not be reached"):
            await embeddings.embed_text("another file", timeout=30.0)
    assert embeddings._breaker_until == 0.0


@pytest.mark.asyncio
async def test_sentiment_is_stored_for_search_with_a_real_vector_or_not_at_all(monkeypatch):
    from routers import sentiment

    failure = embeddings.EmbeddingError("embedding failed and nothing was put in its place: controlled")
    monkeypatch.setattr(sentiment, "_generate_embedding", AsyncMock(side_effect=failure))
    failures: list[str] = []
    assert await sentiment._embedding_or_none("a reply", failures) is None
    assert failures == [str(failure)]


@pytest.mark.asyncio
async def test_sentiment_classifier_embeds_through_the_one_function(monkeypatch):
    from aria_skills.sentiment_analysis import EmbeddingSentimentClassifier

    one = AsyncMock(return_value=[0.1] * get_embedding_dimensions())
    monkeypatch.setattr(embeddings, "embed_text", one)
    assert await EmbeddingSentimentClassifier()._embed("x" * 3000) == one.return_value
    one.assert_awaited_once_with("x" * 2000, purpose="similarity")


@pytest.mark.asyncio
async def test_memory_search_says_that_its_semantic_part_was_not_run(monkeypatch):
    failure = embeddings.EmbeddingError("embedding failed and nothing was put in its place: controlled")
    monkeypatch.setattr(memories, "generate_embedding", AsyncMock(side_effect=failure))
    database = SimpleNamespace(execute=AsyncMock())
    answer = await memories.unified_memory_search(query="a decision", limit=5, types="semantic", db=database)
    assert answer["results"] == [] and answer["not_searched"] == {"semantic": str(failure)}
    database.execute.assert_not_called()


@pytest.mark.asyncio
async def test_semantic_search_and_store_tools_say_that_the_embedding_failed():
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    client = AriaAPIClient(SkillConfig(name="api_client"))
    detail = "Embedding generation failed: embedding failed and nothing was put in its place: controlled"
    failed = httpx.HTTPStatusError(
        "502", request=httpx.Request("GET", "http://api/memories/search"),
        response=httpx.Response(502, json={"detail": detail}),
    )
    client._request_with_retry = AsyncMock(side_effect=failed)
    answer = await client.search_memories_semantic(query="a decision")
    assert not answer.success and answer.error == f"Semantic search was not run: {detail}"
    refused = await client.store_memory_semantic(content="a durable decision")
    assert not refused.success
    assert refused.error == f"The semantic memory was NOT stored: {detail}. No copy of it was kept. Call again later."
