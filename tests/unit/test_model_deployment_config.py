from deploy.templates.render import _mlx_model_from_catalog


def test_render_uses_selected_model_ids_from_catalog(tmp_path):
    models_dir = tmp_path / "aria_models"
    models_dir.mkdir()
    (models_dir / "models.yaml").write_text(
        """\
task_models:
  sentiment: local_sentiment
  embedding: local_embedding
models:
  local_sentiment:
    tasks: [sentiment]
    provider_label: local/mlx
    litellm:
      model: openai/vendor/sentiment
  local_embedding:
    tasks: [embedding]
    provider_label: local/mlx
    litellm:
      model: openai/vendor/embedding
""",
        encoding="utf-8",
    )

    assert _mlx_model_from_catalog(tmp_path, "sentiment") == "vendor/sentiment"
    assert _mlx_model_from_catalog(tmp_path, "embedding") == "vendor/embedding"
