import logging
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from aria_mind import startup


@pytest.mark.parametrize(
    ("url", "password", "warns"),
    [
        ("postgresql://test:strong%2Dpassword@db/test", "", False),
        ("postgresql://test:admin@db/test", "strong-password", True),
        ("", "strong-password", False),
        ("postgresql://test@[invalid", "strong-password", True),
    ],
)
def test_validate_env_checks_the_database_url_actually_used(monkeypatch, caplog, url, password, warns):
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("DB_PASSWORD", password)
    monkeypatch.setenv("LITELLM_MASTER_KEY", "synthetic-key")
    with caplog.at_level(logging.ERROR, logger="aria.startup"):
        startup.validate_env()
    assert ("MISSING/INSECURE REQUIRED: DB_PASSWORD" in caplog.text) is warns
    assert "strong-password" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("available", [True, False])
async def test_boot_does_not_publish_without_a_saved_draft(monkeypatch, capsys, available):
    import aria_agents
    import aria_agents.loader
    import aria_mind
    import aria_mind.logging_config
    import aria_skills
    import aria_skills.catalog

    moltbook = SimpleNamespace(
        initialize=AsyncMock(return_value=True),
        health_check=AsyncMock(return_value=(
            aria_skills.SkillStatus.AVAILABLE if available else aria_skills.SkillStatus.ERROR
        )),
        is_available=available,
        create_post=AsyncMock(),
    )
    registry = SimpleNamespace(
        get=lambda name: moltbook if name == "moltbook" else None,
        load_from_config=AsyncMock(return_value=1),
        list=lambda: ["moltbook"],
    )
    mind = SimpleNamespace(
        initialize=AsyncMock(return_value=True),
        soul=SimpleNamespace(name="Test"),
        is_alive=True,
        cognition=SimpleNamespace(set_skill_registry=MagicMock(), set_agent_coordinator=MagicMock()),
    )
    coordinator = SimpleNamespace(
        _configs={}, load_from_file=AsyncMock(), initialize_agents=AsyncMock(), list_agents=lambda: [],
    )
    monkeypatch.setattr(aria_skills, "SkillRegistry", lambda: registry)
    monkeypatch.setattr(aria_skills.catalog, "save_catalog", lambda: None)
    monkeypatch.setattr(aria_mind, "AriaMind", lambda: mind)
    monkeypatch.setattr(aria_agents, "AgentCoordinator", lambda registry: coordinator)
    monkeypatch.setattr(aria_agents.loader.AgentLoader, "missing_expected_agents", lambda configs, expected: [])
    monkeypatch.setattr(aria_mind.logging_config, "configure_logging", lambda: None)
    monkeypatch.setattr(startup, "validate_env", lambda: None)
    monkeypatch.setattr(startup, "review_boot_assets", lambda: True)
    monkeypatch.setattr(startup, "_resolve_path", lambda *args, **kwargs: Path("fixture"))

    await startup.run_startup()

    moltbook.create_post.assert_not_awaited()
    assert "saved-draft workflow; no automatic post" in capsys.readouterr().out


def test_web_entrypoint_disables_unusable_control_socket(tmp_path):
    binary = tmp_path / "gunicorn"
    binary.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    binary.chmod(0o755)
    script = Path(__file__).resolve().parents[2] / "src/web/entrypoint.sh"
    result = subprocess.run(
        ["/bin/sh", str(script)],
        env={"PATH": str(tmp_path), "WEB_INTERNAL_PORT": "5000"},
        text=True,
        capture_output=True,
        check=True,
    )
    assert "--no-control-socket" in result.stdout.splitlines()
    assert "0.0.0.0:5000" in result.stdout.splitlines()
