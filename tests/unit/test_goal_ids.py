"""A goal is found by either of its ids, and by the two joined as agents write them."""
import uuid

import pytest

pytest.importorskip("fastapi")

from routers.goals import _goal_uuid  # noqa: E402

ROW = "be12bdd3-f5af-465c-9df2-22414ab4ec18"


def test_the_row_id_and_the_joined_id_name_the_same_goal():
    assert _goal_uuid(ROW) == _goal_uuid(f"goal-{ROW}") == uuid.UUID(ROW)


@pytest.mark.parametrize("goal_id", ["goal-be12bdd3", "EXP-058", ""])
def test_any_other_id_is_looked_up_as_it_is(goal_id):
    with pytest.raises(ValueError):
        _goal_uuid(goal_id)
