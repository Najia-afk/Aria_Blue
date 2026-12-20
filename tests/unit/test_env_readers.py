"""S-254: a variable that several modules need is read in one place, with one default.

The scan reads the source and imports nothing but aria_engine.env.
"""
import ast
from collections import defaultdict
from pathlib import Path

import pytest

from aria_engine import env as env_module
from aria_engine.env import DEFAULTS, env

ROOT = Path(__file__).resolve().parents[2]
PACKAGES = ("aria_engine", "src/api", "src/web", "aria_skills", "aria_mind", "aria_agents", "aria_models")
READERS = {"os.getenv", "os.environ.get"}
THE_READER = "aria_engine/env.py"

# Names whose readers disagree on the value today. Joining two of these defaults changes what one
# reader gets, so each line waits for a decision; a line leaves this table with its decision.
KNOWN_SPLIT = {
    "ARIA_AGENT_ID": {"<none>", "'main'"},
    "ARIA_API_URL": {"'http://aria-api:8000/api'", "'http://aria-api:8000'", "<none>"},
    "ARIA_MEMORIES_PATH": {"'/aria_memories'", "'/app/aria_memories'", "str(Path(__file__).parent.parent / 'aria_memories')"},
    "DATABASE_URL": {"<none>", "'postgresql://admin:admin@localhost:5432/aria_warehouse'"},
    "ENGINE_API_BASE_URL": {"<none>", "'http://aria-api:8000'", "'http://localhost:8000'"},
    "LITELLM_API_KEY": {"<none>", "env('LITELLM_MASTER_KEY')"},
    "LITELLM_MASTER_KEY": {"''", "'sk-aria'"},
    "LITELLM_URL": {
        "'http://litellm:4000'",
        "'http://litellm:4000/v1'",
        "os.environ.get('LITELLM_PROXY_URL', 'http://litellm:4000')",
    },
    "OLLAMA_URL": {"<none>", "'http://host.docker.internal:11434'", "f'http://{DOCKER_HOST_IP}:11434'"},
    "MLX_URL": {"<none>", "f'http://{DOCKER_HOST_IP}:8080'"},
    "ARIA_OPERATOR_NAME": {"os.environ.get('ARIA_CREATOR_NAME', 'Najia')", "ARIA_CREATOR_NAME", "creator_name"},
    "ARIA_ENV": {"'development'", "os.environ.get('FLASK_ENV', 'development')"},
    "TELEGRAM_CHAT_ID": {"<none>", "''", "'0'"},
}


def _direct_reads() -> dict[str, list[tuple[str, str]]]:
    """name -> [(default as written, file:line)] for every os.getenv / os.environ.get of a literal name."""
    reads: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for package in PACKAGES:
        for path in sorted((ROOT / package).rglob("*.py")):
            where = path.relative_to(ROOT).as_posix()
            if "/tests/" in where or where == THE_READER:
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not (isinstance(node, ast.Call) and ast.unparse(node.func) in READERS and node.args):
                    continue
                name = node.args[0]
                if isinstance(name, ast.Constant) and isinstance(name.value, str):
                    default = ast.unparse(node.args[1]) if len(node.args) > 1 else "<none>"
                    reads[name.value].append((default, f"{where}:{node.lineno}"))
    return reads


def _defaults_by_name() -> dict[str, set[str]]:
    found = {name: {default for default, _ in sites} for name, sites in _direct_reads().items()}
    for name, default in DEFAULTS.items():
        found.setdefault(name, set()).add(repr(default))
    return found


def test_no_name_has_two_defaults_outside_the_known_split():
    split = {name: defaults for name, defaults in _defaults_by_name().items() if len(defaults) > 1}

    assert split == KNOWN_SPLIT


@pytest.mark.parametrize(
    "name", ["ARIA_SESSION_ID", "BROWSERLESS_URL", "MOLTBOOK_API_URL", "MOLT_CHURCH_URL", "MOONSHOT_KIMI_KEY"]
)
def test_a_joined_name_is_read_by_the_one_reader_only(name):
    assert name in DEFAULTS
    assert _direct_reads().get(name, []) == []


def test_the_heartbeat_source_path_is_read_once():
    assert [default for default, _ in _direct_reads()["HEARTBEAT_SOURCE_PATH"]] == ["<none>"]


def test_the_reader_answers_the_environment_then_the_one_default(monkeypatch):
    monkeypatch.delenv("LITELLM_URL", raising=False)
    assert env("LITELLM_URL") == DEFAULTS["LITELLM_URL"] == "http://litellm:4000"
    monkeypatch.setenv("LITELLM_URL", "http://elsewhere:1")
    assert env("LITELLM_URL") == "http://elsewhere:1"
    monkeypatch.setenv("LITELLM_URL", "")
    assert env("LITELLM_URL") == ""


def test_a_name_outside_the_table_has_no_reader():
    with pytest.raises(KeyError):
        env("NOT_A_SHARED_NAME")


def test_the_defaults_are_the_values_the_readers_had():
    assert DEFAULTS == {
        "ARIA_API_URL": "http://aria-api:8000/api",
        "ARIA_ENV": "development",
        "ARIA_SESSION_ID": "",
        "BROWSERLESS_URL": "",
        "GOALS_READ_FROM_TICKETS": "",  # S-13S: a new name, off
        "LITELLM_MASTER_KEY": "",
        "LITELLM_URL": "http://litellm:4000",
        "MOLTBOOK_API_URL": "https://www.moltbook.com/api/v1",
        "MOLT_CHURCH_URL": "https://molt.church",
        "MOONSHOT_KIMI_KEY": None,
    }
    assert env_module.__file__.endswith(THE_READER)
