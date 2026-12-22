"""The note files of the heartbeat: a day's summaries leave after two weeks, and nothing copies log lines into deep/."""
import asyncio
from datetime import datetime, timedelta, timezone

import aria_mind.memory as memory


def test_old_summaries_leave_and_other_files_stay(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "ARIA_MEMORIES_PATH", str(tmp_path))
    now = datetime.now(timezone.utc)
    old, mixed, recent = ((now - timedelta(days=days)).strftime("%Y-%m-%d") for days in (40, 30, 3))
    for day in (old, mixed, recent):
        (tmp_path / "medium" / day).mkdir(parents=True)
        (tmp_path / "medium" / day / "summary_0600.json").write_text("{}")
    (tmp_path / "medium" / mixed / "report.md").write_text("kept")

    memory.MemoryManager().promote_to_medium({"beats": 6})

    left = {str(path.relative_to(tmp_path / "medium").parent) for path in (tmp_path / "medium").rglob("*") if path.is_file()}
    assert left == {mixed, recent, now.strftime("%Y-%m-%d")}
    assert [path.name for path in (tmp_path / "medium" / mixed).iterdir()] == ["report.md"]


def test_consolidation_writes_no_copy_of_an_important_line(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "ARIA_MEMORIES_PATH", str(tmp_path))
    manager = memory.MemoryManager()
    for number in range(12):
        manager.remember_short(f"[goal_work] critical security failure number {number} was fixed", "goal_work")
    assert asyncio.run(manager.consolidate())["consolidated"] is True
    assert not (tmp_path / "deep").exists()
