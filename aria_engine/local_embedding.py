"""Resolve and call a verified local OpenAI-compatible embedding route."""
from urllib.parse import urlparse

import httpx

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "host.docker.internal", "ollama"})


def check_local_route(payload: dict, alias: str, expected_model: str) -> tuple[str, str]:
    matches = [row for row in payload.get("data", []) if row.get("model_name") == alias]
    if len(matches) != 1:
        raise ValueError(f"embedding alias {alias!r} must have exactly one gateway route")
    params = matches[0].get("litellm_params") or {}
    base = urlparse(params.get("api_base") or "")
    if (
        params.get("model") != expected_model
        or not expected_model.startswith("openai/")
        or base.scheme not in {"http", "https"}
        or base.hostname not in LOCAL_HOSTS
        or base.username is not None
        or base.password is not None
        or base.query
        or base.fragment
    ):
        raise ValueError("the configured embedding route is not the expected local model")
    return base.geturl(), expected_model.removeprefix("openai/")


async def resolve_local_embedding_endpoint() -> tuple[str, str]:
    from aria_engine.embeddings import LITELLM_KEY, LITELLM_URL
    from aria_models.loader import get_embedding_model, get_model_entry

    alias = get_embedding_model()
    model = (get_model_entry(alias) or {}).get("litellm", {}).get("model")
    if not isinstance(model, str) or not model:
        raise ValueError("the embedding catalog does not declare a model")
    async with httpx.AsyncClient(timeout=10, trust_env=False) as client:
        response = await client.get(
            f"{LITELLM_URL}/model/info", headers={"Authorization": f"Bearer {LITELLM_KEY}"}
        )
        response.raise_for_status()
        return check_local_route(response.json(), alias, model)


async def embed_locally(text: str, *, purpose: str) -> list[float]:
    from aria_engine.embeddings import _request

    endpoint = await resolve_local_embedding_endpoint()
    return await _request(text, timeout=30, purpose=purpose, direct_endpoint=endpoint)
