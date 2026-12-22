"""Source-linked retrieval experiments over fabricated records only."""
import asyncio

import pytest
import retrieval_eval

from tests.unit.synthetic_source_retrieval import (
    Link,
    Source,
    evidence_span_recall,
    search,
    search_report,
    simulate_archive,
    simulate_delete,
)

SOURCES = [
    Source("conversation", "chat-1", "r1", "a", "internal", "Launch plan is ready.",
           recorded_at="2026-01-01T12:00:00Z"),
    Source("souvenir", "souvenir-1", "r1", "a", "internal", "Launch plan is ready."),
    Source("goal", "goal-1", "r2", "a", "internal", "Prepare launch checklist."),
    Source("ticket", "ticket-1", "r1", "a", "internal", "Repair the launch checklist."),
    Source("lesson", "lesson-1", "r1", "a", "internal", "Review the checklist after launch."),
    Source("knowledge", "kg-1", "r1", "a", "internal", "Launch depends on review."),
    Source("conversation", "private-1", "r1", "a", "personal", "Secret launch plan."),
    Source("conversation", "other-owner", "r1", "b", "internal", "Secret launch plan."),
    Source("conversation", "deleted-1", "r1", "a", "internal", "Secret launch plan.", deleted=True),
    Source("goal", "goal-1", "r1", "a", "internal", "Old launch checklist.", current=False),
    Source("conversation", "chat-3", "r1", "a", "internal", "Garden notes after rainfall."),
    Source("souvenir", "souvenir-2", "r1", "a", "internal", "Garden visit near the river."),
    Source("goal", "goal-2", "r1", "a", "internal", "Plant herbs in the garden."),
    Source("ticket", "ticket-2", "r1", "a", "internal", "Repair the garden gate."),
    Source("lesson", "lesson-2", "r1", "a", "internal", "Water herbs in dry weather."),
    Source("knowledge", "kg-2", "r1", "a", "internal", "Herbs are plants.", evidence_status="inferred"),
    Source("event", "event-2", "r1", "a", "internal", "Garden visit on Tuesday.",
           recorded_at="2026-02-03T09:00:00Z", evidence_status="observed"),
    Source("sentiment", "sentiment-2", "r1", "a", "internal", "A positive signal about the garden.",
           recorded_at="2026-02-03T09:01:00Z", evidence_status="derived", method="fixture-label"),
    Source("conversation", "private-2", "r1", "a", "personal", "Private garden journal."),
    Source("ticket", "other-ticket", "r1", "b", "internal", "Other owner's garden ticket."),
]


def _search(query, **kwargs):
    return search(SOURCES, query, owner="a", readable_classes={"internal"}, **kwargs)


def test_distinct_equal_text_retains_distinct_stable_source_citations():
    rows = _search("launch plan", limit=10)
    assert [(row["kind"], row["source_id"], row["revision"]) for row in rows[:2]] == [
        ("conversation", "chat-1", "r1"), ("souvenir", "souvenir-1", "r1"),
    ]
    assert rows[0]["quote"] == rows[1]["quote"] == "Launch plan is ready."
    assert rows[0]["id"] != rows[1]["id"]
    assert rows[0]["recorded_at"] == "2026-01-01T12:00:00Z" and rows[1]["recorded_at"] is None
    assert rows == _search("launch plan", limit=10)


def test_source_ids_are_owner_namespaced_and_eligible_duplicate_keys_fail():
    a = Source("conversation", "same", "r1", "owner-a", "internal", "Shared synthetic text.")
    b = Source("conversation", "same", "r1", "owner-b", "internal", "Shared synthetic text.")
    a_result = search([a, b], "synthetic", owner="owner-a", readable_classes={"internal"})[0]
    b_result = search([a, b], "synthetic", owner="owner-b", readable_classes={"internal"})[0]
    assert a_result["id"] != b_result["id"]
    assert "owner-a" not in a_result["id"] and "owner-b" not in b_result["id"]
    assert "owner" not in a_result and "owner" not in b_result
    conflicting = Source("conversation", "same", "r1", "owner-a", "internal", "Different text.")
    with pytest.raises(ValueError, match="duplicate eligible synthetic source identity"):
        search([a, conflicting], "synthetic", owner="owner-a", readable_classes={"internal"})
    assert search([a, b, b], "synthetic", owner="owner-a", readable_classes={"internal"}) == [a_result]


def test_query_match_crossing_chunk_boundary_is_returned_with_exact_quote():
    source = Source("conversation", "boundary", "r1", "a", "internal", "xxxxxlaunch")
    rows = search([source], "launch", owner="a", readable_classes={"internal"}, chunk_size=8)
    assert len(rows) == 1
    assert "launch" in rows[0]["quote"]
    assert source.text[rows[0]["start"]:rows[0]["end"]] == rows[0]["quote"]


def test_evidence_span_recall_does_not_count_an_irrelevant_span_of_the_same_source():
    expected = [{"kind": "conversation", "source_id": "chat", "revision": "r1", "start": 10, "end": 16}]
    irrelevant = [{"kind": "conversation", "source_id": "chat", "revision": "r1", "start": 0, "end": 9}]
    partial = [{**irrelevant[0], "start": 10, "end": 15}]
    relevant = [{**irrelevant[0], "start": 8, "end": 18}]

    async def lookup(_query, _limit):
        return irrelevant

    source_only = [{"id": "q", "query": "evidence", "expected": [
        {"kind": "conversation", "source_id": "chat", "revision": "r1"},
    ]}]
    assert asyncio.run(retrieval_eval.evaluate(source_only, lookup))["recall_at_k"] == 1
    assert evidence_span_recall(irrelevant, expected) == 0
    assert evidence_span_recall(partial, expected) == 0
    assert evidence_span_recall(relevant, expected) == 1
    assert evidence_span_recall([{**relevant[0], "revision": "r2"}], expected) == 0
    with pytest.raises(ValueError, match="nonempty"):
        evidence_span_recall(relevant, [{**expected[0], "end": 10}])
    with pytest.raises(ValueError, match="expected evidence"):
        evidence_span_recall(relevant, [])


def test_synthetic_scope_and_deleted_or_old_revisions_are_excluded():
    assert _search("secret") == []
    rows = _search("launch", limit=20)
    assert len(rows) == 6
    assert {row["source_id"] for row in rows} == {
        "chat-1", "souvenir-1", "goal-1", "ticket-1", "lesson-1", "kg-1",
    }
    assert [(row["revision"]) for row in rows if row["source_id"] == "goal-1"] == ["r2"]
    personal = search(SOURCES, "secret", owner="a", readable_classes={"personal"})
    assert [row["source_id"] for row in personal] == ["private-1"]


def test_unicode_citations_reconstruct_exact_source_spans():
    source = Source("conversation", "unicode-1", "r1", "a", "internal", "Hi 🧭 café — ready!")
    rows = search([source], "hi café ready", owner="a", readable_classes={"internal"}, chunk_size=10)
    assert [(row["start"], row["end"], row["quote"]) for row in rows] == [
        (0, 10, "Hi 🧭 café "), (10, 18, "— ready!"),
    ]
    assert all(source.text[row["start"]:row["end"]] == row["quote"] for row in rows)


def test_twenty_fixtures_return_only_resolvable_visible_source_spans():
    assert len(SOURCES) == 20
    documents = {(source.kind, source.source_id, source.revision): source for source in SOURCES}
    for query in ("launch", "garden", "herbs", "signal"):
        rows = _search(query, limit=20)
        assert rows == _search(query, limit=20)
        for row in rows:
            source = documents[(row["kind"], row["source_id"], row["revision"])]
            assert source.owner == "a" and source.sensitivity == "internal" and not source.deleted and source.current
            assert row["scope"] == source.sensitivity and row["evidence_status"] == source.evidence_status
            assert source.text[row["start"]:row["end"]] == row["quote"]
    sentiment = next(row for row in _search("signal") if row["kind"] == "sentiment")
    assert sentiment["evidence_status"] == "derived" and sentiment["recorded_at"] == "2026-02-03T09:01:00Z"
    assert sentiment["method"] == "fixture-label"


def test_synthetic_search_distinguishes_unsupported_and_empty():
    options = {"owner": "a", "readable_classes": {"internal"}}
    incomplete = search_report(
        SOURCES, "launch", requested_kinds={"conversation", "archive_semantic"}, **options,
    )
    assert incomplete["incomplete"] and incomplete["not_searched"] == ["archive_semantic"]
    assert [row["source_id"] for row in incomplete["results"]] == ["chat-1"]
    empty = search_report(SOURCES, "unrelatedword", requested_kinds={"conversation"}, **options)
    assert empty == {
        "results": [], "not_searched": [], "incomplete": False,
        "truncated": False, "coverage": "synthetic fixtures only",
    }
    truncated = search_report(SOURCES, "launch", requested_kinds={"goal", "ticket"}, limit=1, **options)
    assert truncated["truncated"] and len(truncated["results"]) == 1


def test_synthetic_time_and_sentiment_links_identify_inferred_relations():
    event = Source("event", "event-1", "r1", "a", "internal", "Meeting",
                   recorded_at="2026-01-02T09:00:00Z")
    sentiment = Source("sentiment", "sentiment-1", "r1", "a", "internal", "Positive signal")
    withheld = Source("sentiment", "hidden-1", "r1", "b", "internal", "Hidden signal")
    deleted = Source("event", "deleted-1", "r1", "a", "internal", "Deleted event", deleted=True)
    chat = Source("conversation", "chat-2", "r1", "a", "internal", "Meeting notes",
                  links=(Link(event.key, "occurred_at", inferred=False),
                         Link(sentiment.key, "sentiment_signal", inferred=True),
                         Link(event.key, "association", inferred=None),
                         Link(withheld.key, "sentiment_signal", inferred=True),
                         Link(deleted.key, "occurred_at", inferred=False)))
    sources = [event, sentiment, withheld, deleted, chat]
    rows = search(sources, "notes", owner="a", readable_classes={"internal"})
    assert rows[0]["links"] == [
        {"kind": "event", "source_id": "event-1", "revision": "r1", "relation": "occurred_at", "inferred": False},
        {"kind": "sentiment", "source_id": "sentiment-1", "revision": "r1",
         "relation": "sentiment_signal", "inferred": True},
        {"kind": "event", "source_id": "event-1", "revision": "r1", "relation": "association", "inferred": None},
    ]
    report = search_report(
        sources, "notes", owner="a", readable_classes={"internal"}, requested_kinds={"conversation"},
    )
    assert not report["incomplete"]
    assert report["results"][0]["links"] == rows[0]["links"]


def test_synthetic_archive_retains_and_delete_removes_only_proven_links():
    message = Source("conversation", "m1", "r2", "a", "internal", "Conversation")
    copied = Source("copy", "c1", "r1", "a", "internal", "Conversation", proven_source=message.key)
    sentiment = Source("sentiment", "s1", "r1", "a", "internal", "Synthetic signal", proven_source=message.key)
    ambiguous = Source("copy", "legacy", "r1", "a", "internal", "Conversation")
    related = Source("knowledge", "kg-related", "r1", "a", "internal", "Conversation", proven_source=message.key)
    older = Source("copy", "older", "r1", "a", "internal", "Conversation",
                   proven_source=("conversation", "m1", "r1", "a"))
    sources = [message, copied, sentiment, ambiguous, related, older]
    archived = simulate_archive(sources, message.key)
    assert archived[0].archived and archived[1:] == sources[1:]
    archived_rows = search(archived, "Conversation", owner="a", readable_classes={"internal"}, limit=10)
    assert next(row for row in archived_rows if row["source_id"] == "m1")["archived"]
    remaining = simulate_delete(sources, message.key)
    assert remaining == [ambiguous, related, older]
    rows = search(remaining, "Conversation", owner="a", readable_classes={"internal"}, limit=10)
    assert {row["source_id"] for row in rows} == {"legacy", "kg-related", "older"}
    with pytest.raises(ValueError):
        simulate_delete(sources, ("conversation", "m1", "unknown", "a"))


def test_existing_evaluator_can_score_linked_sources_and_reports_failures():
    queries = [
        {"id": "conversation", "query": "launch plan", "expected": [
            {"kind": "conversation", "source_id": "chat-1", "revision": "r1"},
            {"kind": "souvenir", "source_id": "souvenir-1", "revision": "r1"},
        ]},
        {"id": "work", "query": "launch checklist", "expected": [
            {"kind": "goal", "source_id": "goal-1", "revision": "r2"},
            {"kind": "ticket", "source_id": "ticket-1", "revision": "r1"},
        ]},
        {"id": "outage", "query": "simulate failure", "expected": ["not-returned"]},
    ]

    async def lookup(query, limit):
        if query == "simulate failure":
            raise RuntimeError("synthetic private detail")
        return _search(query, limit=limit)

    report = asyncio.run(retrieval_eval.evaluate(queries, lookup, k=5))
    assert report["not_run"] == 1
    assert report["results"][-1] == {"id": "outage", "error": "RuntimeError"}
    assert report["recall_at_k"] == 1.0
    expected_spans = [
        {"kind": "conversation", "source_id": "chat-1", "revision": "r1", "start": 0, "end": 11},
        {"kind": "souvenir", "source_id": "souvenir-1", "revision": "r1", "start": 0, "end": 11},
    ]
    assert evidence_span_recall(_search("launch plan", limit=5), expected_spans) == 1.0
    assert _search("unrelatedword") == []
    with pytest.raises(ValueError):
        _search("launch", chunk_size=0)
