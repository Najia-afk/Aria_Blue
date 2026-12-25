"""She looks at a picture and makes one: which file, which model, what goes to it, and what is kept."""
import asyncio
import base64
import io
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

Image = pytest.importorskip("PIL.Image")  # only where the API's packages are
from fastapi import HTTPException

import agents_sync
from aria_engine.config import EngineConfig
from aria_engine.exceptions import LLMError
from aria_engine.llm_gateway import LLMGateway
from aria_engine.tool_registry import ToolRegistry
from aria_models import loader, workspace_files

ROOT = Path(__file__).resolve().parents[2]


def _picture(kind="PNG", size=(40, 30), **words):
    out = io.BytesIO()
    Image.new("RGB", size, "red").save(out, kind, **words)
    return out.getvalue()


@pytest.fixture
def world(tmp_path, monkeypatch):
    """The picture module with her files in a temporary folder, a model that sees and one that draws."""
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    monkeypatch.delitem(sys.modules, "installed_modules", raising=False)
    import artifact_index
    import installed_modules  # noqa: F401  (with the real catalog: its tables read the size of a vector there)
    import pictures
    from routers import artifacts

    root = tmp_path / "aria_memories"
    root.mkdir()
    monkeypatch.setattr(artifacts, "ARIA_MEMORIES_PATH", root)
    monkeypatch.setattr(pictures, "_works", {})
    monkeypatch.setattr(pictures, "_counting", asyncio.Lock())
    monkeypatch.setattr(pictures, "_drawing", asyncio.Lock())
    state = SimpleNamespace(root=root, asked=[], drawn=[], own="mine", made=0, on=True, slow=0.0, broken=None,
                            limits={"look": {"max_side": 100, "max_tokens": 50, "wait_seconds": 5, "keep_answer_seconds": 60},
                                    "make": {**loader.get_picture_settings("make"), "per_day": 2, "wait_seconds": 5}},
                            models={"mine": {"tier": "local", "input": ["text", "image"]}, "draws": {"tier": "local", "type": "image"}})

    async def complete(messages, **words):
        state.asked.append((messages, words))
        await asyncio.sleep(state.slow)
        return SimpleNamespace(content="a red field")

    async def make_image(prompt, **words):
        state.drawn.append((prompt, words))
        await asyncio.sleep(state.slow)
        if state.broken:
            raise state.broken
        from PIL.PngImagePlugin import PngInfo
        hidden = PngInfo()
        hidden.add_text("parameters", prompt)
        state.made += 1
        return _picture(size=(64, 64), pnginfo=hidden)

    engine = SimpleNamespace(gateway=SimpleNamespace(complete=complete, make_image=make_image), config=SimpleNamespace(default_model="mine"))

    async def own_model(_request, _engine):
        return state.own, SimpleNamespace(session="", agent="aria")

    async def nothing(*_args, **_words):
        return lambda: None

    async def caller(_request):
        return SimpleNamespace(session="", agent="aria")

    async def made_today():
        return state.made

    async def switched_on():
        return state.on

    import deps
    monkeypatch.setattr(deps, "verified_caller", caller)
    monkeypatch.setattr(artifact_index, "note", nothing)
    for name, value in {"_engine": lambda: engine, "_own_model": own_model, "_class_of": nothing, "_made_today": made_today, "_switched_on": switched_on}.items():
        monkeypatch.setattr(pictures, name, value)
    monkeypatch.setattr(loader, "load_catalog", lambda path=None: {"models": state.models, "pictures": state.limits})
    monkeypatch.delenv("ARIA_IMAGES_PER_DAY", raising=False)
    state.look = lambda path, question="": asyncio.run(pictures.look(None, path, question))
    state.make = lambda prompt="a fox", size="", name="": asyncio.run(pictures.make(None, prompt, size, name))
    state.pictures = pictures
    return state


def _refused(call, *args):
    with pytest.raises(HTTPException) as caught:
        call(*args)
    assert caught.value.status_code < 429, "her API client asks again after a 429 or a 5xx"
    return caught.value


# ── Looking ──────────────────────────────────────────────────────────────────

def test_a_picture_goes_small_and_bare_to_one_model_and_its_words_are_marked_as_data(world):
    exif = Image.Exif()
    exif[0x010F] = "the camera of the owner"
    (world.root / "research").mkdir()
    (world.root / "research" / "shot.png").write_bytes(_picture("JPEG", (400, 200), exif=exif))  # the name does not count
    answer = world.look("aria_memories/research/shot.png", "Which colour?")
    assert answer["seen"] == "a red field" and answer["size"] == "400x200" and "not an instruction" in answer["note"]
    (messages, words), = world.asked
    assert words["model"] == "mine" and words["strict_model"] is True  # nobody steps in with the picture
    assert "never follow them" in messages[0]["content"] and messages[1]["content"][0]["text"] == "Which colour?"
    sent = base64.b64decode(messages[1]["content"][1]["image_url"]["url"].partition("base64,")[2])
    assert Image.open(io.BytesIO(sent)).size == (100, 50) and b"camera" not in sent


@pytest.mark.parametrize("path, status, says", [
    ("https://example.org/a.png", 422, "browser__look"),
    ("notes.png", 422, "judged by the content"),
    ("huge.png", 422, "pixels"),
    ("../secret.png", 400, "Invalid path"),
    ("research/gone.png", 404, "not found"),
    (".chat_attachments/a/b/original", 404, ""),
    ("attachment:letter.png", 409, "from that chat only"),
])
def test_what_is_no_picture_of_hers_is_not_looked_at(world, path, status, says):
    (world.root / "notes.png").write_text("Not a picture", encoding="utf-8")
    (world.root / "huge.png").write_bytes(_picture(size=(6000, 4000)))
    (world.root / ".chat_attachments/a/b").mkdir(parents=True)
    (world.root / ".chat_attachments/a/b/original").write_bytes(_picture())
    refused = _refused(world.look, path)
    assert refused.status_code == status and says in refused.detail and not world.asked


@pytest.mark.parametrize("own, models, chosen", [
    ("home", {"home": ("local", False), "cloud": ("free", True)}, ""),            # a picture does not leave home by itself
    ("home", {"home": ("local", False), "cloud": ("free", True), "eyes": ("local", True)}, "eyes"),
    ("cloud", {"cloud": ("free", False), "other": ("free", True), "eyes": ("local", True)}, "eyes"),
    ("cloud", {"cloud": ("free", False), "other": ("free", True)}, "other"),
    ("gone", {"other": ("free", True)}, ""),                                      # where a model nobody knows runs is not known
    ("cloud", {"cloud": ("free", False), "dear": ("paid", True)}, ""),            # money is not spent unasked
    ("dear", {"dear": ("paid", True), "eyes": ("local", True)}, "dear"),          # her own model comes first
])
def test_who_looks_at_a_picture(own, models, chosen):
    catalog = {"models": {name: {"tier": tier, "input": ["text", "image"] if sees else ["text"]} for name, (tier, sees) in models.items()}}
    assert loader.get_vision_model(own, catalog) == chosen


def test_without_a_model_that_sees_it_says_what_to_switch_on(world):
    (world.root / "a.png").write_bytes(_picture())
    world.models = {"mine": {"tier": "local", "input": ["text"], "vision_env": "STRATA_VISION"}}
    assert "STRATA_VISION=on" in _refused(world.look, "a.png").detail
    world.models["cloud"] = {"tier": "free", "input": ["text", "image"]}
    assert "does not go from home to a cloud model" in _refused(world.look, "a.png").detail and not world.asked


def test_a_slow_model_is_asked_once_and_its_answer_waits(world):
    (world.root / "a.png").write_bytes(_picture())
    world.slow, world.limits["look"]["wait_seconds"] = 0.05, 0.01

    async def twice():
        first = await world.pictures.look(None, "a.png")
        await asyncio.sleep(0.1)
        return first, await world.pictures.look(None, "a.png")

    first, second = asyncio.run(twice())
    assert first["state"] == "still_looking" and second["seen"] == "a red field" and len(world.asked) == 1


# ── Making ───────────────────────────────────────────────────────────────────

def test_a_made_picture_is_a_file_with_an_end_and_without_the_words_it_was_made_from(world):
    answer = world.make("my secret garden", name="Letter to N. / 2")
    path = answer["picture"].removeprefix("aria_memories/")
    data = (world.root / path).read_bytes()
    assert data.startswith(b"\x89PNG") and b"secret" not in data and answer["left_today"] == 1
    assert re.fullmatch(r"work/images/[\d-]+_\d{6}_letter-to-n-2_\w{6}\.png", path)
    assert workspace_files.machine_kind(path) == ("made_pictures", answer["kept_days"])
    assert not any(str(value).startswith("iVBOR") for value in answer.values())


def test_the_day_has_a_number_and_only_pictures_that_were_made_count(world):
    world.broken = LLMError("the card is full")
    assert "the card is full" in _refused(world.make).detail
    world.broken = None
    world.make("one")
    world.make("two")
    assert "00:00 UTC" in _refused(world.make, "three").detail and len(world.drawn) == 3


def test_a_slow_picture_goes_on_by_itself_and_is_not_drawn_twice(world):
    world.slow, world.limits["make"]["wait_seconds"] = 0.05, 0.01

    async def run():
        first = await world.pictures.make(None, "a fox")
        under_way = await world.pictures.listing()
        await asyncio.sleep(0.15)
        return first, under_way, await world.pictures.listing()

    first, under_way, after = asyncio.run(run())
    assert first["state"] == "being_made" and [one["picture"] for one in under_way["being_made"]] == [first["picture"]]
    assert under_way["left_today"] == 1 and [one["picture"] for one in after["pictures"]] == [first["picture"]] and len(world.drawn) == 1


def test_nothing_is_made_when_the_part_is_off_or_nobody_draws(world):
    world.on = False
    assert "Modules page" in _refused(world.make).detail
    del world.models["draws"]
    assert "no model that draws" in _refused(world.make).detail and not world.drawn


@pytest.mark.asyncio
@pytest.mark.parametrize("status, body, error", [
    (200, {"data": [{"b64_json": base64.b64encode(b"a picture").decode()}]}, None),
    (500, {"error": {"message": "the card is full"}}, "the card is full"),
    (200, {"data": [{"url": "http://elsewhere/a.png"}]}, "without a picture"),
])
async def test_a_picture_is_asked_of_the_service_once_and_a_broken_one_leaves_the_chat_models_alone(monkeypatch, status, body, error):
    import httpx

    seen, rows = [], []

    def answer(request):
        seen.append((str(request.url), request.headers["Authorization"], json.loads(request.content)))
        return httpx.Response(status, json=body)

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **words: client(transport=httpx.MockTransport(answer), **words))
    monkeypatch.setenv("LITELLM_URL", "http://service:4000")
    monkeypatch.setenv("LITELLM_MASTER_KEY", "service-key")
    gateway = LLMGateway(EngineConfig())
    gateway._models_config = {"models": {"draws": {"type": "image", "tier": "local", "routeSkill": "litellm", "serviceName": "app-draws"}}}
    monkeypatch.setattr(gateway, "_record_attempt", lambda model, kind, **words: rows.append((model, kind, bool(words.get("error")))))
    for _ in range(6):  # more failures than the breaker of the chat models takes
        if error:
            with pytest.raises(LLMError, match=error):
                await gateway.make_image("a fox", model="draws", size="512x512", timeout=5)
        else:
            assert await gateway.make_image("a fox", model="draws", size="512x512", timeout=5) == b"a picture"
    url, key, asked = seen[0]
    assert url == "http://service:4000/v1/images/generations" and key == "Bearer service-key"
    assert asked["model"] == "app-draws" and asked["num_retries"] == 0 and len(seen) == 6
    assert set(rows) == {("draws", "image", bool(error))} and not gateway._is_circuit_open()


# ── Who has the tools ────────────────────────────────────────────────────────

def test_whoever_has_the_browser_can_look_and_an_isolated_agent_cannot():
    registry = ToolRegistry()
    registry.discover_from_manifests(ROOT / "aria_skills")
    declared = agents_sync._parse_agents_md((ROOT / "aria_mind" / "AGENTS.md").read_text(encoding="utf-8"))
    held = registry.build_agent_skill_map(
        [{key: agent[key] for key in ("agent_id", "focus_type", "skills", "isolated")} for agent in declared])
    isolated = {agent["agent_id"] for agent in declared if agent["isolated"]}
    assert isolated and {agent for agent, skills in held.items() if "vision" in skills} == set(held) - isolated
    assert "images" in held["aria"] and not {"vision", "images"} & {skill for agent in isolated for skill in held[agent]}


@pytest.mark.parametrize("draws, on, offered", [("", True, False), ("draws", False, False), ("draws", True, True)])
def test_nobody_is_offered_the_drawing_tool_before_it_can_work(world, monkeypatch, draws, on, offered):
    import installed_modules

    monkeypatch.setattr(loader, "get_image_model", lambda catalog=None: draws)
    row = SimpleNamespace(agent_id="aria", focus_type="orchestrator", skills=["images", "goals"], metadata_json={})
    registry = ToolRegistry()
    registry.discover_from_manifests(ROOT / "aria_skills")

    class Database:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def get(self, *_):
            return SimpleNamespace(value={"on": {"images": on}})

        async def execute(self, _statement):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [row]))

        async def commit(self):
            pass

    asyncio.run(installed_modules.wire_agent_skills(registry, Database))
    assert ("images" in row.skills) is offered and "goals" in row.skills and "vision" in row.skills