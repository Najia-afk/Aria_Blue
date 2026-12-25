"""The three layers of the model catalog: the file, the setup of the installation, what the app changed."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from aria_engine import catalog_overlay
from aria_models import loader

SETUPS = list(loader.list_setups())


@pytest.fixture
def catalog(monkeypatch):
    """catalog(setup, overlay, **env) -> the catalog in force; the process is left as it was."""
    def read(setup="", overlay=None, **env):
        monkeypatch.setenv("ARIA_MODEL_SETUP", setup)
        monkeypatch.delenv("OPEN_ROUTER_KEY", raising=False)
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        loader._cache.clear()
        loader.set_overlay(overlay)
        return loader.reload_models()

    yield read
    monkeypatch.undo()
    loader.set_overlay(None)
    loader.reload_models()


def _row(model_id, **fields):
    return SimpleNamespace(**{
        "id": model_id, "name": model_id, "provider": "own", "tier": "local", "reasoning": False, "vision": False, "tool_calling": True,
        "input_types": ["text"], "context_window": 8192, "max_tokens": 1024, "cost_input": 0, "cost_output": 0, "cost_cache_read": 0,
        "litellm_model": "openai/mine", "litellm_api_base": "http://host:1/v1", "litellm_api_key": None, "route_skill": None,
        "aliases": [], "enabled": True, "app_managed": True, "extra": {catalog_overlay.ADDED: True}, **fields})


@pytest.mark.parametrize("setup", SETUPS)
def test_every_setup_gives_a_whole_catalog(catalog, setup):
    known = catalog(setup, OPEN_ROUTER_KEY="k", STRATA_API_KEY="k")
    primary = known["models"][loader.get_primary_model()]
    assert primary["tool_calling"] is True and known["routing"]["primary"] == f"litellm/{loader.get_primary_model()}"
    # What the code asks the catalog for is there whoever does the work.
    for task in ("conversation_summary", "memory_compression", "focus_classify"):
        assert loader.get_task_model(task) == loader.get_primary_model()
    assert {"routing", "analysis", "sentiment", "embedding"} <= set(known["profiles"])
    assert known["profiles"]["sentiment"]["model"] == loader.get_task_model("sentiment")
    assert loader.get_embedding_dimensions() and loader.get_embedding_space() and loader.get_embedding_prompt("query")
    assert loader.get_primary_model() not in [m.split("/", 1)[1] for m in known["routing"]["fallbacks"]]


def test_no_setup_named_is_the_catalog_as_it_was_before_there_were_setups(catalog):
    known = catalog("")
    assert set(known["models"]) == {"sentiment_local", "embedding", "openrouter_free"} and known["routing"]["fallbacks"] == []


def test_a_cloud_fallback_is_only_there_with_its_key(catalog):
    assert catalog("strata")["routing"]["fallbacks"] == []
    assert catalog("strata", OPEN_ROUTER_KEY="k")["routing"]["fallbacks"] == ["litellm/openrouter_free"]


def test_an_unknown_setup_is_said_and_not_replaced(catalog):
    with pytest.raises(ValueError, match="no setup of models.yaml"):
        catalog("mac")


def test_the_owner_chooses_another_main_model_and_an_own_one_gets_a_route_of_its_own(catalog):
    base = catalog("openrouter-ollama", OPEN_ROUTER_KEY="k")["models"]
    overlay = catalog_overlay.build([_row("mine")], {"primary": "mine", "fallbacks": ["openrouter_free"]}, base)
    known = catalog("openrouter-ollama", overlay, OPEN_ROUTER_KEY="k")
    assert loader.get_primary_model() == "mine" == loader.get_task_model("conversation_summary")
    assert known["models"]["mine"]["serviceName"] == "app-mine"
    assert known["routing"]["fallbacks"] == ["litellm/openrouter_free"]
    assert "app-mine" not in str(loader.load_base_catalog()["models"])


def test_when_another_model_steps_in_is_written_once_and_the_owner_changes_it(catalog):
    written = loader.get_routing_config(catalog())
    assert all(written[name] is not None for name in loader.ROUTING_CHOICES) and set(written["stand_in_when"]) <= set(loader.STAND_IN_REASONS)
    chosen = {"stand_in_when": ["key", "quota", "a word nobody knows"], "timeout": 45.0, "retries": 0}
    known = loader.get_routing_config(catalog("", catalog_overlay.build([], chosen, loader.load_base_catalog()["models"])))
    assert (known["stand_in_when"], known["timeout"], known["retries"]) == (["quota", "key"], 45.0, 0)
    assert known["fallbacks"] == written["fallbacks"]


def test_a_choice_whose_model_is_gone_or_off_leaves_the_catalog_standing(catalog):
    catalog("", {"primary": "gone"})
    assert loader.get_primary_model() == "openrouter_free"
    base = loader.load_base_catalog()["models"]
    catalog("", catalog_overlay.build([_row("mine", enabled=False)], {"primary": "mine"}, base))
    assert loader.get_primary_model() == "openrouter_free"


def test_an_edited_catalog_model_keeps_its_route_until_the_route_itself_is_changed(catalog):
    base = catalog("")["models"]
    stated = base["openrouter_free"]["litellm"]
    same = {"litellm_model": stated["model"], "litellm_api_base": None, "litellm_api_key": stated["api_key"], "extra": {}}
    assert "serviceName" not in catalog_overlay.build([_row("openrouter_free", **same)], None, base)["models"]["openrouter_free"]
    moved = catalog_overlay.build([_row("openrouter_free", **{**same, "litellm_model": "openrouter/other"})], None, base)
    assert moved["models"]["openrouter_free"]["serviceName"] == "app-openrouter_free"


def test_an_added_free_model_shares_the_quota_of_its_account_and_a_paid_or_own_one_does_not(catalog):
    base = catalog("")["models"]
    openrouter = {"litellm_model": "openrouter/some/model:free", "litellm_api_base": None}

    def added(**fields):
        return catalog_overlay.build([_row("mine", **fields)], None, base)["models"]["mine"]

    assert added(**openrouter)["retry_policy"]["quota_key"] == "openrouter_free_tier_daily"
    assert added(**openrouter)["provider_label"] == "openrouter"
    assert "retry_policy" not in added(**openrouter, cost_input=1)
    assert "retry_policy" not in added(**openrouter, litellm_api_key="another account")
    assert "retry_policy" not in added()


def test_a_model_that_moved_to_another_server_takes_no_key_and_no_quota_along(catalog):
    base = catalog("", OPEN_ROUTER_KEY="k")["models"]
    moved = _row("openrouter_free", litellm_model="openai/x", litellm_api_base="http://mine:1/v1", litellm_api_key=None, extra={})
    entry = catalog("", catalog_overlay.build([moved], None, base), OPEN_ROUTER_KEY="k")["models"]["openrouter_free"]
    assert entry["litellm"]["api_key"] is None and entry["retry_policy"] == {} and entry["provider_label"] == "own"


@pytest.mark.parametrize("written, size", [("", 131072), ("64k", 65536), ("40000", 40000), ("much", 131072)])
def test_the_context_of_an_own_server_is_a_setting(catalog, written, size):
    entry = catalog("own-server", OWN_MODEL_CONTEXT=written)["models"]["own_chat"]
    assert entry["contextWindow"] == size and entry["safe_prompt_tokens"] < size


@pytest.mark.parametrize("setup, model, setting", [("strata", "strata_chat", "STRATA_VISION"), ("own-server", "own_chat", "OWN_MODEL_VISION")])
@pytest.mark.parametrize("written, sees", [("on", True), ("cpu", True), ("off", False), ("", False), ("maybe", False)])
def test_whether_a_server_at_home_sees_pictures_is_a_setting(catalog, setup, model, setting, written, sees):
    known = catalog(setup, **{setting: written})
    entry = known["models"][model]
    assert loader.sees_images(entry) is sees and ("image" in loader.load_base_catalog()["models"][model]["input"]) is sees  # the row of the Models page
    assert loader.get_vision_model(model) == (model if sees else "")


def test_the_box_vision_of_the_models_page_has_an_effect(catalog):
    base = catalog("")["models"]
    known = catalog("", catalog_overlay.build([_row("mine", vision=True)], None, base))
    assert loader.sees_images(known["models"]["mine"])  # the row still says input_types ["text"], as the page leaves it
    edited = {"extra": {}, "input_types": ["text", "image"], "vision": False}
    assert not loader.sees_images(catalog("", catalog_overlay.build([_row("sentiment_local", **edited)], None, base))["models"]["sentiment_local"])


def test_an_image_model_joins_any_setup_and_answers_no_chat(catalog, caplog):
    assert catalog("strata", ARIA_IMAGE_MODEL="")["models"].keys() == catalog("strata")["models"].keys() and loader.get_image_model() == ""
    catalog("strata", ARIA_IMAGE_MODEL="home_image", IMAGES_API_KEY="k")
    assert loader.get_image_model() == "home_image" and not loader.is_chat_model(loader.get_model_entry("home_image"))
    assert loader.get_primary_model() == "strata_chat" and loader.get_vision_model("strata_chat") == ""
    catalog("strata", ARIA_IMAGE_MODEL="strata_chat")
    assert loader.get_image_model() == "" and "no image model" in caplog.text


def test_an_image_model_of_the_models_page_gets_a_route_that_draws(catalog):
    base = catalog("")["models"]
    row = _row("painter", extra={catalog_overlay.ADDED: True, catalog_overlay.KIND: "image"})
    known = catalog("", catalog_overlay.build([row], {"primary": None}, base))
    assert loader.get_image_model() == "painter" and known["models"]["painter"]["serviceName"] == "app-painter"
    route = catalog_overlay._route(row, catalog_overlay.kind_of(row, base))
    assert route["model_info"]["mode"] == "image_generation" and route["litellm_params"]["timeout"] > 600
    assert route["model_info"]["id"] != catalog_overlay._route(row, "chat")["model_info"]["id"]


def test_code_that_asks_the_service_itself_uses_the_name_of_the_route(catalog):
    base = catalog("")["models"]
    catalog("", catalog_overlay.build([_row("mine")], None, base))
    assert (loader.service_name("mine"), loader.service_name("openrouter_free")) == ("app-mine", "openrouter_free")


def _service(monkeypatch, there):
    """The LiteLLM service with these routes {id: name}; returns what was asked of it."""
    import httpx

    asked = []

    def answer(request):
        if request.url.path == "/model/info":
            return httpx.Response(200, json={"data": [{"model_name": name, "model_info": {"id": key}} for key, name in there.items()]})
        body = json.loads(request.content)
        asked.append((request.url.path, body.get("model_name") or body["id"]))
        if request.url.path == "/model/delete":
            there.pop(body["id"])
        else:
            there[body["model_info"]["id"]] = body["model_name"]
        return httpx.Response(200, json={})

    client = httpx.AsyncClient
    monkeypatch.setenv("LITELLM_URL", "http://litellm:4000")
    monkeypatch.setattr(httpx, "AsyncClient", lambda **words: client(transport=httpx.MockTransport(answer), **words))
    return asked


def test_an_old_address_goes_at_once_and_a_name_nobody_wants_after_the_engine_has_heard(catalog, monkeypatch):
    catalog("")
    rows = [_row("mine")]

    async def read(_engine):
        return rows, {}

    monkeypatch.setattr(catalog_overlay, "_read", read)
    monkeypatch.setattr(catalog_overlay, "_unwanted_since", {})
    there = {"app-mine-old": "app-mine"}
    asked = _service(monkeypatch, there)
    assert asyncio.run(catalog_overlay.register_routes(None))["error"] == ""
    assert asked == [("/model/new", "app-mine"), ("/model/delete", "app-mine-old")]

    rows.clear()
    asyncio.run(catalog_overlay.register_routes(None))
    assert len(there) == 1
    monkeypatch.setattr(catalog_overlay, "REFRESH_SECONDS", 0.0)
    asyncio.run(catalog_overlay.register_routes(None))
    assert there == {}


def test_the_generated_route_file_serves_every_setup():
    import yaml
    from scripts.generate_litellm_config import generate_model_list

    raw = yaml.safe_load(loader.CATALOG_PATH.read_text(encoding="utf-8"))
    routed = {entry["model_name"] for entry in generate_model_list(raw)}
    assert {m for setup in raw["setups"].values() for m in setup.get("models") or []} <= routed


@pytest.mark.parametrize("fields, price", [
    ({}, 0.0), ({"tier": "paid", "cost_input": 2.5}, 2.5e-06), ({"tier": "paid"}, None),
])
def test_the_service_makes_up_no_price_for_a_model_that_costs_nothing(fields, price):
    route = catalog_overlay._route(_row("mine", **fields))
    assert route["litellm_params"].get("input_cost_per_token") == price
