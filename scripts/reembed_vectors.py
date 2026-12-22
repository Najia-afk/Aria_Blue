#!/usr/bin/env python3
"""Re-embed stored vectors into the model space in aria_models/models.yaml.

Dry-run by default. Applying updates requires --apply and a private --audit JSONL path; each
successful row is committed independently so an interrupted run can resume from its remaining rows.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "src" / "api"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(API))


def _purpose_for(category: str | None, reference_category: str) -> str:
    return "similarity" if category == reference_category else "document"


def _sentiment_input(metadata: dict[str, Any], candidates: list[str]) -> str:
    """Recover the original message, not the sentiment summary stored on the row."""
    from routers.sentiment import _normalize_user_text

    origin = metadata.get("origin")
    digest = origin.get("text_sha1") if isinstance(origin, dict) else None
    snippet = metadata.get("text_snippet")
    if not isinstance(digest, str) or not isinstance(snippet, str):
        raise ValueError("sentiment input has no message hash or snippet")
    matches = set()
    for candidate in candidates:
        text = _normalize_user_text(candidate)
        hashes = {
            hashlib.sha1(candidate.encode("utf-8")).hexdigest(),
            hashlib.sha1(text.encode("utf-8")).hexdigest(),
        }
        if digest in hashes and text[:200] == snippet:
            matches.add(text)
    if len(matches) != 1:
        raise ValueError("original sentiment input is missing or ambiguous")
    return matches.pop()


def _replacement_metadata(
    original: dict[str, Any],
    *,
    model: str,
    space: str,
    dimensions: int,
    content_hash: str,
    audit_name: str,
) -> dict[str, Any]:
    return {
        **original,
        "embedding_model": model,
        "embedding_space": space,
        "embedding_dimensions": dimensions,
        "is_fallback_embedding": False,
        "embedding_input_hash": content_hash,
        "embedding_reembedded_at": datetime.now(timezone.utc).isoformat(),
        "embedding_reembed_audit": audit_name,
    }


async def _reembed(*, apply: bool, audit_path: Path | None, limit: int) -> dict[str, Any]:
    from sqlalchemy import and_, func, select, update
    from db.models import EngineChatMessage, EngineChatMessageArchive, SemanticMemory, SessionMessage
    from db.session import AsyncSessionLocal, async_engine, litellm_engine

    from aria_engine.embeddings import embed_text, vector_problem
    from aria_models.loader import (
        get_embedding_dimensions,
        get_embedding_model,
        get_embedding_space,
        get_sentiment_settings,
    )

    model = get_embedding_model()
    space = get_embedding_space()
    dimensions = get_embedding_dimensions()
    reference_category = get_sentiment_settings()["reference_category"]
    tables = (SemanticMemory, EngineChatMessage, EngineChatMessageArchive)
    stats: dict[str, Any] = {
        "mode": "apply" if apply else "dry-run",
        "model": model,
        "embedding_space": space,
        "limit": limit,
        "tables": {},
        "updated": 0,
        "skipped": 0,
    }

    audit = None
    if apply:
        assert audit_path is not None
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(audit_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        os.fchmod(descriptor, 0o600)
        audit = os.fdopen(descriptor, "a", encoding="utf-8")

    remaining = limit
    try:
        async with AsyncSessionLocal() as database:
            sentiment_inputs: dict[Any, str] = {}
            if apply:
                # These rows store a sentiment summary, but their old vector represents the message.
                sentiment_rows = (
                    await database.execute(
                        select(SemanticMemory).where(
                            SemanticMemory.embedding.is_not(None),
                            SemanticMemory.metadata_json["embedding_space"].astext.is_distinct_from(space),
                            SemanticMemory.category == "sentiment",
                            SemanticMemory.source.in_(("realtime_reply", "backfill_session_messages")),
                        )
                    )
                ).scalars().all()
                for row in sentiment_rows:
                    metadata = row.metadata_json if isinstance(row.metadata_json, dict) else {}
                    origin = metadata.get("origin")
                    digest = origin.get("text_sha1") if isinstance(origin, dict) else None
                    if not isinstance(digest, str):
                        raise ValueError(f"sentiment row {row.id}: no original message hash")
                    candidates = (
                        await database.execute(
                            select(SessionMessage.content).where(SessionMessage.content_hash == digest)
                        )
                    ).scalars().all()
                    try:
                        sentiment_inputs[row.id] = _sentiment_input(metadata, candidates)
                    except ValueError as exc:
                        raise ValueError(f"sentiment row {row.id}: {exc}") from exc
            for table in tables:
                name = f"{table.__table__.schema}.{table.__tablename__}"
                stale_space = and_(
                    table.metadata_json["embedding_space"].astext.is_distinct_from(space),
                    table.metadata_json["embedding_space"].astext.is_distinct_from("retired-v1"),  # memory v2
                )
                candidates = (
                    table.embedding.is_not(None),
                    table.content != "",
                    stale_space,
                )
                count = await database.scalar(
                    select(func.count()).select_from(table).where(*candidates)
                )
                entry = {"candidates": int(count or 0), "updated": 0, "skipped": 0}
                stats["tables"][name] = entry
                if not apply or remaining <= 0 or not count:
                    continue

                rows = (
                    await database.execute(
                        select(table)
                        .where(*candidates)
                        .order_by(table.created_at, table.id)
                        .limit(remaining)
                    )
                ).scalars().all()
                for row in rows:
                    content = row.content
                    embedding_input = sentiment_inputs.get(row.id, content) if table is SemanticMemory else content
                    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
                    input_hash = hashlib.sha256(embedding_input.encode("utf-8")).hexdigest()
                    raw_metadata = row.metadata_json
                    original_metadata = raw_metadata or {}
                    purpose = _purpose_for(
                        getattr(row, "category", None), reference_category
                    )
                    vector = await embed_text(
                        embedding_input, purpose=purpose, timeout=30.0, retries=2
                    )
                    problem = vector_problem(vector)
                    if problem:
                        raise ValueError(f"{name} row {row.id}: {problem}")
                    if len(vector) != dimensions:
                        raise ValueError(
                            f"{name} row {row.id}: expected {dimensions} dimensions, got {len(vector)}"
                        )

                    assert audit is not None
                    audit.write(json.dumps({
                        "table": name,
                        "id": str(row.id),
                        "embedding": [float(value) for value in row.embedding],
                        "metadata": raw_metadata,
                        "content_sha256": content_hash,
                        "input_sha256": input_hash,
                        "from_embedding_space": original_metadata.get("embedding_space"),
                        "to_embedding_space": space,
                    }, separators=(",", ":")) + "\n")
                    audit.flush()
                    os.fsync(audit.fileno())

                    metadata = _replacement_metadata(
                        original_metadata,
                        model=model,
                        space=space,
                        dimensions=len(vector),
                        content_hash=input_hash,
                        audit_name=audit_path.name,
                    )
                    changed = await database.execute(
                        update(table)
                        .where(table.id == row.id)
                        .where(table.content == content)
                        .where(table.metadata_json.is_not_distinct_from(raw_metadata))
                        .values(embedding=vector, metadata_json=metadata)
                    )
                    if changed.rowcount == 1:
                        await database.commit()
                        entry["updated"] += 1
                        stats["updated"] += 1
                        remaining -= 1
                    else:
                        await database.rollback()
                        entry["skipped"] += 1
                        stats["skipped"] += 1
                if remaining <= 0:
                    break
    finally:
        if audit is not None:
            audit.close()
        await async_engine.dispose()
        await litellm_engine.dispose()

    if apply and stats["updated"]:
        from aria_engine.memory_cache import get_memory_cache

        get_memory_cache().invalidate_semantic()
    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write new vectors; otherwise only count candidates")
    parser.add_argument("--audit", type=Path, help="private JSONL backup of replaced vectors and metadata")
    parser.add_argument("--limit", type=int, default=100, help="maximum rows to update across all tables (1-1000)")
    args = parser.parse_args(argv)
    if not 1 <= args.limit <= 1000:
        parser.error("--limit must be between 1 and 1000")
    if args.apply and args.audit is None:
        parser.error("--audit is required with --apply")

    stats = asyncio.run(_reembed(apply=args.apply, audit_path=args.audit, limit=args.limit))
    print(json.dumps(stats, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
