import hashlib

import pytest

from scripts.reembed_vectors import _purpose_for, _replacement_metadata, _sentiment_input, main


def test_reembedding_uses_similarity_only_for_the_configured_reference_category():
    assert _purpose_for("sentiment_reference", "sentiment_reference") == "similarity"
    assert _purpose_for("general", "sentiment_reference") == "document"


def test_reembedding_metadata_preserves_existing_fields_and_marks_the_new_space():
    updated = _replacement_metadata(
        {"source": "seed", "embedding_space": "old"},
        model="embedding",
        space="new",
        dimensions=768,
        content_hash="abc",
        audit_name="backup.jsonl",
    )

    assert updated["source"] == "seed"
    assert updated["embedding_space"] == "new"
    assert updated["embedding_model"] == "embedding"
    assert updated["embedding_dimensions"] == 768
    assert updated["embedding_reembed_audit"] == "backup.jsonl"


def test_reembedding_apply_requires_an_audit_path():
    with pytest.raises(SystemExit) as exc_info:
        main(["--apply"])

    assert exc_info.value.code == 2


def test_sentiment_reembedding_recovers_the_original_message_not_its_summary():
    text = "An original message"
    metadata = {
        "origin": {"text_sha1": hashlib.sha1(text.encode()).hexdigest()},
        "text_snippet": text,
    }

    assert _sentiment_input(metadata, ["  An  original message  "]) == text


def test_sentiment_reembedding_accepts_a_hash_of_the_original_untrimmed_message():
    raw = "  An  original message  "
    metadata = {
        "origin": {"text_sha1": hashlib.sha1(raw.encode()).hexdigest()},
        "text_snippet": "An original message",
    }

    assert _sentiment_input(metadata, [raw]) == "An original message"


@pytest.mark.parametrize("metadata,candidates", [
    ({}, ["message"]),
    ({"origin": {"text_sha1": "missing"}, "text_snippet": "message"}, ["message"]),
])
def test_sentiment_reembedding_refuses_unrecoverable_original_input(metadata, candidates):
    with pytest.raises(ValueError):
        _sentiment_input(metadata, candidates)
