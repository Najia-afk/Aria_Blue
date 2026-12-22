#!/usr/bin/env python3
"""Rebuild semantic memory as short linked snippets (aria_engine/memory_v2.py), and clean up around it.

Run in the API container. Every command only reports unless --apply is given:
  docker exec -i aria-api python - refresh [--apply] < scripts/memory_v2.py

  refresh   store the snippets and hide the older rows they replace; nothing is deleted
  rollback  bring the older rows back and remove the snippets
  graph     remove test nodes and copies from the knowledge graph (exported first; details are merged)
  vectors   clear the vectors of scheduled jobs' archived messages; their text stays
  purge     delete rows hidden for more than --days days (exported first)
"""
import argparse
import asyncio
import json
import os
import sys

sys.path[:0] = ["/", "/app"]


async def run(args) -> dict:
    from aria_engine import memory_v2
    from aria_engine.embeddings import embed_text, embedding_metadata
    from db.session import AsyncSessionLocal

    def export(lines: list[str]) -> None:
        descriptor = os.open(args.export, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.writelines(line + "\n" for line in lines)
            file.flush()
            os.fsync(file.fileno())

    async def embed(texts: list[str]) -> list[list[float]]:
        return [await embed_text(text, purpose="document", timeout=30.0, retries=2) for text in texts]

    async with AsyncSessionLocal() as db:
        if args.command == "refresh":
            return await memory_v2.refresh(db, embed, embedding_metadata(), act=args.apply)
        if args.command == "rollback":
            return await memory_v2.rollback(db) if args.apply else {"applied": False}
        if args.command == "graph":
            return await memory_v2.clean_graph(db, export, act=args.apply)
        if args.command == "vectors":
            return await memory_v2.drop_job_vectors(db, act=args.apply)
        return await memory_v2.purge(db, export, args.days, act=args.apply)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["refresh", "rollback", "graph", "vectors", "purge"])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--export", help="new file for the removed rows (graph and purge)")
    args = parser.parse_args()
    if args.apply and args.command in ("graph", "purge") and not args.export:
        parser.error("--export is required to remove rows")
    print(json.dumps(asyncio.run(run(args)), indent=2, default=str))


main()
