"""Edited prompt documents must reach new sessions after the cache TTL, every file."""
from types import SimpleNamespace

from aria_engine import prompts
from aria_engine.prompts import PromptAssembler


def test_every_prompt_file_is_reloaded_after_the_ttl(tmp_path, monkeypatch):
    soul = tmp_path / "soul"
    soul.mkdir()
    for name in ("IDENTITY.md", "TOOLS.md"):
        (soul / name).write_text(f"{name} v1")
    clock = [1000.0]
    monkeypatch.setattr(prompts.time, "monotonic", lambda: clock[0])
    assembler = PromptAssembler(SimpleNamespace(soul_path=str(soul)))

    assert assembler._load_soul_file("IDENTITY.md") == "IDENTITY.md v1"
    assert assembler._load_soul_file("TOOLS.md") == "TOOLS.md v1"

    for name in ("IDENTITY.md", "TOOLS.md"):
        (soul / name).write_text(f"{name} v2")
    clock[0] += PromptAssembler.CACHE_TTL - 1
    assert assembler._load_soul_file("TOOLS.md") == "TOOLS.md v1"  # still cached

    clock[0] += 2
    # The first file's reload must not make the second one look fresh.
    assert assembler._load_soul_file("IDENTITY.md") == "IDENTITY.md v2"
    assert assembler._load_soul_file("TOOLS.md") == "TOOLS.md v2"
