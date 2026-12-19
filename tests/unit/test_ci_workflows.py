"""U-9: the workflows use no secret, cannot be started with a fork's code and this repository's token,
pin every action to a commit, run on a read-only token, push nothing, and run the three checks."""
import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[2]
if not (ROOT / ".git").exists():
    # The nightly job runs this directory inside aria-engine, where the checkout is not mounted.
    pytest.skip("this tree is not a git checkout", allow_module_level=True)

WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))
PINNED = re.compile(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}")
# Triggers that run with this repository's token, or its secrets, on code that a fork sent.
UNSAFE_TRIGGERS = {"pull_request_target", "workflow_run", "issue_comment"}
CHECKS = ("python -m pytest tests/unit tests/skills", "python tests/check_architecture.py",
          "python -m pytest tests/unit/test_document_guards.py")


def _workflows():
    assert WORKFLOWS, "no workflow file: nothing checks a change before it is merged"
    return [(path.name, path.read_text(encoding="utf-8"), yaml.safe_load(path.read_text(encoding="utf-8")))
            for path in WORKFLOWS]


def _steps(workflow):
    return [step for job in workflow["jobs"].values() for step in job.get("steps", [])]


def _triggers(workflow):
    """The names under "on:", which YAML 1.1 reads as the boolean true."""
    triggers = workflow.get("on", workflow.get(True))
    return {triggers} if isinstance(triggers, str) else set(triggers)


def test_every_action_is_pinned_to_a_commit_and_no_checkout_keeps_the_token():
    for name, _, workflow in _workflows():
        used = [step["uses"] for step in _steps(workflow) if "uses" in step]
        assert used and [action for action in used if not PINNED.fullmatch(action)] == [], name
        checkouts = [step for step in _steps(workflow) if step.get("uses", "").startswith("actions/checkout@")]
        assert checkouts and all(step.get("with", {}).get("persist-credentials") is False for step in checkouts), name


def test_the_token_can_only_read_and_no_secret_or_fork_trigger_is_used():
    for name, text, workflow in _workflows():
        assert workflow["permissions"] == {"contents": "read"}, name
        assert [job for job in workflow["jobs"].values() if "permissions" in job] == [], name
        assert not _triggers(workflow) & UNSAFE_TRIGGERS, name
        assert not re.search(r"\bsecrets\b|\bgit +push\b|GITHUB_TOKEN|id-token", text), name


def test_the_host_suite_the_architecture_check_and_the_document_guards_are_run():
    commands = "\n".join(step["run"] for _, _, workflow in _workflows() for step in _steps(workflow) if "run" in step)
    assert [check for check in CHECKS if check not in commands] == []
