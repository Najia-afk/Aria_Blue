from scripts.generate_litellm_config import generate_model_list


def test_model_routes_use_the_catalog_api_base_without_provider_name_inference():
    entries = generate_model_list({
        "models": {
            "mlx_embedding": {
                "provider": "litellm",
                "litellm": {
                    "model": "openai/vendor/embedding",
                    "api_base": "os.environ/CUSTOM_MLX_BASE",
                },
            },
            "ollama_embedding": {
                "provider": "litellm",
                "litellm": {
                    "model": "ollama/vendor/embedding",
                    "api_base": "os.environ/CUSTOM_OLLAMA_BASE",
                },
            },
            "provider_default": {
                "provider": "litellm",
                "litellm": {"model": "openai/vendor/default"},
            },
        }
    })

    params = {entry["model_name"]: entry["litellm_params"] for entry in entries}
    assert params["mlx_embedding"]["api_base"] == "os.environ/CUSTOM_MLX_BASE"
    assert params["ollama_embedding"]["api_base"] == "os.environ/CUSTOM_OLLAMA_BASE"
    assert "api_base" not in params["provider_default"]
