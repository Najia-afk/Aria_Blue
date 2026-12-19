"""Retrieval evaluation (S-165): questions with the rows they should return, scored as recall at k.

The set is instance data. It is a JSON file under aria_memories/ (RETRIEVAL_EVAL_SET, by default
knowledge/retrieval_eval_set.json) that Aria or the operator writes; it is never a file of this
repository, which holds the runner and a synthetic set for the runner's own test
(tests/unit/retrieval_eval_synthetic.json, also the example of the format):

    {"k": 5, "queries": [
        {"id": "quota", "query": "when does the quota block end?",
         "expected": ["<id of a semantic memory>", {"metadata.file_path": "aria_souvenirs/<file>.md"}]}
    ]}

An expected row is the id of a row, or the fields a row must carry (a dotted name reaches into
``metadata``). Recall at k of a query is the share of its expected rows among the first k rows
returned; the score of the set is the mean over the queries that ran. Identifiers are compared: no
model judges an answer. The search that is measured is Aria's semantic search, which embeds the
question with the local embedding model as it does for her.

Run where the API runs (its directory and its environment):

    python -m retrieval_eval [--set FILE] [--k N]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Awaitable, Callable

DEFAULT_K = 5
# Relative to the artifact root (aria_memories/), in a category Aria's artifact tools write.
EVAL_SET_FILE = os.environ.get("RETRIEVAL_EVAL_SET", "knowledge/retrieval_eval_set.json")

Search = Callable[[str, int], Awaitable[list[dict]]]


def eval_set_path() -> Path:
    """Where this instance's set is read from."""
    from routers.artifacts import _storage_root

    return _storage_root() / EVAL_SET_FILE


def check_set(data: Any) -> dict:
    """``data`` when it is a usable evaluation set (queries without an id get one); ValueError otherwise."""
    queries = data.get("queries") if isinstance(data, dict) else None
    if not isinstance(queries, list) or not queries:
        raise ValueError("an evaluation set is an object with a non-empty 'queries' list")
    k = data.get("k", DEFAULT_K)
    if not isinstance(k, int) or isinstance(k, bool) or k < 1:
        raise ValueError("'k' is a whole number of at least 1")
    for number, item in enumerate(queries, 1):
        usable = (
            isinstance(item, dict) and isinstance(item.get("query"), str) and item["query"].strip()
            and isinstance(item.get("expected"), list) and item["expected"]
            and all(isinstance(wanted, (str, dict)) and wanted for wanted in item["expected"])
        )
        if not usable:
            raise ValueError(
                f"query {number} needs a 'query' text and a non-empty 'expected' list of row ids or field objects"
            )
        item.setdefault("id", f"q{number}")
    return data


def load_set(path: Path) -> dict:
    """The evaluation set stored at ``path``. FileNotFoundError when there is none, ValueError when it cannot be used."""
    return check_set(json.loads(Path(path).read_text(encoding="utf-8")))


def _field(row: dict, name: str) -> Any:
    value: Any = row
    for part in name.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    return value


def _is_row(row: dict, wanted: str | dict) -> bool:
    """True when ``row`` is the expected row: it has that id, or every field named."""
    fields = {"id": wanted} if isinstance(wanted, str) else wanted
    return all(
        _field(row, name) is not None and str(_field(row, name)) == str(value) for name, value in fields.items()
    )


async def evaluate(queries: list[dict], search: Search, k: int = DEFAULT_K) -> dict:
    """Recall at ``k`` of ``search`` (question, k -> rows, best first) on ``queries``.

    A question whose search raised is reported as not run and is not scored: an outage is not a
    worse ranking.
    """
    results = []
    for item in queries:
        try:
            rows = list(await search(item["query"], k))[:k]
        except Exception as exc:
            # A route's own reason is kept; any other error is named by its class, never by its text.
            results.append({"id": item["id"], "error": str(getattr(exc, "detail", "") or type(exc).__name__)})
            continue
        found = sum(any(_is_row(row, wanted) for row in rows) for wanted in item["expected"])
        results.append({
            "id": item["id"], "expected": len(item["expected"]), "found": found,
            "recall": found / len(item["expected"]),
        })
    ran = [result for result in results if "error" not in result]
    return {
        "k": k,
        "queries": len(results),
        "not_run": len(results) - len(ran),
        "answered": sum(1 for result in ran if result["found"]),
        "recall_at_k": round(sum(result["recall"] for result in ran) / len(ran), 4) if ran else None,
        "results": results,
    }


async def evaluate_file(path: Path, search: Search, k: int | None = None) -> dict:
    """``evaluate`` on the set stored at ``path``; ``k`` defaults to the set's own, then to DEFAULT_K."""
    data = load_set(path)
    return await evaluate(data["queries"], search, k or data.get("k", DEFAULT_K))


def format_report(report: dict) -> str:
    """What the runner prints: one line per question, then recall at k."""
    k = report["k"]
    lines = [
        f"{result['id']}: not run ({result['error']})" if "error" in result
        else f"{result['id']}: {result['found']} of {result['expected']} expected rows in the first {k}"
        for result in report["results"]
    ]
    score = "not measured" if report["recall_at_k"] is None else f"{report['recall_at_k']:.4f}"
    lines.append(
        f"recall@{k}: {score} ({report['queries'] - report['not_run']} of {report['queries']} queries ran, "
        f"{report['answered']} with an expected row in the first {k})"
    )
    return "\n".join(lines)


async def semantic_search(db, query: str, k: int) -> list[dict]:
    """The rows Aria's semantic search returns for ``query``: the route's own code; no access is recorded."""
    from routers.memories import search_memories

    try:
        return (await search_memories(query=query, limit=k, db=db))["memories"]
    except Exception:
        await db.rollback()
        raise


async def _on_the_database(path: Path, k: int | None) -> dict:
    from db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return await evaluate_file(path, lambda query, limit: semantic_search(db, query, limit), k)


def main(argv: list[str] | None = None, search: Search | None = None) -> int:
    """Print the report of one run. 0: every question ran; 1: some did not; 2: no usable set."""
    parser = argparse.ArgumentParser(
        prog="retrieval_eval", description="Recall at k of the semantic search on the evaluation set.",
    )
    parser.add_argument("--set", dest="path", type=Path,
                        help=f"the set to run (default: {EVAL_SET_FILE} under aria_memories/)")
    parser.add_argument("--k", type=int, help=f"rows looked at per question (default: the set's 'k', else {DEFAULT_K})")
    args = parser.parse_args(argv)
    if args.k is not None and args.k < 1:
        parser.error("--k is at least 1")
    path = args.path or eval_set_path()
    try:
        report = asyncio.run(evaluate_file(path, search, args.k) if search else _on_the_database(path, args.k))
    except FileNotFoundError:
        print(f"no evaluation set at {path}")
        return 2
    except ValueError as exc:
        print(f"the evaluation set at {path} cannot be used: {exc}")
        return 2
    print(format_report(report))
    return 1 if report["not_run"] else 0


if __name__ == "__main__":
    sys.exit(main())
