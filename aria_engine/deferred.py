"""
Deferred loading (S-271): a request carries the tools an agent uses and the rules it must always see.

ARIA_DEFERRED_LOADING says for whom: ``home`` (the default) for the requests a model at home reads, where every token
costs time; a request to the cloud is paid by the call, so it carries every tool and needs no search. ``always`` for both,
``off`` for none: then every request is what it is without this module.
On, for an agent that is not isolated:

- Tools. The carried set is a projection, never a typed list: the tools the agent called with
  success in the last ARIA_DEFERRED_WINDOW_DAYS whole days (aria_data.skill_invocations, written by both
  tool loops), the tools it pinned and the core of ARIA_ALWAYS_LOADED_TOOLS. Every other tool it holds is deferred: its name stays
  in view, and deferred__find_tool sends its manual with the next request of the same turn. Nothing is
  dropped. An agent with fewer than ARIA_DEFERRED_MIN_CALLS such calls carries everything. What may run is decided where it was: the capability map of the tool loops and the
  consent gate of ToolRegistry.execute.
- Documents. IDENTITY.md and SOUL.md stay whole. In any other mind file the reference part is what
  the file itself folds into <details>, cut at its headings. A section that names a rule word
  (ARIA_ALWAYS_LOADED_WORDS) stays in the prompt; any other moves and is listed there with the call
  that returns it, deferred__read_reference. Only with ``always``.

Pins are kept in agent_state.metadata["pinned_tools"]: deferred__unpin_tool removes a name, and a
name the agent no longer holds leaves the list the next time it is written.

After much exploring the carried set is long for a week. deferred__put_away shortens it at once: the names stand in
agent_state.metadata["put_away_tools"] until the tool is called with success again. It takes nothing from the agent.

A prompt that lists moved sections always has the call that returns them: a session created while
the setting was on keeps deferred__read_reference, and only that, after it is switched off.
"""
import difflib
import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from aria_engine import tool_finder
from aria_engine.tool_registry import ToolResult, metadata_marks_isolated

logger = logging.getLogger("aria.engine.deferred")

ENGINE_SKILL = "deferred"  # the tools the engine answers itself: no folder under aria_skills
FIND = f"{ENGINE_SKILL}__find_tool"
PIN = f"{ENGINE_SKILL}__pin_tool"
UNPIN = f"{ENGINE_SKILL}__unpin_tool"
AWAY = f"{ENGINE_SKILL}__put_away"
READ = f"{ENGINE_SKILL}__read_reference"
OWN = (FIND, PIN, UNPIN, AWAY, READ)
TEAM_LEAD = "agent_manager__retire_team_member"  # who holds this may also tidy the list of another agent
REFERENCE_HEADING = "## Reference parts (moved out of this prompt by the server)"
PINS_KEY = "pinned_tools"
HOME, ALWAYS = "home", "always"
AWAY_KEY = "put_away_tools"  # {tool: when}, beside the pins
WHOLE_FILES = frozenset({"IDENTITY.md", "SOUL.md"})
FOUND_PER_CALL = 8  # the schemas one search adds to a turn, found by words
FOUND_BY_MEANING = 5  # by meaning the right one stands further up: fewer manuals do

_HEADING = re.compile(r"#{1,2} +(.*?)\s*")
_WORD = re.compile(r"[a-z0-9]+")


def mode(config: Any) -> str:
    """off, home (only for a model at home: a request to the cloud costs a call, so it brings every tool) or always."""
    value = str(getattr(config, "deferred_loading", "") or "").strip().lower()
    return HOME if value == HOME else ALWAYS if value in (ALWAYS, "true", "1", "yes") else "off"


def is_on(config: Any) -> bool:
    """Whether every request is light, so that the reference parts leave the prompt too. The prompt is written once for
    a session, before it is known who answers: with ``home`` it stays whole."""
    return mode(config) == ALWAYS


def _at_home(model: str | None) -> bool:
    from aria_models.loader import get_model_entry

    return (get_model_entry(str(model or "")) or {}).get("tier") == "local"


def _window_days(config: Any) -> int:
    return max(1, int(config.deferred_window_days))


def _core(config: Any, held: Any) -> set[str]:
    """The held tools that are carried whatever the agent used: named one by one, or by their skill."""
    named = {name.strip() for name in str(getattr(config, "always_loaded_tools", "") or "").split(",")} - {""}
    return {name for name in held if name in named or name.partition("__")[0] in named}


def _rule_words(config: Any) -> list[str]:
    raw = str(getattr(config, "always_loaded_words", "") or "")
    return [word.strip().casefold() for word in raw.split(",") if word.strip()]


# ── Documents ─────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Part:
    """One section of the reference part of a mind file."""
    file: str
    number: int  # its place among the reference sections of the file, from 1
    title: str
    text: str
    moved: bool  # left out of the prompt; False when it names a rule word and stays

    @property
    def id(self) -> str:
        return f"{self.file}#{self.number}"

    @property
    def call(self) -> str:
        return f'{READ}({{"part": "{self.id}"}})'


def split_mind_file(filename: str, text: str, config: Any) -> tuple[str, list[Part]]:
    """A mind file as a prompt carries it under deferred loading, and the sections of its reference part.

    The reference part is what the file folds into <details>, cut at its level 1 and 2 headings. A
    section that names a rule word stays in the returned text; any other is left out of it and has
    ``moved`` set. IDENTITY.md, SOUL.md, the text outside the blocks, the lines that open and close
    a block and a block the file never closes stay as written.
    """
    if filename in WHOLE_FILES or "<details" not in text:
        return text, []
    words = _rule_words(config)
    kept: list[str] = []
    parts: list[Part] = []
    opening: list[str] | None = None  # the lines of the open block before its first heading
    sections: list[tuple[str, list[str]]] = []
    fenced = False
    for line in text.split("\n"):
        bare = line.strip()
        if bare.startswith("```"):
            fenced = not fenced
        heading = None if fenced else _HEADING.fullmatch(line)
        if opening is None:
            if not fenced and bare.startswith("<details"):
                opening, sections = [line], []
            else:
                kept.append(line)
        elif not fenced and bare.startswith("</details"):
            kept.extend(opening)
            for title, lines in sections:
                body = "\n".join(lines)
                moved = not any(word in body.casefold() for word in words)
                parts.append(Part(filename, len(parts) + 1, title, body.rstrip("\n"), moved))
                if not moved:
                    kept.extend(lines)
            kept.append(line)
            opening = None
        elif heading:
            sections.append((heading.group(1), [line]))
        elif sections:
            sections[-1][1].append(line)
        else:
            opening.append(line)
    if opening is not None:  # never closed: nothing of it moves
        kept.extend(opening)
        for _, lines in sections:
            kept.extend(lines)
    return "\n".join(kept), parts


def reference_index(moved: list[Part]) -> str:
    """The server's list of the reference sections that moved, each with the call that returns it."""
    lines = [
        REFERENCE_HEADING,
        "These reference sections of your mind files are not loaded with this prompt. Nothing was "
        "removed: each one is returned whole by the call on its line. The rules above stay loaded "
        "on every call.",
    ]
    lines += [f"- {part.call} · {part.title} ({len(part.text):,} chars)" for part in moved]
    return "\n".join(lines)


# ── Tools ─────────────────────────────────────────────────────────────────────

class TurnTools:
    """What one turn sends and how a call of it runs: the registry's own while the setting is off."""

    def __init__(
        self,
        registry: Any,
        carried: list[dict[str, Any]] | None,
        allowed_skills: list[str] | None,
        deferred: "_DeferredTurn | None" = None,
        scope_id: str | None = None,
        at_home: list[dict[str, Any]] | None = None,
    ):
        self._registry = registry
        self._deferred = deferred
        self.carried = carried
        self.at_home = at_home  # what a model at home gets in place of ``carried``; None when it gets the same
        self.allowed_skills = allowed_skills
        self.scope_id = str(scope_id or "").strip() or None

    def for_model(self, model: str | None) -> list[dict[str, Any]] | None:
        """The list this model gets when it answers itself: its size counts against its context."""
        return self.at_home if self.at_home is not None and _at_home(model) else self.carried

    async def execute(self, tool_call_id: str, function_name: str, arguments: str | dict[str, Any]) -> ToolResult:
        """Run one call of the turn: the engine answers its own tools, the registry every other, as before."""
        if self._deferred is not None:
            answer = await self._deferred.answer(tool_call_id, function_name, arguments)
            if answer is not None:
                return answer
        kwargs = {
            "tool_call_id": tool_call_id,
            "function_name": function_name,
            "arguments": arguments,
        }
        try:
            import inspect
            if "scope_id" in inspect.signature(self._registry.execute).parameters:
                kwargs["scope_id"] = self.scope_id
        except (TypeError, ValueError):
            pass
        return await self._registry.execute(**kwargs)


async def tools_for_turn(
    config: Any,
    registry: Any,
    db_factory: Callable,
    agent_id: str | None,
    tools: list[dict[str, Any]] | None,
    allowed_skills: list[str] | None,
    system_prompt: str | None = None,
    scope_id: str | None = None,
) -> TurnTools:
    """The tools of one turn of ``agent_id``: ``tools`` as they are, or the carried set and the engine's tools.

    As they are when the setting is off, for an isolated agent or no agent, and when a lookup fails;
    the lookups use a database session of their own, so a failure costs the turn nothing. An agent
    with no successful call in the window and no pin has nothing to project from: every tool is
    carried. A session whose prompt lists moved reference sections keeps the call that returns them
    when the setting is off, and nothing else of this module.
    """
    whole = TurnTools(registry, tools, allowed_skills, scope_id=scope_id)
    on = mode(config) != "off"
    if not tools or not (on or REFERENCE_HEADING in (system_prompt or "")):
        return whole
    try:
        async with db_factory() as db:
            metadata = await _agent_metadata(db, agent_id)
            if metadata is None:
                return whole
            least = int(getattr(config, "deferred_min_calls", 0) or 0)
            called = await _called_with_success(db, agent_id, _window_days(config), *([least] if least else [])) if on else set()
            away = await _still_away(db, agent_id, metadata.get(AWAY_KEY)) if on else set()
        held = {tool["function"]["name"]: tool for tool in tools}
        # Too little work to know what this agent uses: every tool is carried.
        pins = set(metadata.get(PINS_KEY) or [])
        known = (called | pins) & held.keys() if on and called is not None else set()
        keep = known - (away - pins) | _core(config, held) if known else set(held)
    except Exception as exc:
        logger.warning("Deferred loading skipped for agent %s, every tool is carried: %s", agent_id, exc)
        return whole
    if on:
        tool_finder.warm(tools)  # in the background: the first search shall not wait
    only_home = mode(config) == HOME
    if only_home and not known and REFERENCE_HEADING not in (system_prompt or ""):
        return whole  # nothing to leave out: a search would find nothing
    turn = _DeferredTurn(config, db_factory, agent_id, metadata, held, keep, OWN if on else (READ,))
    return TurnTools(
        registry, [*tools, *turn.own_schemas(READ)] if only_home and REFERENCE_HEADING in (system_prompt or "") else
        tools if only_home else turn.carried,
        [*allowed_skills, ENGINE_SKILL] if allowed_skills else allowed_skills, turn,
        scope_id=scope_id, at_home=turn.carried if only_home else None,
    )


async def _agent_metadata(db: Any, agent_id: str | None) -> dict[str, Any] | None:
    """The agent's metadata; None when its tools stay as they are: no agent, or one declared isolated."""
    if not agent_id:
        return None
    from db.models import EngineAgentState
    from sqlalchemy import select

    result = await db.execute(
        select(EngineAgentState.metadata_json).where(EngineAgentState.agent_id == agent_id)
    )
    row = result.first()
    metadata = row[0] if row else {}
    if metadata_marks_isolated(metadata):
        return None
    return metadata if isinstance(metadata, dict) else {}


def _today() -> datetime:
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


async def _called_with_success(db: Any, agent_id: str, days: int, least: int = 0) -> set[str] | None:
    """The tools the agent called with success in the ``days`` days before today (UTC). A tool that only refused is not one.

    Whole days, so the list changes once a day: it stands at the head of the request, and a model server that keeps
    what it has read starts again from there when it changes.
    None when it made fewer than ``least`` such calls: a new agent has not shown yet what it uses.
    """
    from db.models import SkillInvocation
    from sqlalchemy import func, select

    today = _today()
    its_own = (SkillInvocation.agent_id == agent_id, SkillInvocation.success.is_(True),
               SkillInvocation.created_at >= today - timedelta(days=days), SkillInvocation.created_at < today)
    if least and int((await db.execute(select(func.count()).select_from(SkillInvocation).where(*its_own))).scalar_one()) < least:
        return None
    result = await db.execute(select(SkillInvocation.tool_name).distinct().where(*its_own))
    return {row[0] for row in result.fetchall()}


async def _still_away(db: Any, agent_id: str, away: Any) -> set[str]:
    """The tools put away and not called with success since. Like the window it looks at whole days before today."""
    if not isinstance(away, dict) or not away:
        return set()
    from db.models import SkillInvocation
    from sqlalchemy import func, select

    result = await db.execute(
        select(SkillInvocation.tool_name, func.max(SkillInvocation.created_at))
        .where(SkillInvocation.agent_id == agent_id, SkillInvocation.success.is_(True),
               SkillInvocation.tool_name.in_(list(away)), SkillInvocation.created_at < _today())
        .group_by(SkillInvocation.tool_name)
    )
    last = {row[0]: row[1] for row in result.fetchall()}
    return {name for name, when in away.items() if name not in last or last[name] <= datetime.fromisoformat(when)}


async def _use(db: Any, agent_id: str, days: int) -> list[tuple[str, int]]:
    """The tools the agent called with success in the window and today, with the number of calls, the least used first."""
    from db.models import SkillInvocation
    from sqlalchemy import func, select

    result = await db.execute(
        select(SkillInvocation.tool_name, func.count())
        .where(SkillInvocation.agent_id == agent_id, SkillInvocation.success.is_(True),
               SkillInvocation.created_at >= _today() - timedelta(days=days))
        .group_by(SkillInvocation.tool_name)
    )
    return sorted(((row[0], int(row[1])) for row in result.fetchall() if not row[0].startswith(f"{ENGINE_SKILL}__")),
                  key=lambda use: (use[1], use[0]))


def _schema(name: str, description: str, argument: str, about: str, required: bool = True) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {argument: {"type": "string", "description": about}},
                "required": [argument] if required else [],
            },
        },
    }


def _score(words: list[str], tool: dict[str, Any]) -> tuple[int, int]:
    """How a tool answers a search: how many of the words it has, and their weight.

    A word that begins a word of the tool's name weighs three, of its description one.
    """
    function = tool["function"]
    name = _WORD.findall(function["name"].lower())
    description = _WORD.findall(str(function.get("description") or "").lower())

    def begins(word: str, text: list[str]) -> bool:
        return any(piece.startswith(word) for piece in text)

    weights = [3 if begins(word, name) else 1 if begins(word, description) else 0 for word in words]
    return sum(1 for weight in weights if weight), sum(weights)


class _DeferredTurn:
    """One turn under deferred loading: the carried list, which grows as tools are found, and the engine's tools."""

    def __init__(
        self,
        config: Any,
        db_factory: Callable,
        agent_id: str,
        metadata: dict[str, Any],
        held: dict[str, dict[str, Any]],
        keep: set[str],
        own: tuple[str, ...],
    ):
        self._config = config
        self._db_factory = db_factory
        self._agent_id = agent_id
        self._mind_files = metadata.get("mind_files")
        self._held = held
        self._deferred = {name: tool for name, tool in held.items() if name not in keep}
        answers = {FIND: self._find, PIN: self._pin, UNPIN: self._unpin, AWAY: self._put_away, READ: self._read}
        self._own = {name: answers[name] for name in own}
        self._carried_while = (
            f"listed while you called it with success in the last {_window_days(config)} days or it belongs to the core, "
            f"found with {FIND} otherwise"
        )
        # Registry order, then the engine's tools, then what the turn finds: the head of the list
        # is the same from one request of the turn to the next.
        self.carried = [tool for name, tool in held.items() if name in keep] + [
            schema for schema in self._own_schemas() if schema["function"]["name"] in self._own
        ]

    def own_schemas(self, *names: str) -> list[dict[str, Any]]:
        return [schema for schema in self._own_schemas() if schema["function"]["name"] in names]

    def _own_schemas(self) -> list[dict[str, Any]]:
        by_skill: dict[str, list[str]] = {}
        for name in self._deferred:
            skill, _, tool = name.partition("__")
            by_skill.setdefault(skill, []).append(tool or skill)
        # By name: what she cannot see she does not look for.
        put_away = _schema(
            AWAY,
            "Shorten a tool list that grew too long after much exploring. Nothing is lost: a tool put away is listed by name, "
            f"{FIND} brings it, and it is carried again the day after you call it with success. Without names you get what was "
            "used and how often, the least used first. The core stays. One call is the whole cost, so name whole skills and do it in "
            "one go; a model at home reads the changed list once more. In doubt about a large clear-out you can ask a roundtable, "
            "which costs several requests; for a few tools it costs more than it saves.",
            "names", "Tools (skill__method) or whole skills, separated by commas.", required=False,
        )
        put_away["function"]["parameters"]["properties"]["agent_id"] = {
            "type": "string", "description": "An agent of your team whose list you tidy. Leave it out for your own."}
        shelf = "; ".join(f"{skill}__: {', '.join(sorted(names))}" for skill, names in sorted(by_skill.items()))
        return [
            _schema(
                FIND,
                f"Find a tool you hold that is not listed in this request. {len(self._deferred)} of your "
                f"tools are deferred, by skill: {shelf or 'none'}. They stay yours: a tool found here is "
                "sent with your next request in this same turn, so you call it right after. Say in everyday words "
                "what you want to do, in any language. A call by its full name, skill__tool, works too: when an argument is wrong "
                "the answer says so, and its manual is in your next request.",
                "query", "What you want to do, or words of a tool's name.", required=False,
            ),
            _schema(
                PIN,
                "Keep one of your tools listed in every request of yours, whether you called it lately or not.",
                "name", "The exact tool name, as skill__method.",
            ),
            _schema(
                UNPIN,
                f"Take back a pin. The tool stays yours: {self._carried_while}.",
                "name", "The exact tool name, as skill__method.",
            ),
            put_away,
            _schema(
                READ,
                "Return one reference section of your mind files that the server moved out of your system "
                "prompt. The prompt lists each moved section with its call.",
                "part", 'The id from that list, such as "TOOLS.md#3". A file name alone lists the sections of that file.',
            ),
        ]

    async def answer(
        self, tool_call_id: str, function_name: str, arguments: str | dict[str, Any],
    ) -> ToolResult | None:
        """The answer to one of the engine's tools; None for any other call, which the registry runs."""
        own = self._own.get(function_name)
        if own is None:
            self._load(function_name)  # called by its name without a search: listed for the rest of the turn
            return None
        start = time.monotonic()
        try:
            args = json.loads(arguments or "{}") if isinstance(arguments, str) else arguments
            payload = await own(args if isinstance(args, dict) else {})
        except Exception as exc:
            payload = {"error": str(exc)}
        return ToolResult(
            tool_call_id=tool_call_id,
            name=function_name,
            content=json.dumps(payload, ensure_ascii=False),
            success="error" not in payload,
            duration_ms=int((time.monotonic() - start) * 1000),
            error_type="DeferredToolError" if "error" in payload else None,
        )

    def _load(self, name: str) -> bool:
        """List a deferred tool from the next request of this turn on. False when it is listed already."""
        tool = self._deferred.pop(name, None)
        if tool is None:
            return False
        self.carried.append(tool)
        return True

    async def _find(self, args: dict[str, Any]) -> dict[str, Any]:
        words = _WORD.findall(str(args.get("query") or "").lower())
        words = [word for word in words if len(word) > 2] or words  # "of", "de", "ca" begin many other words
        if not words:
            return {"deferred": sorted(self._deferred), "note": "Search with words of a name to have its tool sent."}
        scores = {name: _score(words, tool) for name, tool in self._held.items()}
        # The tools that have every word; when none has, the tools that have any.
        every = [name for name, (hits, _) in scores.items() if hits == len(words)]
        ranked = sorted(
            every or (name for name, (hits, _) in scores.items() if hits),
            key=lambda name: (-scores[name][1], len(name), name),
        )
        together = await tool_finder.ranked(str(args["query"]), self._held, ranked)
        if together is not None:
            ranked = together[:FOUND_BY_MEANING]
        deferred = [name for name in ranked if name in self._deferred]
        found = [
            {"name": name, "description": self._held[name]["function"].get("description", "")}
            for name in deferred[:FOUND_PER_CALL]
        ]
        for entry in found:
            self._load(entry["name"])
        return {
            "found": found,
            "already_listed": [name for name in ranked if name not in deferred][:FOUND_PER_CALL],
            "more_matches": max(0, len(deferred) - FOUND_PER_CALL),
            "matched_by": "words" if together is None else "meaning",
            "note": (
                "A found tool is in your next request of this same turn: call it by its exact name. "
                "Nothing useful? Use other words, or an empty query for every deferred name."
            ),
        }

    async def _pin(self, args: dict[str, Any]) -> dict[str, Any]:
        name = str(args.get("name") or "")
        if name not in self._held:
            return {
                "error": f"You hold no tool named {name!r}",
                "close": difflib.get_close_matches(name, self._held, n=3),
            }
        pins = await self._write_pins(lambda pins: sorted({*pins, name}))
        self._load(name)
        return {"pinned": name, "pins": pins, "note": f"Listed in every request of yours until {UNPIN}."}

    async def _unpin(self, args: dict[str, Any]) -> dict[str, Any]:
        name = str(args.get("name") or "")
        pins = await self._write_pins(lambda pins: [pin for pin in pins if pin != name])
        return {"unpinned": name, "pins": pins, "note": f"It stays yours: {self._carried_while}."}

    async def _write_pins(self, change: Callable[[list[str]], list[str]]) -> list[str]:
        """Apply ``change`` to the agent's pins and store them. A name it no longer holds leaves the list here."""
        def write(metadata: dict[str, Any]) -> None:
            metadata[PINS_KEY] = change([name for name in metadata.get(PINS_KEY) or [] if name in self._held])

        return (await self._write_row(self._agent_id, write))[PINS_KEY]

    async def _write_row(self, agent_id: str, change: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        """Change the metadata in the row of an agent that is not isolated, and store it."""
        from db.models import EngineAgentState
        from sqlalchemy import select

        async with self._db_factory() as db:
            result = await db.execute(
                select(EngineAgentState).where(EngineAgentState.agent_id == agent_id).with_for_update()
            )
            agent = result.scalar_one_or_none()
            if agent is None or metadata_marks_isolated(agent.metadata_json):
                raise LookupError(f"the agent {agent_id!r} has no row that keeps this")
            metadata = dict(agent.metadata_json or {})
            change(metadata)
            agent.metadata_json = metadata
            await db.commit()
        return metadata

    async def _put_away(self, args: dict[str, Any]) -> dict[str, Any]:
        whose = str(args.get("agent_id") or "").strip() or self._agent_id
        if whose != self._agent_id and TEAM_LEAD not in self._held:
            return {"error": "Only the agent that leads the team tidies the list of another agent"}
        days = _window_days(self._config)
        async with self._db_factory() as db:
            metadata = await _agent_metadata(db, whose)
            if metadata is None:
                return {"error": f"The tools of {whose!r} are fixed"}
            use = await _use(db, whose, days)
        there = {name for name, _ in use} | set(metadata.get(PINS_KEY) or [])
        core = _core(self._config, there)
        named = {name.strip() for name in str(args.get("names") or "").split(",")} - {""}
        if not named:
            return {"agent_id": whose, "days": days, "used": [{"name": name, "calls": calls} for name, calls in use if name not in core],
                    "core": sorted(core), "pinned": metadata.get(PINS_KEY) or []}
        gone = {name for name in there - core if name in named or name.partition("__")[0] in named}
        if not gone:
            return {"error": "None of these was used lately or pinned, or it belongs to the core",
                    "close": sorted({near for name in named for near in difflib.get_close_matches(name, there - core, n=3)})}
        now = datetime.now(timezone.utc)

        def write(row: dict[str, Any]) -> None:
            # What was put away longer ago than the window has left it by itself.
            old = {name: when for name, when in (row.get(AWAY_KEY) or {}).items()
                   if datetime.fromisoformat(when) > now - timedelta(days=days + 1)}
            row[AWAY_KEY] = {**old, **dict.fromkeys(sorted(gone), now.isoformat())}
            row[PINS_KEY] = [name for name in row.get(PINS_KEY) or [] if name not in gone]

        await self._write_row(whose, write)
        return {"agent_id": whose, "put_away": sorted(gone), "still_there": len(there - gone),
                "note": "From the next turn on. A tool called with success again is back the day after."}

    async def _read(self, args: dict[str, Any]) -> dict[str, Any]:
        from aria_engine.prompts import PromptAssembler

        asked = str(args.get("part") or "")
        file, _, wanted = (piece.strip() for piece in asked.partition("#"))
        own = self._mind_files if isinstance(self._mind_files, list) and self._mind_files else None
        mind_files = own or list(PromptAssembler.MIND_FILE_SECTIONS)
        if file not in mind_files:
            return {"error": f"{file!r} is not one of your mind files", "mind_files": mind_files}
        text = PromptAssembler(self._config)._load_soul_file(file) or ""
        parts = split_mind_file(file, text, self._config)[1]
        part = next((part for part in parts if wanted == str(part.number)), None) or next(
            (part for part in parts if wanted and wanted.casefold() in part.title.casefold()), None,
        )
        if part is not None:
            return {"part": part.id, "title": part.title, "content": part.text}
        listed = [{"part": part.id, "title": part.title, "in_your_prompt": not part.moved} for part in parts]
        if wanted:
            return {"error": f"No reference section {asked!r}", "parts": listed}
        return {"file": file, "parts": listed}
