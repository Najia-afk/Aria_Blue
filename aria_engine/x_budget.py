"""The X budget cycle: it runs from the 12th to the next 12th (UTC), like the X billing cycle."""
from datetime import datetime, timezone

CYCLE_DAY = 12


def cycle(now: datetime) -> tuple[datetime, datetime]:
    """Start and end of the budget cycle that holds ``now``."""
    year, month = (now.year, now.month) if now.day >= CYCLE_DAY else (now.year - (now.month == 1), (now.month - 2) % 12 + 1)
    return (
        datetime(year, month, CYCLE_DAY, tzinfo=timezone.utc),
        datetime(year + (month == 12), month % 12 + 1, CYCLE_DAY, tzinfo=timezone.utc),
    )


def cycle_month(now: datetime) -> str:
    """YYYY-MM of the month the cycle started in: it names the counter's memory key."""
    return f"{cycle(now)[0]:%Y-%m}"
