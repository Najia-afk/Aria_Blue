"""What her texts tell her to call exists: every tool name, and every argument of an example."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _tools() -> dict[str, tuple[set[str], set[str]]]:
    tools = {}
    for file in sorted((ROOT / "aria_skills").glob("*/skill.json")):
        for tool in json.loads(file.read_text(encoding="utf-8")).get("tools", []):
            name = tool["name"] if "__" in tool["name"] else f"{file.parent.name}__{tool['name']}"
            shape = tool.get("parameters") or tool.get("input_schema") or {}
            tools[name] = set(shape.get("properties") or {}), set(shape.get("required") or [])
    return tools


def _texts() -> list[Path]:
    mind = ROOT / "aria_mind"
    return [*(file for file in sorted(mind.glob("*.md")) if file.name != "CHANGES.md"), mind / "cron_jobs.yaml",
            *sorted((mind / "prompts").rglob("*.md")), *sorted((ROOT / "aria_skills").glob("*/SKILL.md"))]


def test_every_tool_a_text_names_exists_and_every_example_fits_it():
    tools = _tools()
    skills = {name.split("__")[0] for name in tools}
    wrong = []
    for file in _texts():
        text, where = file.read_text(encoding="utf-8").replace('\\"', '"'), file.relative_to(ROOT).as_posix()
        for found in re.finditer(r"\b([a-z_]+?)__([a-z_]+)\b", text):
            if found[1] in skills and found[0] not in tools:
                wrong.append(f"{where}: {found[0]} does not exist")
        for name, body in re.findall(r"\b([a-z_]+?__[a-z_]+)\((\{.*?\})\)", text):
            if name not in tools:
                continue
            top = re.sub(r"\{[^{}]*\}|\[[^\[\]]*\]", "0", body[1:-1])
            given, (known, required) = set(re.findall(r'"([a-z_]+)"\s*:', top)), tools[name]
            if given - known:
                wrong.append(f"{where}: {name} takes no {sorted(given - known)}")
            elif given and required - given and "..." not in body:
                wrong.append(f"{where}: {name} needs {sorted(required - given)}")
    assert wrong == []
