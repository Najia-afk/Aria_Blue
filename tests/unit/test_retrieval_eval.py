"""S-165: the runner scores a synthetic set with a search that needs no model and no database.

The instance's own set is not here: it is a file under aria_memories/ (retrieval_eval.EVAL_SET_FILE).
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

import retrieval_eval

SYNTHETIC = Path(__file__).with_name("retrieval_eval_synthetic.json")
ROWS = [
    {"id": "m1", "content": "quota block ends at the provider reset", "metadata": {}},
    {"id": "m2", "content": "the sprint prompt is a short core with process modules", "metadata": {}},
    {"id": "m3", "content": "souvenir of the december sprint",
     "metadata": {"file_path": "aria_souvenirs/synthetic/SOUVENIR.md"}},
    {"id": "m4", "content": "daily allowance with two protected reserves", "metadata": {}},
    {"id": "m5", "content": "working memory rows are exported then deleted", "metadata": {}},
]


async def by_shared_words(query: str, k: int) -> list[dict]:
    """A search without a model: the rows ordered by the words they share with the question."""
    words = set(query.lower().split())
    return sorted(ROWS, key=lambda row: -len(words & set(row["content"].split())))[:k]


def test_recall_at_k_on_the_synthetic_set():
    report = asyncio.run(retrieval_eval.evaluate_file(SYNTHETIC, by_shared_words))
    assert (report["k"], report["queries"], report["not_run"], report["answered"]) == (2, 4, 0, 4)
    assert {result["id"]: result["recall"] for result in report["results"]} == {
        "quota": 1.0, "souvenir": 1.0, "two-rows": 1.0, "missing": 0.5,
    }
    assert report["recall_at_k"] == 0.875
    assert asyncio.run(retrieval_eval.evaluate_file(SYNTHETIC, by_shared_words, k=1))["recall_at_k"] == 0.75


def test_a_question_whose_search_failed_is_not_run_and_not_scored_as_a_miss():
    async def down_for_one(query: str, k: int) -> list[dict]:
        if "quota" in query:
            raise RuntimeError("a text that could quote a stored value")
        return await by_shared_words(query, k)

    report = asyncio.run(retrieval_eval.evaluate_file(SYNTHETIC, down_for_one))
    assert report["not_run"] == 1 and report["results"][0] == {"id": "quota", "error": "RuntimeError"}
    assert report["recall_at_k"] == round((1 + 1 + 0.5) / 3, 4)

    async def down(query: str, k: int) -> list[dict]:
        raise RuntimeError

    assert asyncio.run(retrieval_eval.evaluate_file(SYNTHETIC, down))["recall_at_k"] is None


def test_the_runner_prints_recall_at_k(capsys):
    assert retrieval_eval.main(["--set", str(SYNTHETIC)], search=by_shared_words) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[0] == "quota: 1 of 1 expected rows in the first 2"
    assert printed[-1] == "recall@2: 0.8750 (4 of 4 queries ran, 4 with an expected row in the first 2)"


def test_the_runner_says_when_there_is_no_usable_set(capsys):
    absent = SYNTHETIC.with_name("no_such_set.json")
    assert retrieval_eval.main(["--set", str(absent)], search=by_shared_words) == 2
    assert capsys.readouterr().out.startswith("no evaluation set at ")
    with pytest.raises(ValueError, match="query 1 needs"):
        retrieval_eval.check_set({"queries": [{"query": "a question without expected rows"}]})


def test_the_instance_set_is_a_file_under_the_artifact_root_that_aria_can_write():
    from routers import artifacts

    assert Path(retrieval_eval.EVAL_SET_FILE).parts[0] in artifacts.ALLOWED_CATEGORIES
    assert retrieval_eval.eval_set_path() == artifacts._storage_root() / retrieval_eval.EVAL_SET_FILE
