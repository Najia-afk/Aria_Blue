"""When a schedule on a ticket is due next (S-272). Times are UTC; the cadences are the catalog's (schedule.cadences)."""
from datetime import datetime, timedelta

from aria_engine.tickets import catalog


def next_due(every: str, at: str, weekday: str | None, after: datetime) -> datetime:
    """The first time after ``after`` that the cadence names: ``at`` (HH:MM) of a day, or of ``weekday`` in a week."""
    known = catalog.load_catalog()["schedule"]
    hour, minute = (int(part) for part in at.split(":"))
    due = after.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if weekday is not None:
        due += timedelta(days=(known["weekdays"].index(weekday) - due.weekday()) % 7)
    while due <= after:
        due += timedelta(days=int(known["cadences"][every]["days"]))
    return due
