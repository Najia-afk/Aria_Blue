"""Ingest aria_souvenirs/*.md into the pgvector semantic memory index.

aria_souvenirs/ is Aria's curated "keeper" archive -- dated snapshot folders
(SOUVENIR_*.md, SPRINT_*_BOARD.md, INDEX.md) plus standalone reflective/
creative pieces she decided were worth preserving once a piece of work was
done. This is deliberately NOT aria_memories/ -- that tree is Aria's raw
working space (logs, drafts, in-progress tickets/specs, scratch code, state
files) that she manages herself via her own memory_compression/consolidation
skills (surface -> medium -> deep tiers, already stored in this same table).
Mechanically vectorizing all of aria_memories/ would bypass her own curation
choices and flood semantic search with working scratch instead of finished
knowledge. aria_souvenirs/ is the tree she already treats as "done, keep
this" -- so that's what becomes searchable here.

Until now these files were invisible to semantic search and chat context
recall -- only memories stored via the memory_store skill
(aria_data.semantic_memories) were embedded and searchable. This scans the
tree, embeds new/changed files, and upserts them into the same table so they
show up in /memory-search and get pulled into chat context recall exactly
like any other memory.

Each eligible file is stored whole, in chunks of at most MAX_CHARS characters (S-159). The hash
of the file is kept in the metadata_json of each chunk, so a run embeds only files that changed.
Which files are eligible is read from aria_souvenirs/ingest_include.yaml.

Clean-up rule: when a file changed, its new chunks replace the stored ones in place and the stored
chunks beyond the new count are deleted, in the same commit. Nothing else is deleted: rows of a
file that is held back now are counted in `held_rows` for the operator, and rows of a file that
left the disk stay.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import delete, func, select, update

logger = logging.getLogger("aria.memory_file_ingest")

# The curated memory as the container sees it. Which host folder is mounted there is the instance's
# setting (U-5: ARIA_SOUVENIRS_DIR of the compose file); this path and the stored keys stay.
SOUVENIRS_ROOT = Path(__file__).resolve().parent.parent / "aria_souvenirs"
# Code snapshots mirrored into each dated folder -- not knowledge, skip them.
IGNORE_DIR_NAMES = {"aria_files"}
# An interactive embedding has a short timeout and a breaker, tuned for the
# recall of a chat turn -- too tight for a bulk pass over hundreds of files.
# Batch ingestion calls the one embedding function (aria_engine.embeddings)
# with its own generous timeout + retries, which neither obeys nor opens the
# breaker. A failed embedding is recorded as an error and the file is left
# for the next (idempotent) run: no vector is ever stored in its place.
BATCH_EMBED_TIMEOUT_SECONDS = 30.0
BATCH_EMBED_RETRIES = 2
SOURCE_TAG = "aria_souvenirs_file"
MAX_CHARS = 6000  # one chunk: keeps well within the embedding model's context window
ANCHOR_CHARS = 200  # room kept in each chunk of a long file for the line that names the file and the part
# The list of what the index may hold lives next to the files (S-159, Z-07). Unreadable: nothing is ingested.
INCLUDE_FILE_NAME = "ingest_include.yaml"
HEADING_RE = re.compile(r"^#{1,6}\s")

# Dated snapshot folders look like 'aria_v3_250926' -> 25 Sep 2026 (DDMMYY).
SNAPSHOT_DATE_RE = re.compile(r"^aria_v\d+_(\d{2})(\d{2})(\d{2})$")
# Standalone pieces (letters, identity docs, creative writing) are evergreen --
# they represent who Aria is, not a dated build/engineering log, so they don't
# fade with age the way session snapshots do.
STANDALONE_IMPORTANCE = 0.65
SNAPSHOT_BASE_IMPORTANCE = 0.5
SNAPSHOT_DAILY_DECAY = 0.995  # ~30% left after a year, floors out below
# Above the min_importance the brain's recall asks for (aria_mind/cognition.py); a test holds the two together.
SNAPSHOT_IMPORTANCE_FLOOR = 0.35


def _relative_path(path: Path) -> str:
    return str(path.relative_to(SOUVENIRS_ROOT.parent))


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _category_for(path: Path) -> str:
    """Dated snapshot folder name (e.g. 'aria_v3_250926'), or 'standalone'
    for the loose curated pieces living directly under aria_souvenirs/."""
    rel = path.relative_to(SOUVENIRS_ROOT)
    return rel.parts[0] if len(rel.parts) > 1 else "standalone"


def _importance_for(category: str, today: date | None = None) -> float:
    """Weight identity/creative 'standalone' pieces as enduring; age-decay
    dated engineering/build snapshots so old sessions fade into the
    background instead of competing equally with recent work."""
    if category == "standalone":
        return STANDALONE_IMPORTANCE

    match = SNAPSHOT_DATE_RE.match(category)
    if not match:
        return SNAPSHOT_BASE_IMPORTANCE

    day, month, year = (int(g) for g in match.groups())
    try:
        snapshot_date = date(2000 + year, month, day)
    except ValueError:
        return SNAPSHOT_BASE_IMPORTANCE

    age_days = max(((today or date.today()) - snapshot_date).days, 0)
    decayed = SNAPSHOT_BASE_IMPORTANCE * (SNAPSHOT_DAILY_DECAY ** age_days)
    return round(max(SNAPSHOT_IMPORTANCE_FLOOR, decayed), 3)


def _iter_souvenir_markdown_files():
    for path in sorted(SOUVENIRS_ROOT.rglob("*.md")):
        if IGNORE_DIR_NAMES.intersection(path.relative_to(SOUVENIRS_ROOT).parts[:-1]):
            continue
        yield path


def _held_folders() -> dict[str, set[str]]:
    """Folders held back from the index, each with the files of it that stay eligible (S-159, Z-07)."""
    data = yaml.safe_load((SOUVENIRS_ROOT / INCLUDE_FILE_NAME).read_text(encoding="utf-8")) or {}
    held = data.get("held_folders") or {}
    if not isinstance(held, dict):
        raise ValueError("held_folders must map a folder to the list of its eligible files")
    return {str(folder): {str(name) for name in files or []} for folder, files in held.items()}


def _eligible(parts: tuple[str, ...], held: dict[str, set[str]]) -> bool:
    """Whether the file at `parts`, its path under aria_souvenirs/, may be indexed.

    A file of a held folder is eligible only when the folder's list names it.
    """
    return not parts or parts[0] not in held or "/".join(parts[1:]) in held[parts[0]]


def _sections(text: str) -> list[str]:
    """The text cut before each markdown heading; a '#' line inside a code fence is not a heading."""
    sections, current, fenced = [], [], False
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif current and not fenced and HEADING_RE.match(line):
            sections.append("".join(current))
            current = []
        current.append(line)
    return sections + ["".join(current)]


def _chunks(text: str) -> list[str]:
    """The whole file in chunks of at most MAX_CHARS characters (S-159): nothing is cut off.

    A file that fits is one chunk, as before. A longer one is cut before a heading where it can;
    a section longer than a chunk is cut at line ends, and a line longer than a chunk as it is.
    """
    if len(text) <= MAX_CHARS:
        return [text]
    limit = MAX_CHARS - ANCHOR_CHARS
    units: list[str] = []
    for section in _sections(text):
        lines = [section] if len(section) <= limit else section.splitlines(keepends=True)
        for line in lines:
            units.extend(line[start:start + limit] for start in range(0, len(line), limit))
    chunks, current = [], ""
    for unit in units:
        if current and len(current) + len(unit) > limit:
            chunks.append(current)
            current = ""
        current += unit
    chunks.append(current)
    return [chunk.strip() for chunk in chunks if chunk.strip()]


def _chunk_contents(rel_path: str, chunks: list[str]) -> list[str]:
    """The text stored for each chunk: a file in several chunks names the file and the part in each."""
    if len(chunks) == 1:
        return chunks
    return [
        f"[{rel_path} — part {number} of {len(chunks)}]"[:ANCHOR_CHARS - 1] + "\n" + chunk
        for number, chunk in enumerate(chunks, start=1)
    ]


def _section_title(chunk: str) -> str:
    """The first heading of a chunk, without its '#', or the first line of the chunk."""
    lines = [line.strip() for line in chunk.splitlines() if line.strip()]
    title = next((line for line in lines if HEADING_RE.match(line)), lines[0] if lines else "")
    return title.lstrip("#").strip()[:200]


async def _generate_embedding_batch(text: str, *, purpose: str = "document") -> list[float]:
    """The one embedding function with a bulk pass's patience: timeout + retries, no breaker.

    Raises on failure -- callers must treat a raised exception as "skip this
    file", not "persist something anyway".
    """
    from aria_engine.embeddings import embed_text

    return await embed_text(
        text, purpose=purpose, timeout=BATCH_EMBED_TIMEOUT_SECONDS, retries=BATCH_EMBED_RETRIES
    )


async def repair_zero_embeddings(
    session_factory,
    limit: int = 25,
    dry_run: bool = True,
    audit_path: Path | None = None,
) -> dict[str, Any]:
    """Repair a bounded legacy zero-vector cohort without altering source text."""
    from db.models import SemanticMemory
    from aria_models.loader import get_embedding_model, get_embedding_space, get_sentiment_settings
    from aria_engine.embeddings import vector_problem

    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    if not dry_run and audit_path is None:
        raise ValueError("an audit path is required for writes")
    stats = {"dry_run": dry_run, "candidates": 0, "repaired": 0, "skipped": 0, "errors": 0, "by_source": {}}
    async with session_factory() as database:
        result = await database.execute(
            select(SemanticMemory)
            .where(func.vector_norm(SemanticMemory.embedding) == 0)
            .where(SemanticMemory.content != "")
            .order_by(SemanticMemory.created_at, SemanticMemory.id)
            .limit(limit)
        )
        rows = result.scalars().all()
        stats["candidates"] = len(rows)
        for row in rows:
            source = row.source or "unknown"
            stats["by_source"][source] = stats["by_source"].get(source, 0) + 1
        if dry_run:
            return stats
        embeddings: dict[str, list[float]] = {}
        descriptor = os.open(Path(audit_path), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(descriptor, "a", encoding="utf-8") as audit:
            for row in rows:
                try:
                    purpose = (
                        "similarity"
                        if row.category == get_sentiment_settings()["reference_category"]
                        else "document"
                    )
                    embedded_text = row.content[:MAX_CHARS]
                    digest = _content_hash(embedded_text)
                    cache_key = f"{purpose}:{digest}"
                    vector = embeddings.get(cache_key)
                    if vector is None:
                        vector = (
                            await _generate_embedding_batch(embedded_text, purpose="similarity")
                            if purpose == "similarity"
                            else await _generate_embedding_batch(embedded_text)
                        )
                        if vector_problem(vector):
                            raise ValueError("invalid replacement embedding")
                        embeddings[cache_key] = vector
                    original_metadata = row.metadata_json or {}
                    audit.write(json.dumps({
                        "id": str(row.id), "embedding": [float(value) for value in row.embedding],
                        "metadata": original_metadata, "content_hash": _content_hash(row.content),
                    }) + "\n")
                    audit.flush()
                    os.fsync(audit.fileno())
                    metadata = {
                        **original_metadata, "embedding_model": get_embedding_model(),
                        "embedding_space": get_embedding_space(),
                        "embedding_dimensions": len(vector), "is_fallback_embedding": False,
                        "embedding_input_hash": digest,
                        "embedding_repaired_at": datetime.now(timezone.utc).isoformat(),
                        "embedding_repair_audit": Path(audit_path).name,
                    }
                    changed = await database.execute(
                        update(SemanticMemory)
                        .where(SemanticMemory.id == row.id)
                        .where(func.vector_norm(SemanticMemory.embedding) == 0)
                        .where(SemanticMemory.content == row.content)
                        .where(SemanticMemory.metadata_json == original_metadata)
                        .values(embedding=vector, metadata_json=metadata)
                    )
                    if changed.rowcount == 1:
                        await database.commit()
                        stats["repaired"] += 1
                    else:
                        await database.rollback()
                        stats["skipped"] += 1
                except Exception as error:
                    await database.rollback()
                    stats["errors"] += 1
                    logger.warning("Zero-vector repair stopped after %s", type(error).__name__)
                    break
    if stats["repaired"]:
        from aria_engine.memory_cache import get_memory_cache
        get_memory_cache().invalidate_semantic()
    return stats


def _in_step(rows: list, file_hash: str, chunk_count: int) -> bool:
    """Whether the stored rows of a file are the chunks of this version of it.

    A row written before S-159 can use its content_hash as the file hash when the file fitted one
    row. It is still in step only if its embedding space matches the current model.
    """
    from aria_models.loader import get_embedding_space

    space = get_embedding_space()
    return len(rows) == chunk_count and all(
        (row.metadata_json or {}).get("file_hash", (row.metadata_json or {}).get("content_hash")) == file_hash
        and (row.metadata_json or {}).get("embedding_space") == space
        for row in rows
    )


async def _stored_rows(db, SemanticMemory) -> dict[str, list]:
    """The index's rows by file path, each file's rows in chunk order (id, importance, metadata)."""
    result = await db.execute(
        select(SemanticMemory.id, SemanticMemory.importance, SemanticMemory.metadata_json)
        .where(SemanticMemory.source == SOURCE_TAG)
    )
    by_file: dict[str, list] = {}
    for row in result.all():
        by_file.setdefault((row.metadata_json or {}).get("file_path", ""), []).append(row)
    for rows in by_file.values():
        rows.sort(key=lambda row: (row.metadata_json or {}).get("chunk_index", 0))
    return by_file


async def _store_file(db, SemanticMemory, path: Path, text: str, rows: list, stats: dict) -> None:
    """Put the chunks of one new or changed file in place of its stored rows (the clean-up rule).

    Every chunk is embedded before anything is written, so a failed embedding leaves the stored
    rows of the file as they are, for the next run.
    """
    from aria_models.loader import get_embedding_model, get_embedding_space

    rel_path = _relative_path(path)
    chunks = _chunks(text)
    contents = _chunk_contents(rel_path, chunks)
    try:
        vectors = [await _generate_embedding_batch(content) for content in contents]
    except Exception as exc:
        logger.warning("Embedding failed for %s (will retry next run): %s", rel_path, exc)
        stats["errors"] += 1
        return
    category = _category_for(path)
    shared = {"category": category, "importance": _importance_for(category)}
    file_hash = _content_hash(text)
    surplus = [row.id for row in rows[len(chunks):]]
    try:
        for index, (chunk, content, vector) in enumerate(zip(chunks, contents, vectors)):
            section = _section_title(chunk)
            values = {"content": content, "summary": section or rel_path, "embedding": vector, **shared}
            metadata = {
                "file_path": rel_path, "file_hash": file_hash, "content_hash": _content_hash(content),
                "chunk_index": index, "chunk_count": len(chunks), "section": section,
                "embedding_model": get_embedding_model(), "embedding_space": get_embedding_space(),
                "embedding_dimensions": len(vector), "is_fallback_embedding": False,
            }
            if index < len(rows):
                kept = {**(rows[index].metadata_json or {}), **metadata}
                await db.execute(
                    update(SemanticMemory).where(SemanticMemory.id == rows[index].id).values(**values, metadata_json=kept)
                )
            else:
                db.add(SemanticMemory(**values, source=SOURCE_TAG, metadata_json=metadata))
        if surplus:
            await db.execute(delete(SemanticMemory).where(SemanticMemory.id.in_(surplus)))
        # One commit per file: an interruption (gateway timeout, container restart) loses the file in
        # hand, not the files before it, and the rows of a file never mix two versions.
        await db.commit()
    except Exception as exc:
        # The rows of this file stay as they were; the files after it are still taken.
        await db.rollback()
        logger.warning("Rows of %s not written (will retry next run): %s", rel_path, type(exc).__name__)
        stats["errors"] += 1
        return
    stats["updated" if rows else "inserted"] += 1
    stats["chunks"] += len(chunks)
    stats["removed"] += len(surplus)


_ingest_running = asyncio.Lock()


async def ingest_markdown_memories(session_factory, max_files: int | None = None) -> dict[str, Any]:
    """Scan aria_souvenirs/**/*.md and keep semantic_memories in step with the eligible files.

    Args:
        session_factory: an async_sessionmaker (e.g. db.session.AsyncSessionLocal).
        max_files: the new or changed files one run takes; the rest is counted in `remaining`
            and taken by the next run. None takes them all.

    Returns:
        Stats dict: files scanned/inserted/updated/skipped/errors, files held back (`held`),
        chunk rows written (`chunks`) and deleted (`removed`), rows given today's importance
        (`reweighted`), rows the index still holds for held files (`held_rows`), `remaining`.
        ``{"already_running": True}`` when another run has not finished.
    """
    if _ingest_running.locked():
        return {"already_running": True}
    async with _ingest_running:
        return await _ingest(session_factory, max_files)


async def _ingest(session_factory, max_files: int | None) -> dict[str, Any]:
    from db.models import SemanticMemory

    stats = {"scanned": 0, "inserted": 0, "updated": 0, "skipped": 0, "errors": 0,
             "held": 0, "chunks": 0, "removed": 0, "reweighted": 0, "held_rows": 0, "remaining": 0}

    if not SOUVENIRS_ROOT.exists():
        logger.warning("aria_souvenirs/ not found at %s", SOUVENIRS_ROOT)
        return stats

    if not (SOUVENIRS_ROOT / INCLUDE_FILE_NAME).exists() and next(_iter_souvenir_markdown_files(), None) is None:
        # U-5: the curated memory of a new instance is empty. Nothing is read, written or removed.
        return stats

    try:
        held = _held_folders()
    except Exception as exc:
        # Without the list nobody knows which folder is held back: nothing is ingested.
        logger.error("Include list of the souvenir ingest is not readable, nothing ingested: %s", exc)
        stats["error"] = f"include list not readable ({INCLUDE_FILE_NAME}): {exc}"
        return stats

    files = list(_iter_souvenir_markdown_files())
    stats["scanned"] = len(files)
    eligible = [path for path in files if _eligible(path.relative_to(SOUVENIRS_ROOT).parts, held)]
    stats["held"] = len(files) - len(eligible)

    async with session_factory() as db:
        stored = await _stored_rows(db, SemanticMemory)
        from aria_engine import memory_v2

        # Memory v2 cuts a file into snippets and deletes its rows: the snippets say which version was read.
        in_v2 = await memory_v2.active(db)
        settled = await memory_v2.settled_files(db) if in_v2 else {}
        stats["held_rows"] = sum(
            len(rows) for file_path, rows in stored.items() if not _eligible(Path(file_path).parts[1:], held)
        )
        changed = []
        for path in eligible:
            rel_path = _relative_path(path)
            try:
                text = path.read_text(encoding="utf-8", errors="ignore").strip()
            except OSError as exc:
                logger.warning("Could not read %s: %s", rel_path, exc)
                stats["errors"] += 1
                continue
            rows = stored.get(rel_path, [])
            if in_v2 and text and (settled.get(rel_path) == _content_hash(text) or memory_v2.WORK_PAPERS.search(rel_path)):
                stats["skipped"] += 1
                continue
            if text and not _in_step(rows, _content_hash(text), len(_chunks(text))):
                changed.append((path, text, rows))
                continue
            stats["skipped"] += 1
            # An unchanged file keeps its vectors; its rows take today's importance (age decay, floor).
            importance = _importance_for(_category_for(path))
            faded = [row.id for row in rows if row.importance != importance]
            if text and faded:
                await db.execute(update(SemanticMemory).where(SemanticMemory.id.in_(faded)).values(importance=importance))
                await db.commit()
                stats["reweighted"] += len(faded)

        todo = changed if max_files is None else changed[:max_files]
        stats["remaining"] = len(changed) - len(todo)
        if todo:
            # Pre-flight: one probe instead of a timeout per file when the embedding endpoint is down.
            try:
                await _generate_embedding_batch("embedding preflight check")
            except Exception as exc:
                logger.error("Embedding endpoint unavailable, aborting ingestion: %s", exc)
                stats["error"] = f"embedding endpoint unavailable: {exc}"
                return stats
        for path, text, rows in todo:
            await _store_file(db, SemanticMemory, path, text, rows, stats)

    try:
        from aria_engine.memory_cache import get_memory_cache
        get_memory_cache().invalidate_semantic()
    except Exception:
        pass

    logger.info("Markdown memory ingestion: %s", stats)
    return stats
