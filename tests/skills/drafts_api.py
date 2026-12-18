"""The API's draft routes for a publishing skill under test (S-152)."""
from __future__ import annotations

import uuid
from unittest.mock import AsyncMock
from urllib.parse import unquote

from aria_skills.base import SkillResult


class DraftsApi:
    """The API's draft routes for a publishing skill under test: rows in memory, and the
    same rule as the API applies (src/api/social_drafts.py)."""

    def __init__(self, caller: str = "publisher", registered: tuple = ("creator", "publisher")):
        self.caller, self.registered = caller, set(registered)
        self.rows: dict[str, dict] = {}
        self.link_url = None
        self.get = AsyncMock(side_effect=self._publishable)
        self.post = AsyncMock(side_effect=self._refusal)
        self.patch = AsyncMock(side_effect=self._record)

    def draft(self, platform: str, content: str, author: str = "creator", **metadata) -> str:
        """Save a draft as ``author`` did; returns its id."""
        row_id = str(uuid.uuid4())
        self.rows[row_id] = {
            "id": row_id, "platform": platform, "content": content, "url": None,
            "metadata": {**metadata, **({"author_agent": author} if author else {})},
        }
        return row_id

    def _row(self, path: str) -> dict | None:
        return self.rows.get(unquote(path.split("/")[2]))

    def _author_registered(self, row: dict | None) -> bool:
        author = ((row or {}).get("metadata") or {}).get("author_agent")
        return author in self.registered and author != self.caller

    async def _publishable(self, path, params=None):
        from social_drafts import publish_decision

        row = self._row(path)
        return SkillResult.ok(publish_decision(
            row, params["platform"], self.caller, self._author_registered(row), self.link_url,
        ))

    async def _refusal(self, path, data=None, **_):
        from social_drafts import refusal_decision

        row = self._row(path)
        decision = refusal_decision(row, data["check"], self.caller, self._author_registered(row))
        if decision["refused"] and not decision["already"]:
            row["metadata"]["refusal"] = {"check": decision["check"], "by": self.caller}
        return SkillResult.ok({**decision, "draft_id": (row or {}).get("id")})

    async def _record(self, path, data=None):
        row = self._row(path)
        if row is None:
            return SkillResult.fail("PATCH failed: 404")
        metadata = {**row["metadata"], **(data.get("metadata") or {}), "published_by": self.caller}
        row.update({**data, "metadata": metadata})
        return SkillResult.ok(row)
