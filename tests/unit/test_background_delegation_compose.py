"""Verify the opt-in survives Compose interpolation without exposing environment values."""
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "stacks/brain/docker-compose.yml"


@pytest.mark.parametrize(
    ("name", "setting", "expected"),
    [
        ("ARIA_BACKGROUND_DELEGATION_ENABLED", None, "false"),
        ("ARIA_BACKGROUND_DELEGATION_ENABLED", "true", "true"),
        ("SENTIMENT_ENGINE_SYNC_V2", None, "0"),
        ("SENTIMENT_ENGINE_SYNC_V2", "", "0"),
        ("SENTIMENT_ENGINE_SYNC_V2", "1", "1"),
        ("SENTIMENT_ENGINE_SYNC_V2", "invalid", "invalid"),
    ],
)
def test_compose_renders_opt_in_setting(name, setting, expected):
    compose = shutil.which("docker-compose")
    docker = shutil.which("docker")
    if not compose and not docker:
        pytest.skip("Docker Compose CLI is unavailable")
    command = [compose] if compose else [docker, "compose"]
    env = {
        "PATH": os.defpath + ":/usr/local/bin:/opt/homebrew/bin",
        "HOME": str(ROOT),
        "DOCKER_CONFIG": str(ROOT / ".nonexistent-docker-config"),
        "GRAFANA_PASSWORD": "test-only",
        "PGADMIN_PASSWORD": "test-only",
    }
    if setting is not None:
        env[name] = setting
    version = subprocess.run([*command, "version"], env=env, capture_output=True, text=True, timeout=30)
    if version.returncode:
        pytest.skip("Docker Compose plugin is unavailable")
    result = subprocess.run(
        [*command, "--env-file", "/dev/null", "-f", str(COMPOSE), "config", "--format", "json"],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, "Compose rendering failed"
    rendered = json.loads(result.stdout)
    assert rendered["services"]["aria-api"]["environment"][name] == expected
