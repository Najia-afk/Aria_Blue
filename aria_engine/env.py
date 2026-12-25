"""One reader per environment variable that several modules need (S-254).

The default of a name is written here once and read through ``env(name)``. A name whose
readers still disagree on the value is listed in tests/unit/test_env_readers.py with each
default: joining them is a change of value, decided by the operator, not a move.
"""

import os
from pathlib import Path

DEFAULTS: dict[str, str | None] = {
    "ARIA_API_URL": "http://aria-api:8000/api",
    "ARIA_ENV": "development",
    "ARIA_SESSION_ID": "",
    "BROWSERLESS_URL": "",
    "GOALS_READ_FROM_TICKETS": "",  # S-13S: off unless set to 1, true, yes or on
    "LITELLM_MASTER_KEY": "",
    "LITELLM_URL": "http://litellm:4000",
    "MOLTBOOK_API_URL": "https://www.moltbook.com/api/v1",
    "MOLT_CHURCH_URL": "https://molt.church",
    "MOONSHOT_KIMI_KEY": None,
}


def env(name: str) -> str | None:
    """The value of a variable of DEFAULTS: the environment's, else its one default."""
    return os.environ.get(name, DEFAULTS[name])


def memories_root() -> Path:
    """The one folder Aria writes in. The containers mount it at two places: the API at /aria_memories."""
    named = os.environ.get("ARIA_MEMORIES_PATH")
    places = [Path(named)] if named else [Path("/app/aria_memories"), Path("/aria_memories")]
    return next((place for place in places if place.is_dir()), Path("aria_memories"))
