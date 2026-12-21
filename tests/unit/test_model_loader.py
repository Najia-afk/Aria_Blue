from __future__ import annotations

import tokenize
from pathlib import Path

import pytest
import yaml

from aria_models.loader import (
    get_embedding_dimensions,
    get_embedding_model,
    get_embedding_prompt,
    get_embedding_space,
    get_model_display_name,
    get_task_model,
    load_catalog,
    normalize_temperature,
    validate_models,
)


def test_model_display_name_prefers_provider_answer_then_catalog():
    catalog = {
        "models": {"openrouter_free": {"name": "Configured Free Router"}},
        "providers": {"openrouter": {"name": "Configured Provider", "provider_label": "openrouter"}},
    }

    assert get_model_display_name(
        "openrouter_free", "vendor/selected-model", "openrouter", catalog
    ) == "vendor/selected-model"
    assert get_model_display_name("openrouter_free", None, "openrouter", catalog) == "Configured Free Router"
    assert get_model_display_name("retired-model", None, "openrouter", catalog) == "Configured Provider"
    assert get_model_display_name("unknown-model", None, None, catalog) == "unknown-model"


def test_normalize_temperature_for_kimi_forces_one():
    catalog = {"models": {"kimi": {"provider_label": "moonshot"}}}
    assert normalize_temperature("kimi", 0.3, catalog) == 1.0


def test_normalize_temperature_for_non_moonshot_model_preserves_value():
    assert normalize_temperature("sentiment_local", 0.3) == 0.3


def test_mlx_is_reserved_for_sentiment_routing():
    catalog = load_catalog()
    mlx = catalog["models"]["sentiment_local"]

    assert catalog["routing"]["primary"] == "litellm/openrouter_free"
    assert catalog["tasks"]["sentiment"] == "sentiment_local"
    assert catalog["profiles"]["sentiment"]["model"] == "sentiment_local"
    assert "litellm/sentiment_local" not in catalog["routing"]["fallbacks"]
    assert set(mlx["profiles"]) == {"sentiment"}
    assert all(
        "sentiment_local" not in models
        for models in catalog["criteria"]["use_cases"].values()
    )


def test_general_routing_uses_free_models_only():
    catalog = load_catalog()
    models = catalog["models"]

    assert models["openrouter_free"]["litellm"]["model"] == "openrouter/openrouter/free"
    assert "openrouter_free_fallback" not in models
    assert "ollama_sentiment" not in models
    assert "ollama_embedding" not in models
    assert "kimi" not in models
    assert catalog["routing"]["fallbacks"] == []
    assert catalog["tasks"]["primary"] == "openrouter_free"
    assert catalog["tasks"]["conversation_summary"] == "openrouter_free"
    assert "data" in models["openrouter_free"]["focus_for"]
    assert "trader" in models["openrouter_free"]["focus_for"]
    assert "moonshot_default" not in catalog["tasks"]
    assert all(
        models[model_id.split("/", 1)[1]]["tier"] == "free"
        for model_id in catalog["routing"].get("fallbacks", [])
    )

@pytest.mark.asyncio
async def test_moonshot_is_unavailable_without_a_configured_model(monkeypatch):
    from aria_skills.base import SkillConfig, SkillStatus
    from aria_skills.moonshot import MoonshotSkill
    import aria_skills.moonshot as moonshot

    monkeypatch.setenv("MOONSHOT_API_KEY", "test-key")
    monkeypatch.setattr(moonshot, "_DEFAULT_MOONSHOT_MODEL", "")
    skill = MoonshotSkill(SkillConfig(name="moonshot", config={}))
    assert not await skill.initialize()
    assert skill._status == SkillStatus.UNAVAILABLE

@pytest.mark.asyncio
async def test_ollama_is_unavailable_without_a_configured_model(monkeypatch):
    from aria_skills.base import SkillConfig, SkillStatus
    from aria_skills.ollama import OllamaSkill
    import aria_skills.ollama as ollama

    monkeypatch.setattr(ollama, "_DEFAULT_OLLAMA_MODEL", "")
    skill = OllamaSkill(SkillConfig(name="ollama", config={}))
    assert not await skill.initialize()
    assert skill._status == SkillStatus.UNAVAILABLE


def test_embedding_dimensions_come_from_the_catalog():
    catalog = load_catalog()
    assert get_embedding_dimensions() == catalog["models"][get_embedding_model()]["dimensions"]
    assert get_embedding_dimensions({"tasks": {"embedding": "e"}, "models": {"e": {"dimensions": 4}}}) == 4
    with pytest.raises(ValueError, match="dimensions"):
        get_embedding_dimensions({"tasks": {"embedding": "e"}, "models": {"e": {}}})


def test_embedding_prompt_and_vector_space_are_catalog_owned():
    catalog = load_catalog()

    assert get_embedding_prompt("query", catalog) == "task: search result | query: "
    assert get_embedding_prompt("document", catalog) == "title: none | text: "
    assert get_embedding_prompt("similarity", catalog) == "task: sentence similarity | query: "
    assert get_embedding_space(catalog) == "embeddinggemma-2-4bit-768d-v1"


def test_configured_task_model_overrides_the_derived_task():
    catalog = {
        "task_models": {"embedding": "ollama_embedding"},
        "tasks": {"embedding": "embedding"},
        "models": {"embedding": {}, "ollama_embedding": {}},
    }

    assert get_task_model("embedding", catalog) == "ollama_embedding"


def test_catalog_validation_rejects_task_model_without_task_support(tmp_path):
    catalog = {
        "schema_version": 5,
        "models": {
            "wrong_model": {"tier": "local", "tasks": ["sentiment"]},
        },
        "task_models": {"embedding": "wrong_model"},
    }
    path = tmp_path / "models.yaml"
    path.write_text(yaml.safe_dump(catalog), encoding="utf-8")

    assert any("does not support task 'embedding'" in error for error in validate_models(path))


def test_catalog_model_and_task_selection_are_valid():
    assert validate_models() == []


def test_no_python_source_types_an_embedding_dimension():
    """G8 (R11-09): 768 and 1536 are stated in the catalog; Python reads get_embedding_dimensions()."""
    root = Path(__file__).resolve().parents[2]
    typed = []
    for package in ("aria_agents", "aria_engine", "aria_mind", "aria_models", "aria_skills", "scripts", "src"):
        for path in sorted((root / package).rglob("*.py")):
            try:
                with tokenize.open(path) as source:
                    typed += [
                        f"{path.relative_to(root)}:{token.start[0]}"
                        for token in tokenize.generate_tokens(source.readline)
                        if token.type == tokenize.NUMBER and token.string in ("768", "1536")
                    ]
            except (SyntaxError, tokenize.TokenError):
                continue
    assert typed == []
