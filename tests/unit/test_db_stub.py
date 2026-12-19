"""The db stand-in of tests/unit/conftest.py keeps answering a name after monkeypatch took its value back."""
from unittest.mock import MagicMock

import pytest


def test_a_name_of_the_db_stub_is_importable_again_after_a_test_set_it_and_undid_it(monkeypatch):
    import db.models as models

    if not isinstance(models, MagicMock):
        pytest.skip("the real db package is loaded in this process")
    with monkeypatch.context() as patch:
        patch.setattr(models, "EngineAgentState", object)
        assert models.EngineAgentState is object
    from db.models import EngineAgentState  # the import that failed in CI

    assert EngineAgentState is not object
    del models.NeverSetByAnyone
    from db.models import NeverSetByAnyone  # noqa: F401
