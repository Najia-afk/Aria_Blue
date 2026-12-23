"""What became of a brainstormed idea: read from the activity rows, and said with one more row. No table.

The brainstorm skill reports a session and each idea with POST /activities. Nothing recorded what happened
next, so an idea could not be followed. An idea now has an id, ``<session>-<number>``, which the rows of
before hold too, and ``brainstorm_idea_followed`` says what became of it: chosen, a ticket, a post, a file,
or dropped. What a ticket, a post or a file came to is read from it, never from what was said.
"""
import re
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select

from aria_engine.tickets import catalog
from aria_models import workspace_files
from db.models import ActivityLog, EngineAgentState, SocialPost, Ticket
from social_drafts import DRAFT_PLATFORMS, SENT_PLATFORMS

STARTED, ADDED, FOLLOWED = "brainstorm_session_started", "brainstorm_idea_added", "brainstorm_idea_followed"
CHOSEN, TICKET, POST, FILE, DROPPED = "chosen", "ticket", "post", "file", "dropped"
BECAME = (CHOSEN, TICKET, POST, FILE, DROPPED)
NEEDS_REF = {TICKET: "the ticket_id or goal_id", POST: "the id of the social post or draft", FILE: "its path in aria_memories/"}
NOTE_CHARS = 500
_MOST_ROWS = 20_000
_IDEA_ID = re.compile(r"([0-9a-f]{8})-([1-9]\d{0,4})")


def idea_id_of(details) -> str | None:
    """The id of the idea a ``brainstorm_idea_added`` row carries, also a row written before ideas had one."""
    details = details if isinstance(details, dict) else {}
    idea = details.get("idea")
    number = idea.get("id") if isinstance(idea, dict) else None
    return f"{details['session_id']}-{number}" if details.get("session_id") and number else None


async def idea_is_there(db, idea_id: str) -> bool:
    named = _IDEA_ID.fullmatch(idea_id)
    if named is None:
        return False
    rows = await db.execute(select(ActivityLog.details).where(
        ActivityLog.action == ADDED, ActivityLog.details["session_id"].astext == named[1]))
    return any(idea_id_of(details) == idea_id for details in rows.scalars().all())


async def _tickets(db, refs) -> dict[str, Ticket]:
    if not refs:
        return {}
    rows = await db.execute(select(Ticket).where(Ticket.ticket_id.in_(sorted(refs))))
    return {ticket.ticket_id: ticket for ticket in rows.scalars().all()}


async def post_of(db, ref: str) -> SocialPost | None:
    named = [SocialPost.post_id == ref]
    try:
        named.append(SocialPost.id == uuid.UUID(ref))
    except ValueError:
        pass
    return (await db.execute(select(SocialPost).where(or_(*named)).limit(1))).scalars().first()


def file_of(root, ref: str) -> str | None:
    """Where the file is now, below the storage root; None when it is not there or is not shown to anyone."""
    from aria_engine.chat_attachments import DIRECTORY

    path = ref.strip().removeprefix("aria_memories/").strip("/")
    if not workspace_files.is_plain_file(root, path):
        moved = workspace_files.moved_to(root, path)
        path = moved["to"] if moved else ""
    return path if workspace_files.is_plain_file(root, path) and not path.startswith(f"{DIRECTORY}/") else None


async def _outcome(db, said: dict, tickets: dict, root, private_kept: bool) -> dict:
    """One statement with what it came to: label, link, and whether that is finished. Never more than is stored."""
    became, ref = said["became"], said["ref"]
    shown = {**said, "label": None, "href": None, "colour": None, "finished": False}
    if became == TICKET:
        ticket = tickets.get(ref)
        if ticket is None or (ticket.private and private_kept):
            return {**shown, "ref": None, "note": None, "label": "not there any more" if ticket is None else "private"}
        state = catalog.load_catalog()["states"].get(ticket.state) or {}
        shown.update(label=state.get("label", ticket.state), colour=state.get("colour"), href=f"/tickets/{ticket.ticket_id}",
                     title=ticket.title, finished=bool(state.get("met")))
    elif became == POST:
        post = await post_of(db, ref)
        sent = post is not None and post.platform in SENT_PLATFORMS
        label = "not there any more" if post is None else "published" if sent else "draft" if post.platform in DRAFT_PLATFORMS else "not published"
        shown.update(label=label, href="/social" if post else None, finished=sent)
    elif became == FILE:
        path = file_of(root, ref)
        shown.update(label="written" if path else "not there any more", finished=path is not None,
                     href=f"/soul?group=files&doc=memories/{path}" if path else None)
    return shown


async def ideas(db, since: datetime | None, limit: int, root, private_kept: bool) -> dict:
    """The ideas of a period by brainstorm, newest first, with what became of each, and how many went how far."""
    rows = (await db.execute(
        select(ActivityLog.action, ActivityLog.details, ActivityLog.created_at)
        .where(ActivityLog.action.in_((STARTED, ADDED, FOLLOWED))).order_by(ActivityLog.created_at.desc()).limit(_MOST_ROWS)
    )).all()
    sessions, followed, found, first_said = {}, defaultdict(list), {}, None
    for action, details, at in reversed(rows):
        details = details if isinstance(details, dict) else {}
        if action == STARTED and details.get("session_id"):
            sessions[details["session_id"]] = {"topic": details.get("topic"), "goal": details.get("goal") or None, "at": at}
        elif action == FOLLOWED and details.get("became") in BECAME:
            first_said = first_said or at
            followed[details.get("idea_id")].append({
                "became": details["became"], "ref": details.get("ref"), "note": details.get("note"), "by": details.get("by"), "at": at.isoformat()})
        elif action == ADDED and (named := idea_id_of(details)):
            found[named] = {"idea_id": named, "session_id": details["session_id"], "text": details["idea"].get("text") or "",
                            "category": details["idea"].get("category"), "at": at}
    shown = [idea for idea in found.values() if since is None or idea["at"] >= since]
    held = {key: one for key, one in sessions.items() if since is None or one["at"] >= since}
    tickets = await _tickets(db, {said["ref"] for idea in shown for said in followed[idea["idea_id"]] if said["became"] == TICKET and said["ref"]})
    counts = dict.fromkeys(("chosen", "became", "finished", "dropped", "unsaid"), 0)
    for idea in shown:
        idea["outcomes"] = [await _outcome(db, said, tickets, root, private_kept) for said in followed[idea["idea_id"]]]
        named = {said["became"] for said in idea["outcomes"]}
        # The last word counts: an idea is unsaid, dropped or chosen, and only a chosen one became something.
        if not named:
            counts["unsaid"] += 1
        elif idea["outcomes"][-1]["became"] == DROPPED:
            counts["dropped"] += 1
        else:
            counts["chosen"] += 1
            counts["became"] += bool(named & set(NEEDS_REF))
            counts["finished"] += any(said["finished"] for said in idea["outcomes"])
    by_session = defaultdict(list)
    for idea in shown:
        by_session[idea["session_id"]].append({**idea, "at": idea["at"].isoformat()})
    order = sorted({*by_session, *held}, reverse=True, key=lambda key: (sessions.get(key) or {}).get("at") or found[by_session[key][0]["idea_id"]]["at"])
    return {
        "since": since.isoformat() if since else None, "brainstorms": len(order), "ideas": len(shown), **counts,
        # Before the first of these rows nothing recorded what became of an idea.
        "said_since": first_said.isoformat() if first_said else None,
        "without_an_idea": sum(1 for key in order if not by_session.get(key)),
        "items": [{"session_id": key, "topic": (sessions.get(key) or {}).get("topic"), "goal": (sessions.get(key) or {}).get("goal"),
                   "at": sessions[key]["at"].isoformat() if key in sessions else by_session[key][0]["at"], "ideas": by_session.get(key, [])}
                  for key in order[:limit]],
    }


async def tools(db, since: datetime | None, names: list[str], candidates, normal) -> list[dict]:
    """Each creative skill: on how many days of the period it was used, when it was last used, and which agents hold it.

    Days, not calls: one call leaves one or two rows, so a count of rows is no count of uses.
    """
    skill = func.lower(func.replace(func.coalesce(ActivityLog.skill, ""), "-", "_"))
    day = func.date(func.timezone("UTC", ActivityLog.created_at))
    rows = (await db.execute(select(skill, day, func.max(ActivityLog.created_at)).where(skill.in_(sorted(candidates))).group_by(skill, day))).all()
    holders = (await db.execute(select(EngineAgentState.agent_id, EngineAgentState.skills).where(EngineAgentState.enabled.is_(True)))).all()
    days, last = defaultdict(set), {}
    for name, when, latest in rows:
        name = normal(name)
        last[name] = max(last.get(name, latest), latest)
        if since is None or latest >= since:
            days[name].add(when)
    return [{"skill": name, "days_used": len(days[name]), "last_used": last[name].isoformat() if name in last else None,
             "agents": sorted(agent for agent, skills in holders if name in {normal(held) for held in skills or []})} for name in names]


def since_days(days: int) -> datetime | None:
    return datetime.now(timezone.utc) - timedelta(days=days) if days else None
