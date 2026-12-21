#!/usr/bin/env python3
"""Inspect archive embedding candidates; applying requires approved gateway dispatch."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import struct
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src" / "api"))

from aria_engine.local_embedding import resolve_local_embedding_endpoint as _verify_gateway


def _vector_digest(vector) -> str:
    return hashlib.sha256(b"".join(struct.pack("!f", float(value)) for value in vector)).hexdigest()


async def _verify_archive_dimensions(db) -> None:
    from sqlalchemy import text
    from aria_models.loader import get_embedding_dimensions

    dimensions = await db.scalar(text("""
        SELECT a.atttypmod
        FROM pg_attribute AS a
        WHERE a.attrelid = 'aria_engine.chat_messages_archive'::regclass
          AND a.attname = 'embedding' AND NOT a.attisdropped
          AND a.atttypid = to_regtype('vector')
    """))
    expected = get_embedding_dimensions()
    if dimensions != expected:
        raise ValueError(f"archive embedding column has dimension {dimensions}; configured model requires {expected}")


async def _embed(*, apply: bool, audit_path: Path | None, limit: int, delay: float) -> dict:
    from sqlalchemy import func, select, update
    from sqlalchemy.exc import SQLAlchemyError
    from db.models import EngineChatMessageArchive, EngineChatSessionArchive
    from db.session import AsyncSessionLocal, async_engine, litellm_engine
    from aria_engine.embeddings import _request, embedding_metadata
    from aria_models import workspace

    msg = EngineChatMessageArchive
    session = EngineChatSessionArchive
    eligible = (
        msg.embedding.is_(None),
        msg.role.in_(("user", "assistant")),
        func.length(func.trim(msg.content)) > 0,
        session.sensitivity.not_in(workspace.value("memory_scope", "refused_at_write")),
    )
    stats = {"mode": "apply" if apply else "dry-run", "candidates": 0, "updated": 0, "skipped": 0}
    audit = None
    try:
        async with AsyncSessionLocal() as db:
            stats["candidates"] = int(await db.scalar(
                select(func.count()).select_from(msg).join(session, msg.session_id == session.id).where(*eligible)
            ) or 0)
            if not apply or not stats["candidates"]:
                return stats
            await _verify_archive_dimensions(db)
            endpoint = await _verify_gateway()
            assert audit_path is not None
            audit_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            descriptor = os.open(audit_path, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600)
            os.fchmod(descriptor, 0o600)
            audit = os.fdopen(descriptor, "a", encoding="utf-8")
            rows = (await db.execute(
                select(msg).join(session, msg.session_id == session.id).where(*eligible)
                .order_by(msg.created_at, msg.id).limit(limit)
            )).scalars().all()
            for row in rows:
                content = row.content
                metadata = row.metadata_json
                if not isinstance(metadata, dict):
                    raise ValueError(f"archive row {row.id}: metadata is not an object")
                vector = await _request(content, purpose="document", timeout=30, direct_endpoint=endpoint)
                digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
                written_metadata = {
                    **metadata, **embedding_metadata(), "embedding_source_sha256": digest,
                    "archive_embedding_audit": audit_path.name, "archive_embedding_operation": str(uuid.uuid4()),
                }
                audit.write(json.dumps({
                    "id": str(row.id), "metadata": metadata, "source_sha256": digest,
                    "written_metadata": written_metadata, "written_vector_sha256": _vector_digest(vector),
                }, separators=(",", ":")) + "\n")
                audit.flush()
                os.fsync(audit.fileno())
                try:
                    updated = await db.execute(
                        update(msg).where(
                            msg.id == row.id,
                            msg.embedding.is_(None),
                            msg.content == content,
                            msg.metadata_json.is_not_distinct_from(metadata),
                            select(session.id).where(
                                session.id == msg.session_id,
                                session.sensitivity.not_in(workspace.value("memory_scope", "refused_at_write")),
                            ).exists(),
                        ).values(
                            embedding=vector,
                            metadata_json=written_metadata,
                        )
                    )
                except SQLAlchemyError as exc:
                    raise RuntimeError(f"archive row {row.id}: update failed ({type(exc).__name__})") from None
                if updated.rowcount == 1:
                    await db.commit()
                    stats["updated"] += 1
                else:
                    await db.rollback()
                    stats["skipped"] += 1
                if delay:
                    await asyncio.sleep(delay)
    finally:
        if audit:
            audit.close()
        await async_engine.dispose()
        await litellm_engine.dispose()
    return stats


async def _rollback(*, audit_path: Path, limit: int, offset: int) -> dict:
    from sqlalchemy import select
    from sqlalchemy.exc import SQLAlchemyError
    from db.models import EngineChatMessageArchive
    from db.session import AsyncSessionLocal, async_engine, litellm_engine

    records = []
    with audit_path.open(encoding="utf-8") as audit:
        for index, line in enumerate(audit):
            if index < offset:
                continue
            if len(records) >= limit:
                break
            record = json.loads(line)
            if not isinstance(record, dict) or not isinstance(record.get("metadata"), dict) or not isinstance(
                record.get("written_metadata"), dict
            ) or not isinstance(record.get("source_sha256"), str) or not isinstance(
                record.get("written_vector_sha256"), str
            ):
                raise ValueError("the audit contains an invalid or unsupported rollback record")
            record["id"] = uuid.UUID(record["id"])
            records.append(record)

    stats = {"mode": "rollback", "offset": offset, "records": len(records), "restored": 0, "skipped": 0}
    try:
        async with AsyncSessionLocal() as db:
            for record in records:
                try:
                    row = await db.scalar(
                        select(EngineChatMessageArchive)
                        .where(EngineChatMessageArchive.id == record["id"]).with_for_update()
                    )
                    unchanged = (
                        row is not None and row.embedding is not None
                        and row.metadata_json == record["written_metadata"]
                        and hashlib.sha256(row.content.encode("utf-8")).hexdigest() == record["source_sha256"]
                        and _vector_digest(row.embedding) == record["written_vector_sha256"]
                    )
                    if unchanged:
                        row.embedding = None
                        row.metadata_json = record["metadata"]
                        await db.commit()
                        stats["restored"] += 1
                    else:
                        await db.rollback()
                        stats["skipped"] += 1
                except SQLAlchemyError as exc:
                    raise RuntimeError(f"archive row {record['id']}: rollback failed ({type(exc).__name__})") from None
    finally:
        await async_engine.dispose()
        await litellm_engine.dispose()
    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="held pending approved archive inference; default is a dry run")
    mode.add_argument("--rollback", action="store_true", help="undo unchanged writes from the audit")
    parser.add_argument("--audit", type=Path, help="private JSONL of previous metadata")
    parser.add_argument("--limit", type=int, default=100, help="maximum messages per run (1-1000)")
    parser.add_argument("--offset", type=int, default=0, help="audit records to skip when rolling back")
    parser.add_argument("--delay", type=float, default=0.1, help="seconds between messages (0-60)")
    args = parser.parse_args(argv)
    if not 1 <= args.limit <= 1000:
        parser.error("--limit must be between 1 and 1000")
    if not 0 <= args.delay <= 60:
        parser.error("--delay must be between 0 and 60 seconds")
    if args.offset < 0 or (args.offset and not args.rollback):
        parser.error("--offset must be nonnegative and is only supported with --rollback")
    if (args.apply or args.rollback) and args.audit is None:
        parser.error("--audit is required with --apply or --rollback")
    if args.apply:
        parser.error("archive backfill is held pending approved LiteLLM accounting, privacy and embedding-space compatibility")
    if args.rollback:
        result = asyncio.run(_rollback(audit_path=args.audit, limit=args.limit, offset=args.offset))
    else:
        result = asyncio.run(_embed(
            apply=args.apply, audit_path=args.audit, limit=args.limit, delay=args.delay,
        ))
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
