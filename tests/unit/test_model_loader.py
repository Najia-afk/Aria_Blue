from __future__ import annotations

import tokenize
from pathlib import Path

import pytest

from aria_models.loader import get_embedding_dimensions, get_embedding_model, load_catalog, normalize_temperature


def test_normalize_temperature_for_kimi_forces_one():
    assert normalize_temperature("kimi", 0.3) == 1.0


def test_normalize_temperature_for_non_moonshot_model_preserves_value():
    assert normalize_temperature("qwen3.5_mlx", 0.3) == 0.3


def test_mlx_is_reserved_for_sentiment_routing():
    catalog = load_catalog()
    mlx = catalog["models"]["qwen3.5_mlx"]

    assert catalog["routing"]["primary"] == "litellm/trinity"
    assert catalog["tasks"]["sentiment"] == "qwen3.5_mlx"
    assert catalog["profiles"]["sentiment"]["model"] == "qwen3.5_mlx"
    assert "litellm/qwen3.5_mlx" not in catalog["routing"]["fallbacks"]
    assert set(mlx["profiles"]) == {"sentiment"}
    assert all(
        "qwen3.5_mlx" not in models
        for models in catalog["criteria"]["use_cases"].values()
    )


def test_general_routing_uses_free_models_only():
    catalog = load_catalog()
    models = catalog["models"]

    assert models["trinity"]["litellm"]["model"] == "openrouter/openrouter/free"
    backup_route = models["trinity_backup"]["litellm"]["model"]
    assert backup_route.startswith("openrouter/")
    assert backup_route.endswith(":free")
    assert catalog["tasks"]["primary"] == "trinity"
    assert catalog["tasks"]["conversation_summary"] == "trinity"
    assert "data" in models["trinity"]["focus_for"]
    assert "trader" in models["trinity"]["focus_for"]
    assert "fallback_order" not in models["kimi"]
    assert catalog["tasks"]["moonshot_default"] == "kimi"
    assert all(
        models[model_id.split("/", 1)[1]]["tier"] == "free"
        for model_id in catalog["routing"].get("fallbacks", [])
    )


def test_embedding_dimensions_come_from_the_catalog():
    catalog = load_catalog()
    assert get_embedding_dimensions() == catalog["models"][get_embedding_model()]["dimensions"]
    assert get_embedding_dimensions({"tasks": {"embedding": "e"}, "models": {"e": {"dimensions": 4}}}) == 4
    with pytest.raises(ValueError, match="dimensions"):
        get_embedding_dimensions({"tasks": {"embedding": "e"}, "models": {"e": {}}})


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
