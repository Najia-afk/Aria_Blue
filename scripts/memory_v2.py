#!/usr/bin/env python3
"""Rebuild semantic memory as short linked snippets and bring the knowledge graph in step with the records.

Run in the API container. Every command only reports unless --apply is given:
  docker exec -i aria-api python - refresh [--apply] < scripts/memory_v2.py

  refresh   store the snippets and DELETE the rows they replace (aria_engine/memory_v2.py): take a backup first
  graph     agents, skills, jobs, models, experiments and themes from the records (aria_engine/knowledge_sources.py)
  vectors   clear the vectors of scheduled jobs' archived messages; their text stays

What Aria runs every three hours is refresh and graph together, through POST /analysis/seed-memories.
"""
import argparse
import asyncio
import json
import sys

sys.path[:0] = ["/", "/app"]


async def run(args) -> dict:
    from aria_engine import knowledge_sources, memory_v2
    from aria_engine.embeddings import embed_text, embedding_metadata
    from db.session import AsyncSessionLocal

    async def embed(texts: list[str]) -> list[list[float]]:
        return [await embed_text(text, purpose="document", timeout=30.0, retries=2) for text in texts]

    async with AsyncSessionLocal() as db:
        if args.command == "refresh":
            return await memory_v2.refresh(db, embed, embedding_metadata(), act=args.apply)
        if args.command == "graph":
            return await knowledge_sources.refresh(db, act=args.apply)
        return await memory_v2.drop_job_vectors(db, act=args.apply)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["refresh", "graph", "vectors"])
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(asyncio.run(run(args)), indent=2, default=str))


main()
