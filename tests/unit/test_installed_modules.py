"""The switches of the optional parts: applied when they move, and nothing of a part is lost."""
import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from aria_models import modules as parts


class _Database:
    """The four tables a switch touches, as lists of rows."""

    def __init__(self):
        self.config = None
        self.rows = {
            "agent_state": [SimpleNamespace(agent_id=a, enabled=True, status="idle", updated_at=None) for a in ("aria", "rpg_master", "publisher")],
            "focus_profiles": [SimpleNamespace(focus_id="rpg_master", enabled=True)],
            "cron_jobs": [SimpleNamespace(id="social_post", enabled=True, metadata_json={"icon": "x"}),
                          SimpleNamespace(id="social_x", enabled=True, metadata_json={"paused": {"by": "aria"}})],
        }

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def get(self, _model, _key):
        return self.config

    def add(self, row):
        self.config = row

    async def commit(self):
        pass

    async def execute(self, statement):
        wanted = set(next(iter(statement.compile().params.values()), []))
        table = statement.get_final_froms()[0].name
        found = [row for row in self.rows[table] if (getattr(row, "agent_id", None) or getattr(row, "focus_id", None) or row.id) in wanted]
        return SimpleNamespace(scalars=lambda: found)

    def agent(self, name):
        return next(row for row in self.rows["agent_state"] if row.agent_id == name)


@pytest.fixture
def world(monkeypatch):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    monkeypatch.delitem(sys.modules, "installed_modules", raising=False)
    import installed_modules

    database = _Database()

    def start(setting):
        if setting is None:
            monkeypatch.delenv(parts.SETTING, raising=False)
        else:
            monkeypatch.setenv(parts.SETTING, setting)
        return asyncio.run(installed_modules.apply_at_start(lambda: database))

    return SimpleNamespace(db=database, start=start, switch=lambda name, on: asyncio.run(installed_modules.switch(database, name, on)))


def test_an_installation_from_before_the_parts_is_left_as_it_is(world):
    world.db.agent("publisher").enabled = False  # switched off by hand once
    assert all(world.start(None).values())
    assert world.db.agent("rpg_master").enabled is True and world.db.agent("publisher").enabled is False


def test_a_part_left_out_at_install_is_off_and_the_core_is_not_touched(world):
    on = world.start("market")
    assert (on["rpg"], on["publishing"], on["market"]) == (False, False, True)
    assert world.db.agent("rpg_master").status == "disabled" and world.db.rows["focus_profiles"][0].enabled is False
    assert world.db.agent("aria").enabled is True
    world.db.agent("rpg_master").enabled = True  # by hand, afterwards: the next start leaves it
    world.start("market")
    assert world.db.agent("rpg_master").enabled is True


def test_a_part_comes_back_as_it_was(world):
    world.start("all")
    world.switch("publishing", False)
    post, own_pause = world.db.rows["cron_jobs"]
    assert post.enabled is False and post.metadata_json["paused"]["by"] == "module"
    world.switch("publishing", True)
    assert post.enabled is True and post.metadata_json == {"icon": "x"}
    assert own_pause.metadata_json == {"paused": {"by": "aria"}}  # her own pause is not the part's to end


def test_the_switch_of_the_app_outlives_a_start_and_a_new_choice_in_the_installer_wins(world):
    world.start("market")
    world.switch("rpg", True)
    assert world.start("market")["rpg"] is True
    on = world.start("publishing")  # the installer changed two others: the owner's switch of the app stays
    assert (on["rpg"], on["publishing"], on["market"]) == (True, True, False) and world.db.agent("publisher").enabled is True
    world.start("publishing,rpg")
    assert world.start("publishing")["rpg"] is False