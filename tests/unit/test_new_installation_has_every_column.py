"""A new installation: each column the ORM declares for a table of the init scripts is made there or by a start-up step.

`create_all` adds missing tables, never a column of a table that exists, so a column named in neither place is
missing on an empty database, and the first chat fails (chat_sessions.active_turns, found on 23 December 2026).
"""
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[2]


def test_every_column_of_an_init_table_is_made(monkeypatch):
    for name in [name for name in sys.modules if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock)]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    from db.models import Base

    made: dict[str, set[str]] = {}
    for script in sorted((ROOT / "stacks/brain/init-scripts").glob("*.sql")):
        text = re.sub(r"--[^\n]*", "", script.read_text(encoding="utf-8"))
        for table, body in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+\.\w+) \((.*?)\n\);", text, re.S):
            made.setdefault(table, set()).update(re.findall(r"^\s{4}(\w+)\s", body, re.M))
    session = (ROOT / "src/api/db/session.py").read_text(encoding="utf-8")
    missing = {}
    for name, table in Base.metadata.tables.items():
        if name in made:
            columns = {column.name for column in table.columns} - made[name]
            missing[name] = sorted(column for column in columns if not re.search(rf'["\']{column}["\']|\b{column}\b JSONB|COLUMN IF NOT EXISTS {column}\b', session))
    assert len(made) > 5 and {name: columns for name, columns in missing.items() if columns} == {}
