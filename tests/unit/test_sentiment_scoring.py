"""S-241: the reference vote decides only above a calibrated threshold, its lookup is authenticated,
only messages a person wrote are scored, and the threshold is calibrated with a share held out."""
from __future__ import annotations

import asyncio
import sys
from unittest.mock import MagicMock

import pytest

import aria_skills.api_client as api_client_module
import sentiment_calibration
from aria_models.loader import get_sentiment_settings, load_catalog
from aria_skills.base import SkillResult
from aria_skills.sentiment_analysis import EmbeddingSentimentClassifier
from deps import SESSION_STARTER_KEY
from sentiment_scoring import STARTED_BY_A_TURN, scoring_steps, session_origin, status


def _ref(similarity: float, valence: float, emotion: str = "neutral") -> dict:
    return {"similarity": similarity, "metadata": {"valence": valence, "primary_emotion": emotion}}


def _classifier(**kwargs) -> EmbeddingSentimentClassifier:
    classifier = EmbeddingSentimentClassifier(**kwargs)

    async def embed(text):
        return [0.1, 0.2]

    classifier._embed = embed
    return classifier


def _lookup(asked: list, refs: list):
    async def lookup(embedding, top_k, category):
        asked.append((top_k, category))
        return refs

    return lookup


def test_without_a_calibrated_threshold_the_references_decide_nothing():
    asked: list = []
    classifier = _classifier(reference_lookup=_lookup(asked, [_ref(0.99, 0.9, "happy")]))
    assert get_sentiment_settings()["min_similarity"] is None
    assert asyncio.run(classifier.classify("I love this")) is None
    assert asked == []


def test_a_calibrated_classifier_decides_only_what_is_near_enough():
    asked: list = []
    lookup = _lookup(asked, [_ref(0.9, 0.8, "happy"), _ref(0.6, -0.9, "angry")])
    settings = get_sentiment_settings()
    near = asyncio.run(_classifier(reference_lookup=lookup, min_similarity=0.8).classify("I love this"))
    assert (near.valence, near.primary_emotion) == (0.8, "happy")
    assert asked == [(settings["top_k"], settings["reference_category"])]
    assert asyncio.run(_classifier(reference_lookup=lookup, min_similarity=0.95).classify("I love this")) is None


def test_the_skill_asks_through_api_client_and_a_refusal_is_not_read_as_no_references(monkeypatch):
    answers = iter([SkillResult.ok({"memories": [_ref(0.9, 0.8, "happy")]}), SkillResult.fail("401 Unauthorized")])
    asked: list = []

    class Api:
        async def search_memories_by_vector(self, embedding, limit=5, category=None):
            asked.append((limit, category))
            return next(answers)

    async def get_api_client():
        return Api()

    monkeypatch.setattr(api_client_module, "get_api_client", get_api_client)
    classifier = _classifier(min_similarity=0.8)
    settings = get_sentiment_settings()
    assert asyncio.run(classifier.classify("I love this")).primary_emotion == "happy"
    assert asked == [(settings["top_k"], settings["reference_category"])]
    with pytest.raises(RuntimeError, match="401"):
        asyncio.run(classifier.classify("I love this"))


@pytest.mark.parametrize("session_type, metadata, origin", [
    ("interactive", {}, "interactive"),
    ("cron", {"request_class": "agent"}, "cron"),
    ("interactive", {SESSION_STARTER_KEY: "a-session"}, STARTED_BY_A_TURN),
    (None, None, None),
])
def test_the_origin_of_a_session_is_its_type_unless_a_turn_started_it(session_type, metadata, origin):
    assert session_origin(session_type, metadata) == origin


@pytest.fixture()
def autoscorer(monkeypatch):
    """The scorer over the real ORM: the conftest of this directory replaces ``db`` with a stub."""
    for name in list(sys.modules):
        stubbed = name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock)
        if stubbed or name in ("sentiment_autoscorer", "sentiment_scoring"):
            monkeypatch.delitem(sys.modules, name)
    import sentiment_autoscorer

    return sentiment_autoscorer


def test_only_user_messages_of_a_session_a_person_writes_in_are_selected(autoscorer):
    sql = str(autoscorer._unscored(["interactive"], 10).compile(compile_kwargs={"literal_binds": True}))
    assert "session_messages.role = 'user'" in sql
    assert "session_messages.session_origin IN ('interactive')" in sql
    assert STARTED_BY_A_TURN not in get_sentiment_settings()["people_origins"]


@pytest.mark.parametrize("method, threshold, fallback, steps", [
    ("auto", None, "llm", ["llm", "lexicon"]),
    ("auto", 0.8, "llm", ["semantic", "llm", "lexicon"]),
    ("auto", 0.8, "lexicon", ["semantic", "lexicon"]),
    ("semantic", None, "llm", ["lexicon"]),
    ("llm", 0.8, "lexicon", ["llm", "lexicon"]),
    ("lexicon", 0.8, "llm", ["lexicon"]),
])
def test_the_steps_follow_the_method_the_threshold_and_the_fallback_of_the_catalog(method, threshold, fallback, steps):
    assert scoring_steps(method, {"min_similarity": threshold, "fallback": fallback}) == steps


def test_the_status_names_the_fallback_and_its_model_from_the_catalog():
    shown = status()
    assert shown["steps"] == ["llm", "lexicon"] and shown["semantic"]["calibrated"] is False
    assert shown["fallback"] == {"kind": "llm", "model": load_catalog()["profiles"]["sentiment"]["model"]}
    assert shown["scored"] == {"role": "user", "session_origins": get_sentiment_settings()["people_origins"]}


def _scored(count: int, wrong_every: int, wrong_similarity: float) -> list[dict]:
    """Rows the model scored; every ``wrong_every``-th has only a reference that says the opposite."""
    model = [("positive", 0.8, 0.7), ("negative", -0.8, -0.7), ("neutral", 0.0, 0.05)]
    rows = []
    for i in range(count):
        label, valence, reference = model[i % 3]
        wrong = i % wrong_every == 0
        refs = [_ref(wrong_similarity, -0.9 if valence >= 0 else 0.9)] if wrong else [_ref(0.9, reference)]
        rows.append({"id": f"m{i}", "label": label, "valence": valence, "text": "x" * 500, "refs": refs})
    return rows


def test_the_threshold_is_chosen_on_one_share_and_checked_on_the_share_held_out():
    spec = get_sentiment_settings()["calibration"]
    rows = _scored(300, wrong_every=10, wrong_similarity=0.6)
    report = sentiment_calibration.calibrate(rows, spec)
    held = [row for row in rows if sentiment_calibration.is_held_out(row["id"], spec["holdout_share"])]
    assert 0 < len(held) < len(rows)
    assert (report["held_out"]["rows"], report["calibration"]["rows"]) == (len(held), len(rows) - len(held))
    assert report["threshold"] == 0.62  # the lowest candidate above the references that say the opposite
    assert report["held_out"]["label_agreement"] == 1.0 and 0 < report["held_out"]["undecided_share"] <= 0.2
    assert report["passed"] is True and report["disagreements"] == []


def test_references_that_contradict_the_model_fail_the_check_and_are_listed_to_read():
    spec = get_sentiment_settings()["calibration"]
    report = sentiment_calibration.calibrate(_scored(300, wrong_every=2, wrong_similarity=0.95), spec)
    assert report["threshold"] is not None and report["passed"] is False
    assert 0 < len(report["disagreements"]) <= spec["hand_check"]
    assert len(report["disagreements"][0]["text"]) == sentiment_calibration.SNIPPET_CHARS


def test_no_threshold_is_proposed_when_the_references_can_decide_too_little():
    spec = get_sentiment_settings()["calibration"]
    report = sentiment_calibration.calibrate(_scored(300, wrong_every=1, wrong_similarity=0.3), spec)
    assert report["threshold"] is None and report["passed"] is False
