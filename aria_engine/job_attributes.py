"""What a scheduled job is, beyond its schedule and its text (S-256).

Written once per job in aria_mind/cron_jobs.yaml, kept by the sync in the metadata of the job's
row and read from there. No module holds a list of job names for one of these.
"""

from typing import Any

# The category of the thought the job's answer leaves; a job without it leaves none.
THOUGHT_KEY = "thought_category"
# "cron" when a skill of the job logs an activity under the job's own name.
ORIGIN_KEY = "activity_origin"
# The sign of the job on the dashboard.
ICON_KEY = "icon"
# A job that is run once after a start when its time went by while nothing ran. For work that is as
# good later in the day; a post is not. A job with deliver_to is caught up only while it is on time.
CATCH_UP_KEY = "catch_up"
# Where the scheduler sends the job's answer: owner_telegram (aria_engine/owner_delivery.py). Without it, nowhere.
DELIVER_KEY = "deliver_to"
# A job that keeps her awake or safe: only the file changes it. She may pause any other (src/api/team_jobs.py).
CORE_KEY = "core"
ATTRIBUTE_KEYS = (THOUGHT_KEY, ORIGIN_KEY, ICON_KEY, CATCH_UP_KEY, DELIVER_KEY, CORE_KEY)
# Not of the file: a pause, by whom and why. The sync keeps it and leaves the job off.
PAUSED_KEY = "paused"
# Not of the file: somebody changed the job in the app. The sync leaves it as it is until it is reset to the file.
EDITED_KEY = "edited_in_app"


def job_attributes(job: dict[str, Any] | None) -> dict[str, str]:
    """The attributes a job states, from its entry in the file or from the metadata of its row."""
    return {key: str(job[key]) for key in ATTRIBUTE_KEYS if (job or {}).get(key)}
