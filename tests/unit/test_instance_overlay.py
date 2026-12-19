"""U-4: an instance overlay takes the place of a mind file when the instance has one. With none, the
assembled prompt is what it was. Reads files only: no database, no model."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from aria_engine.config import EngineConfig
from aria_engine.prompts import OVERLAY_FOLDER, PromptAssembler

ROOT = Path(__file__).resolve().parents[2]
SOUL = ROOT / "aria_mind" / "soul"


def _prompt(**settings):
    assembler = PromptAssembler(SimpleNamespace(**settings))
    return assembler.assemble(agent_id="aria", agent_prompt="do the work", include_datetime=False).prompt


def _product(tmp_path):
    mind = tmp_path / "aria_mind"
    (mind / "soul").mkdir(parents=True)
    (mind / "soul" / "IDENTITY.md").write_text("product identity", encoding="utf-8")
    (mind / "soul" / "SOUL.md").write_text("product soul", encoding="utf-8")
    (mind / "TOOLS.md").write_text("product tools", encoding="utf-8")
    return str(mind / "soul")


def _instance(tmp_path, name="IDENTITY.md", text="instance identity"):
    overlay = tmp_path / "instance" / OVERLAY_FOLDER
    overlay.mkdir(parents=True)
    (overlay / name).write_text(text, encoding="utf-8")
    return tmp_path / "instance"


def test_no_instance_directory_is_set_unless_the_operator_names_one(monkeypatch):
    monkeypatch.delenv("ARIA_INSTANCE_PATH", raising=False)
    assert EngineConfig().instance_path == ""


@pytest.mark.skipif(not (SOUL / "SOUL.md").is_file() and not (SOUL.parent / "SOUL.md").is_file(),
                    reason="aria_mind/ is not in this tree")
def test_with_no_overlay_the_prompt_of_this_tree_is_what_it_was(tmp_path):
    before = _prompt(soul_path=str(SOUL))  # a configuration that knows no instance directory
    assert len(before) > 1000
    (tmp_path / "bare").mkdir()
    (tmp_path / "empty" / OVERLAY_FOLDER).mkdir(parents=True)
    for instance in ("", str(tmp_path / "absent"), str(tmp_path / "bare"), str(tmp_path / "empty")):
        assert _prompt(soul_path=str(SOUL), instance_path=instance, memories_path=str(ROOT / "aria_memories")) == before


def test_the_instance_file_takes_the_place_of_the_product_file_of_that_name(tmp_path):
    soul = _product(tmp_path)
    prompt = _prompt(soul_path=soul, instance_path=str(_instance(tmp_path)))
    assert "instance identity" in prompt and "product identity" not in prompt
    assert "product soul" in prompt and "product tools" in prompt
    assert (Path(soul) / "IDENTITY.md").read_text(encoding="utf-8") == "product identity"


def test_an_overlay_the_agent_could_write_or_a_link_out_of_it_is_not_read(tmp_path):
    soul = _product(tmp_path)
    memories = tmp_path / "aria_memories"
    inside = _instance(memories)
    assert "product identity" in _prompt(soul_path=soul, instance_path=str(inside), memories_path=str(memories))

    instance = _instance(tmp_path, "TOOLS.md", "instance tools")
    (tmp_path / "elsewhere.md").write_text("from elsewhere", encoding="utf-8")
    (instance / OVERLAY_FOLDER / "SOUL.md").symlink_to(tmp_path / "elsewhere.md")
    prompt = _prompt(soul_path=soul, instance_path=str(instance), memories_path=str(memories))
    assert "from elsewhere" not in prompt and "product soul" in prompt and "instance tools" in prompt
