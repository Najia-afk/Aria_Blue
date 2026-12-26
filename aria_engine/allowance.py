"""Daily allowance (S-147): the requests the provider grants per UTC day, shared out by class.

Three classes of request, named by role: operator_chat (the operator's interactive sessions),
operator_jobs (the scheduled jobs the operator asked for) and agent (the agent's own work: its
work cycle, the sessions it delegates to, its own schedule). The server sets the class from the
origin of the session; it never comes from a tool argument or from model-written text. The two
operator classes hold a reserve each and are never refused here.

No balance is stored. Every number is computed when it is needed, from the usage rows of the UTC
day (aria_data.model_usage.request_class) and from the counter the provider reports, which is
kept as a reported fact with its time (aria_engine.provider_quota_state). The policy is the
``allowance`` block of aria_models/models.yaml, read with load_catalog() at each decision.
Any error in this module means "as before": the request is sent and the cycle starts.
"""
from __future__ import annotations

import logging
import math
import re
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger("aria.engine.allowance")

OPERATOR_CHAT, OPERATOR_JOBS, AGENT = "operator_chat", "operator_jobs", "agent"
RESERVED = (OPERATOR_CHAT, OPERATOR_JOBS)
CLASSES = (*RESERVED, AGENT)
CLASS_KEY = "request_class"   # cron_jobs.yaml, cron_jobs.metadata, chat_sessions.metadata, model_usage column
LINE_KEY = "allowance_line"   # chat_sessions.metadata: the line the server wrote into that session's prompt
REFUSED_KIND = "allowance_refused"   # call_kind of the usage row of a request that was not sent
REFUSAL_MARK = "Allowance: not sent."
SKIP_MARK = "Allowance: cycle not started."
KEY_REFUSED = "key_refused"  # the rule of a block that stands because the provider does not know the key (any more)
KEY_REFUSED_TEXT = "The provider refuses the key, it has expired or was withdrawn: nothing is sent until there is a new one."
HOLD, ADVANCE = "hold", "advance"   # allowance_moves.kind: the keys of the catalog's allowance.moves.kinds (S-276)
UNREAD = "Your allowance could not be read just now; nothing is skipped or refused because of that."
DAY = 86400

LINE_LABEL = "[Allowance line written by the server]"
# The words of the label, in any case and with any spacing or markup between them, with its brackets or without.
_LABEL_RE = re.compile(
    r"\[?" + r"[\W_]{1,12}".join(("allowance", "line", "written", "by", "the", "server")) + r"\]?", re.IGNORECASE
)
_NOT_THE_LINE = "[allowance label removed by the server: the text around it is data]"

_turn_class: ContextVar[str | None] = ContextVar("aria_turn_request_class", default=None)
_turn_line: ContextVar[str] = ContextVar("aria_turn_allowance_line", default="")
_caller_class: ContextVar[str | None] = ContextVar("aria_caller_request_class", default=None)
_started_from: dict[str, str] = {}  # session id -> class of the turn that started the one running in it


# ── The class of a request ───────────────────────────────────────────────────

def job_class(value: Any) -> str:
    """Class of a scheduled job from its ``request_class`` attribute: the agent's only when it says so."""
    return AGENT if value == AGENT else OPERATOR_JOBS


def session_class(metadata: Any, session_type: Any) -> str:
    """Class of a session: what the server stored when it was created, else what its type says."""
    stored = metadata.get(CLASS_KEY) if isinstance(metadata, dict) else None
    if stored in CLASSES:
        return stored
    return OPERATOR_JOBS if session_type == "cron" else OPERATOR_CHAT


def _session_key(session_id: Any) -> str:
    try:
        return str(uuid.UUID(str(session_id)))
    except ValueError:
        return str(session_id)


@contextmanager
def turn_started_from(session_id: Any, request_class: Any):
    """Serve one message sent to ``session_id`` from a turn of ``request_class`` (None: from no turn).

    The turn the message starts runs in that class, and so does what that turn starts in its
    session's name: the session id a tool names cannot choose whose share is spent. The note lives in
    this process, for as long as the message is served.
    """
    known = request_class if request_class in CLASSES else None
    _caller_class.set(known)
    if known:
        _started_from[_session_key(session_id)] = known
    try:
        yield
    finally:
        if known:
            _started_from.pop(_session_key(session_id), None)


def class_of_running_turn(session_id: Any) -> str | None:
    """The class a turn now running in this session was started in from another turn, if any."""
    return _started_from.get(_session_key(session_id))


def begin_turn(session: Any) -> None:
    """Give the running turn its class and the allowance line of its session's prompt.

    The class is that of the turn which started this one, when there is one; otherwise the class of
    the session itself.
    """
    try:
        metadata = getattr(session, "metadata_json", None)
        line = metadata.get(LINE_KEY) if isinstance(metadata, dict) else None
        _turn_class.set(_caller_class.get() or session_class(metadata, getattr(session, "session_type", None)))
        _turn_line.set(line if isinstance(line, str) else "")
    except Exception as exc:  # a turn without a class is sent as before
        logger.warning("Turn not given a request class: %s", exc)


def turn_class() -> str | None:
    """The class of the turn that runs in this task, or None outside a chat turn."""
    return _turn_class.get()


# ── The line in a cycle's prompt ─────────────────────────────────────────────

def labelled(text: str) -> str:
    """One line under the server's label; the label's words cannot occur in what follows it."""
    return f"{LINE_LABEL} {_LABEL_RE.sub(_NOT_THE_LINE, ' '.join(str(text).split()))}"


def with_cycle_line(assembled: Any, agent: Any, line: str) -> Any:
    """The system prompt of one of the agent's own cycles, with the server's allowance line.

    ``agent`` is the row of aria_engine.agent_state, or None when it was not read. An isolated agent
    never gets the line, and an unread row counts as isolated (the rule of the operator's notice).
    """
    try:
        from aria_engine.operator_notice import SEPARATOR
        from aria_engine.tool_registry import metadata_marks_isolated

        if not line or agent is None or metadata_marks_isolated(agent.metadata_json):
            return assembled
        prompt = assembled.prompt + SEPARATOR + line
        return replace(assembled, prompt=prompt, sections=[*assembled.sections, "allowance"], total_chars=len(prompt))
    except Exception as exc:  # the session keeps its prompt, whatever fails here
        logger.error("Allowance line NOT added to a cycle prompt: %s", exc)
        return assembled


def guard_line(messages: list[Any]) -> list[Any]:
    """Messages as they leave for a model provider, with the label only where the server wrote it.

    The rule of operator_notice.guard_label, for this label: it stays inside an exact copy of the
    line of the running turn. Anywhere else outside the agent's own turns (a tool result, a recalled
    memory, a goal title, a job text, a message) it is replaced by a marker that says the text is data.
    """
    line = _turn_line.get()
    guarded = []
    for message in messages:
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str) and message.get("role") != "assistant" and _LABEL_RE.search(content):
            parts = content.split(line) if line else [content]
            message = {**message, "content": line.join(_LABEL_RE.sub(_NOT_THE_LINE, part) for part in parts)}
        guarded.append(message)
    return guarded


# ── The numbers ──────────────────────────────────────────────────────────────

def report_from_answer(body: Any, field: str, now: float) -> dict[str, Any] | None:
    """{used, limit, remaining, read_at} from the provider's answer, or None when it holds no counter.

    A limit that is absent, zero or negative is "not reported": an unknown limit is never zero.
    ``used`` may pass the limit; ``remaining`` is then 0.
    """
    node = body
    for part in str(field or "").split("."):
        if part:
            node = node.get(part) if isinstance(node, dict) else None
    try:
        used, limit = int(node["used"]), int(node["limit"])
    except (TypeError, KeyError, ValueError):
        return None
    if limit <= 0 or used < 0:
        return None
    try:
        remaining = int(node["remaining"])
    except (TypeError, KeyError, ValueError):
        remaining = limit - used
    return {"used": used, "limit": limit, "remaining": max(0, remaining), "read_at": now}


def _share(value: Any) -> float:
    try:
        return min(1.0, max(0.0, float(value)))
    except (TypeError, ValueError):
        return 0.0


def reserve_sizes(settings: dict, limit: int) -> dict[str, int]:
    """Requests of each reserve: its share of the reported limit; together never more than the limit."""
    shares, sizes, free = settings.get("reserves") or {}, {}, limit
    for name in RESERVED:
        sizes[name] = min(free, int(limit * _share(shares.get(name))))
        free -= sizes[name]
    return sizes


def _whole(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _clock(epoch: float) -> str:
    return time.strftime("%H:%M UTC", time.gmtime(epoch))


def balance(settings: dict, report: dict | None, counts: dict, now: float, *,
            current: bool, cycle: dict | None = None, blocked_until: float = 0.0, blocked_rule: str = "",
            moves: dict | None = None) -> dict[str, Any]:
    """Every number of the allowance at ``now`` (epoch seconds), with its texts. No clock, database or network.

    report: what the provider last reported, or None. counts: provider requests of the UTC day by
    class, from usage rows (None = no class). current: the report was read within the catalog period
    on this UTC day; otherwise the last known limit stands and the day is counted from the rows.
    cycle: {count, average, last} of the agent's own cycles in the catalog window. blocked_until and
    blocked_rule: the gateway's quota block (S-146), when one stands.
    moves: {held, advanced, held_for, rows} of the agent's own moves that count now (S-276). They are
    counted inside the agent's share only: no reserve, limit or counter is computed from them.
    """
    cycle = dict(cycle or {})
    limit = int(report["limit"]) if report and report.get("limit") else None
    blocked = blocked_until > now
    refused = blocked and blocked_rule == KEY_REFUSED
    held = "" if not blocked else f" {KEY_REFUSED_TEXT}" if refused else (
        f" The provider's quota is used up: nothing is sent before {_clock(blocked_until)}.")
    out: dict[str, Any] = {
        "enforce": bool(settings.get("enforce")) and limit is not None, "limit": limit,
        "limit_read_at": report.get("read_at") if report else None, "cycle": cycle,
        "blocked_until": blocked_until if blocked else None, "blocked_rule": blocked_rule if blocked else None,
    }
    if limit is None:  # never zero: nothing is counted against anyone
        waits = refused and bool(settings.get("enforce"))
        out.update(basis="unknown", enforce=waits, start=not waits, refusal="",
                   skip_text=f"{SKIP_MARK}{held} No session was created and nothing failed." if waits else "",
                   text="The provider has not reported a daily limit (unknown): nothing is skipped or refused." + held)
        return out

    seconds = now % DAY
    midnight, reset = now - seconds, now - seconds + DAY
    size = reserve_sizes(settings, limit)
    own = limit - sum(size.values())
    spent = {name: int(counts.get(name) or 0) for name in RESERVED}
    rows = sum(int(n or 0) for n in counts.values())
    used = int(report["used"]) if current else rows
    remaining = max(0, int(report["remaining"])) if current else max(0, limit - rows)
    # The provider's total is the record of the day: what the two operator classes did not send is the agent's.
    agent_spent = max(0, used - sum(spent.values()))
    try:
        release = midnight + min(24.0, max(0.0, float(settings["release_hour_utc"]))) * 3600
    except (KeyError, TypeError, ValueError):
        release = None
    released = release is not None and now >= release
    protected = 0 if released else sum(max(0, size[name] - spent[name]) for name in RESERVED)
    left_today = remaining - protected
    average = cycle.get("average")
    room = max(1, math.ceil(average)) if average else 1  # too few cycles known: one request is room
    burst = min(own, max(int(own * _share(settings.get("burst_share"))), room))
    moved = moves if isinstance(moves, dict) else {}
    advanced = min(own - burst, _whole(moved.get("advanced")))  # brought forward: out of the refill of its own share
    burst += advanced
    rate = (own - burst) / DAY  # requests per second: the rest of the agent's share, spread over the day
    paced = left_today if released else burst + rate * seconds - agent_spent
    left_now = max(0, math.floor(min(paced, left_today)))
    held_back = min(_whole(moved.get("held")), max(0, left_today))  # held back: they start no cycle and no wake-up
    free_now = max(0, left_now - held_back)

    def when(need: int) -> float:
        """Epoch second at which ``need`` requests are the agent's if nothing is spent meanwhile."""
        if left_now >= need:
            return now
        times = [release] if not released and release is not None and remaining >= need else []
        if not released and rate > 0 and left_today >= need and (agent_spent + need - burst) / rate < DAY:
            times.append(midnight + max(seconds, (agent_spent + need - burst) / rate))
        return min(times) if times else reset

    out.update(
        basis="provider" if current else "rows", used=used, remaining=remaining,
        unlabelled=int(counts.get(None) or 0),
        reserves={name: {"share": _share((settings.get("reserves") or {}).get(name)), "size": size[name],
                         "used": spent[name]} for name in RESERVED},
        protected=protected,  # what the two reserves still hold today; 0 from the release hour
        agent={"share": own, "spent": agent_spent, "left_now": left_now, "left_today": max(0, left_today),
               "burst": burst},
        cycle={**cycle, "room": room}, released=released, release_at=release, reset_at=reset,
        next_refill_at=when(left_now + 1), room_at=when(room + held_back),
        start=not out["enforce"] or (free_now >= room and not blocked),
        moved={"held": held_back, "advanced": advanced, "free_now": free_now,
               "held_for": sorted(str(ticket) for ticket in moved.get("held_for") or []),
               # whether an entry of a ticket named in held_for starts: the held requests are there for it
               "start_held": not out["enforce"] or (left_now >= room and not blocked),
               "rows": list(moved.get("rows") or [])},
    )
    read = report["read_at"]
    seen = (f"the provider counts {used} of {limit} used, read {_clock(read)}" if current else
            f"limit {limit} as the provider last reported it on {time.strftime('%m-%d', time.gmtime(read))} at "
            f"{_clock(read)}; it has not answered since, so today is counted from the gateway's own rows: {used} used")
    last = cycle.get("last") or {}
    did = f"Your last cycle (started {_clock(last['started_at'])}) used {last['requests']}. " if last else ""
    known = (f"A cycle of yours uses {room} on average ({cycle.get('count')} cycles in "
             f"{float(cycle.get('window_hours') or 0):g} h). " if average
             else "Too few of your cycles are counted yet to know what one uses. ")
    pace = f", then 1 request every {round(1 / rate)} s" if rate > 0 and not released and paced <= left_today else ""
    gift = "" if release is None else (
        f"What the operator's two reserves had not used became yours at {_clock(release)}. " if released
        else f"What the operator's two reserves have not used becomes yours at {_clock(release)}. ")
    out["text"] = (
        f"Yours now: {left_now} requests; {max(0, left_today)} are still yours today ({seen}).{held} {did}{known}"
        f"Next refill: {_clock(out['next_refill_at'])}{pace}. {gift}"
        f"Unused requests stay yours until the provider's reset at {_clock(reset)}."
        + (f" Moved by you today: {advanced} brought forward from the day's refill, {held_back} held back; "
           f"free for a cycle or a wake-up now: {free_now}." if held_back or advanced else "")
        + ("" if settings.get("enforce") else " Shown only: enforcement is off, nothing is skipped or refused.")
    )
    out["skip_text"] = "" if out["start"] else (
        f"{SKIP_MARK}{held} No session was created and nothing failed." if blocked else
        f"{SKIP_MARK} Yours now: {left_now} requests"
        + (f", {held_back} of them held back by you" if held_back else "") + f"; a cycle of yours uses {room} on average. "
        f"Room for a cycle at about {_clock(out['room_at'])}" + (", or when you release the hold" if held_back else "")
        + ". No session was created and nothing failed.")
    # Not sent only when the balance is empty AND the provider's own counter says what is left is reserved.
    out["refusal"] = (
        f"{REFUSAL_MARK} Provider counter: used {used} of limit {limit}, read "
        f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(read))}; {remaining} left, {protected} reserved for "
        f"the operator. Next refill: {_clock(when(1))}. Not a provider error."
        if out["enforce"] and current and left_now <= 0 and remaining <= protected else "")
    return out


def beside_the_quota(numbers: dict[str, Any], unmetered: list[str], *, first: bool) -> dict[str, Any]:
    """The numbers when general work can also go to models that draw on no quota (a model of the owner's own).

    A cycle then always starts: what the quota does not cover is answered by them. ``first``: they are
    asked before the free models of the quota, so nothing of a normal day is counted at all.
    """
    if not unmetered:
        return numbers
    from aria_models.loader import get_model_display_name

    names = ", ".join(get_model_display_name(name) for name in unmetered)
    said = (f"Your requests go to {names}: no daily limit, nothing is counted. "
            "The numbers that follow are the free cloud quota, used only when that model fails. " if first else
            f"When this quota is used up, {names} answers instead, without a limit. ")
    moved = numbers.get("moved")
    return {**numbers, "start": True, "skip_text": "", "unmetered": unmetered, "text": said + numbers["text"],
            **({"moved": {**moved, "start_held": True}} if moved else {})}


def nobody_answers(numbers: dict[str, Any], paused: dict[str, float], until: float) -> dict[str, Any]:
    """The numbers with the models that are paused; no cycle starts while nobody can take the work (``until``)."""
    if not paused:
        return numbers
    from aria_models.loader import get_model_display_name

    said = "; ".join(f"{get_model_display_name(name)} gave no answer several times in a row and is asked again at {_clock(end)}"
                     for name, end in paused.items()) + "."
    out = {**numbers, "paused": [{"model": name, "until": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(end))} for name, end in paused.items()], "text": f"{numbers['text']} {said}"}
    if until and numbers["start"]:
        out |= {"start": False, "skip_text": f"{SKIP_MARK} {said} No session was created and nothing failed."}
    return out


async def ask_provider(url: str, headers: dict[str, str], timeout: float) -> tuple[int, Any]:
    """One GET: (status, parsed JSON or None). The only outbound call of the allowance."""
    import httpx

    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.get(url, headers=headers)
    try:
        return response.status_code, response.json()
    except ValueError:
        return response.status_code, None


def _utc(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, tz=timezone.utc)


def _now() -> float:
    """The wall clock, in epoch seconds: the provider's day is the UTC day."""
    return time.time()


class Allowance:
    """The allowance of one gateway. Until start() gives it the database it counts, asks and refuses nothing."""

    def __init__(self, gateway: Any):
        self._gateway = gateway
        self._engine: Any = None
        self._report: dict[str, Any] | None = None   # the counter the provider last reported
        self._asked: float | None = None             # monotonic time of the last question to the provider

    def settings(self) -> dict:
        """The catalog block, through the loader's cache (never the gateway's process-lifetime copy)."""
        from aria_models.loader import load_catalog

        block = load_catalog().get("allowance")
        return block if isinstance(block, dict) else {}

    async def start(self, engine: Any) -> None:
        """Take the database engine and the provider's last report from before the restart."""
        self._engine = engine
        try:
            key = str(self.settings().get("quota_key") or "")
            self._report = await self._restore(key) if key else None
        except Exception as exc:
            logger.warning("Last reported limit not restored (non-fatal): %s", exc)

    def _aliases(self, key: str) -> list[str]:
        """Catalog models whose requests the provider counts under this quota key."""
        from aria_models.loader import load_catalog

        return [alias for alias, entry in (load_catalog().get("models") or {}).items()
                if isinstance(entry, dict) and isinstance(entry.get("retry_policy"), dict)
                and str(entry["retry_policy"].get("quota_key") or "") == key]

    def _current(self, settings: dict, now: float) -> bool:
        """Whether the last report was read within the catalog period, on this UTC day."""
        try:
            period = float((settings.get("counter") or {}).get("cache_seconds") or 0)
        except (TypeError, ValueError):
            return False
        report = self._report
        return bool(report and 0 <= now - report["read_at"] <= period and report["read_at"] // DAY == now // DAY)

    def _due(self, settings: dict) -> bool:
        """Whether the provider may be asked again: a counter is configured and its period has passed."""
        counter = settings.get("counter") or {}
        try:
            period = float(counter.get("cache_seconds") or 0)
        except (TypeError, ValueError):
            period = 0.0
        waited = self._asked is None or time.monotonic() - self._asked >= period
        return bool(self._engine is not None and counter.get("url") and period > 0 and waited)

    async def report(self, settings: dict, *, wait: bool, persist: bool = True) -> dict[str, Any] | None:
        """The provider's last report, asked again when the catalog period has passed since the last question.

        With ``wait`` the answer is awaited (a decision needs it); otherwise it arrives for a later call.
        """
        if self._due(settings):
            self._asked = time.monotonic()
            if wait:
                await self._ask(settings, persist)
            else:
                from aria_engine.exceptions import safe_fire_and_forget
                safe_fire_and_forget(self._ask(settings, persist), name="allowance-counter")
        return self._report

    def keep_fresh(self, key: str | None) -> None:
        """A call on this quota was held back: have the counter asked, so that a block which no longer
        stands is lifted (LLMGateway._quota_review). At most once per catalog period; never raises."""
        try:
            import asyncio

            settings = self.settings()
            if key and str(settings.get("quota_key") or "") == key and self._due(settings):
                asyncio.get_running_loop()
                self._asked = time.monotonic()
                from aria_engine.exceptions import safe_fire_and_forget
                safe_fire_and_forget(self._ask(settings, True), name="allowance-counter")
        except Exception as exc:
            logger.debug("Counter not asked for a held-back call: %s", exc)

    async def _ask(self, settings: dict, persist: bool) -> None:
        """Ask the provider for its counter, with the provider's own key and no other credential.

        Without that key nothing is sent. No counter in the answer: the last report stands.
        """
        self._asked, asked, report = time.monotonic(), _now(), None
        key = str(settings.get("quota_key") or "")
        try:
            counter = settings.get("counter") or {}
            api_key = next((k for k in (self._gateway._resolve_model(alias)[1].get("api_key")
                                        for alias in self._aliases(key)) if k), None)
            if api_key:
                status, body = await ask_provider(
                    str(counter["url"]), {"Authorization": f"Bearer {api_key}"}, float(counter["timeout_seconds"]),
                )
                report = report_from_answer(body, counter.get("field"), _now()) if status == 200 else None
                if status == 200:
                    self._gateway.accept_key(key)
                if status == 401:
                    self._gateway.refuse_key(key)
                elif report is None:
                    logger.info("Quota %s: the provider reported no counter (HTTP %s); the last report stands", key, status)
                else:
                    self._report = report
                    if persist:
                        await self._persist(key, report)
        except Exception as exc:
            logger.info("Provider counter not read, the last report stands: %s", type(exc).__name__)
        try:  # a quota block that no longer stands ends here (S-146)
            await self._gateway._quota_review(key, report, asked)
        except Exception as exc:
            logger.info("Quota block not reviewed: %s", type(exc).__name__)

    async def _persist(self, key: str, report: dict[str, Any]) -> None:
        """Keep the report in aria_engine.provider_quota_state: one row per quota key, overwritten."""
        try:
            from sqlalchemy.dialects.postgresql import insert as pg_insert
            from db.models import EngineProviderQuotaState

            values = {"reported_limit": report["limit"], "reported_used": report["used"],
                      "reported_remaining": report["remaining"], "reported_at": _utc(report["read_at"]),
                      "updated_at": _utc(_now())}
            statement = pg_insert(EngineProviderQuotaState).values(quota_key=key, **values)
            async with self._engine.begin() as conn:
                await conn.execute(statement.on_conflict_do_update(index_elements=["quota_key"], set_=values))
        except Exception as exc:
            logger.warning("Reported limit not stored (non-fatal): %s", exc)

    async def _restore(self, key: str) -> dict[str, Any] | None:
        from sqlalchemy import select
        from db.models import EngineProviderQuotaState as State

        async with self._engine.connect() as conn:
            row = (await conn.execute(select(
                State.reported_limit, State.reported_used, State.reported_remaining, State.reported_at,
            ).where(State.quota_key == key))).first()
        if not row or not row[0] or row[3] is None:
            return None
        return {"limit": int(row[0]), "used": int(row[1] or 0), "remaining": int(row[2] or 0),
                "read_at": row[3].timestamp()}

    async def _counts(self, conn: Any, aliases: list[str], since: float, only: str | None = None) -> dict:
        """Provider requests since ``since`` by class: usage rows of a request kind for this quota's models."""
        from sqlalchemy import func, select
        from db.models import ModelUsage
        from aria_engine.telemetry import PROVIDER_REQUEST_KINDS

        query = select(ModelUsage.request_class, func.count()).where(
            ModelUsage.created_at >= _utc(since), ModelUsage.model.in_(aliases),
            ModelUsage.call_kind.in_(sorted(PROVIDER_REQUEST_KINDS)))
        if only:
            query = query.where(ModelUsage.request_class == only)
        return {name: int(n) for name, n in (await conn.execute(query.group_by(ModelUsage.request_class))).all()}

    async def hours(self, *, back: int = 24, now: float | None = None) -> list[dict[str, Any]]:
        """The requests of the last ``back`` hours, hour by hour: which model was asked, for whom, and whether it answered.

        Every model is counted, also the ones outside the quota. Read from the usage rows; nothing is written.
        """
        from sqlalchemy import func, select
        from db.models import ModelUsage
        from aria_engine.telemetry import PROVIDER_REQUEST_KINDS

        if self._engine is None:
            raise RuntimeError("the gateway has no database yet")
        now = now or _now()
        hour = func.date_trunc("hour", ModelUsage.created_at, "UTC").label("hour")
        asked = (ModelUsage.model, ModelUsage.request_class, ModelUsage.success)
        query = select(hour, *asked, func.count()).where(
            ModelUsage.created_at >= _utc(now - now % 3600 - (back - 1) * 3600),
            ModelUsage.call_kind.in_(sorted(PROVIDER_REQUEST_KINDS))).group_by("hour", *asked).order_by("hour")
        async with self._engine.connect() as conn:
            rows = (await conn.execute(query)).all()
        return [{"hour_at": row[0].timestamp(), "model": row[1], "request_class": row[2], "answered": bool(row[3]),
                 "requests": int(row[4])} for row in rows]

    async def _cycle(self, conn: Any, settings: dict, aliases: list[str], now: float) -> dict[str, Any]:
        """The agent's own cycles in the catalog window: how many, what one costs on average, the last one."""
        from sqlalchemy import func, select
        from db.models import EngineChatSession, EngineChatSessionArchive

        window = float(settings.get("cycle_window_hours") or 0)
        since, started, newest = now - window * 3600, 0, None
        for table in (EngineChatSession, EngineChatSessionArchive):
            count, latest = (await conn.execute(select(func.count(), func.max(table.created_at)).where(
                table.session_type == "cron", table.metadata_json[CLASS_KEY].astext == AGENT,
                table.created_at >= _utc(since)))).one()
            started += int(count or 0)
            newest = max(filter(None, (newest, latest)), default=None)
        requests = (await self._counts(conn, aliases, since, AGENT)).get(AGENT, 0)
        enough = started >= max(1, int(settings.get("cycle_min_count") or 1))
        cycle: dict[str, Any] = {"count": started, "window_hours": window,
                                 "average": round(requests / started, 1) if enough else None}
        if newest is not None:
            used = (await self._counts(conn, aliases, newest.timestamp(), AGENT)).get(AGENT, 0)
            cycle["last"] = {"started_at": newest.timestamp(), "requests": used}
        return cycle

    async def _moves(self, now: float) -> dict[str, Any]:
        """What the agent moved inside its own share and that counts now (S-276); {} when it cannot be read."""
        try:
            from sqlalchemy import select
            from db.models import EngineAllowanceMove as Move

            async with self._engine.connect() as conn:
                rows = (await conn.execute(select(
                    Move.id, Move.kind, Move.requests, Move.ticket_id, Move.until_at, Move.note,
                ).where(Move.created_at >= _utc(now - now % DAY), Move.ended_at.is_(None)).order_by(Move.created_at))).all()
            live = [row for row in rows if row[4].timestamp() > now]
            return {
                "held": sum(row[2] for row in live if row[1] == HOLD),
                "advanced": sum(row[2] for row in live if row[1] == ADVANCE),
                "held_for": {str(row[3]) for row in live if row[1] == HOLD and row[3]},
                "rows": [{"id": str(row[0]), "kind": row[1], "requests": row[2], "ticket_id": str(row[3]) if row[3] else None,
                          "until_at": row[4].isoformat(), "note": row[5]} for row in live],
            }
        except Exception as exc:
            logger.warning("Moves of the agent's own share not read, none is counted: %s", exc)
            return {}

    async def snapshot(self, *, refresh: bool = False, now: float | None = None) -> dict[str, Any]:
        """balance() on today's rows and the provider's report. Reads only: nothing is written.

        With ``refresh`` the provider is asked first, when the catalog period has passed.
        """
        settings = self.settings()
        key = str(settings.get("quota_key") or "")
        if not settings or not key or self._engine is None:
            raise RuntimeError("no allowance is configured, or the gateway has no database yet")
        if refresh:
            await self.report(settings, wait=True, persist=False)
        now = now or _now()
        aliases = self._aliases(key)
        async with self._engine.connect() as conn:
            counts = await self._counts(conn, aliases, now - now % DAY)
            cycle = await self._cycle(conn, settings, aliases, now)
        blocked_until, blocked_rule = self._gateway.quota_block(key)
        numbers = balance(settings, self._report, counts, now, current=self._current(settings, now), cycle=cycle,
                          blocked_until=blocked_until, blocked_rule=blocked_rule, moves=await self._moves(now))
        numbers = beside_the_quota(numbers, self._gateway.unmetered_models(key),
                                   first=self._gateway._quota_policy_key(self._gateway._build_model_candidates(None)[0]) != key)
        return nobody_answers(numbers, self._gateway.paused(), self._gateway.nobody_until())

    async def cycle_line(self) -> str:
        """The labelled line for the prompt of a cycle that is about to start; "" without an allowance block."""
        try:
            if not self.settings():
                return ""
            return labelled((await self.snapshot(refresh=True))["text"])
        except Exception as exc:
            logger.warning("Allowance not read for a cycle prompt: %s", exc)
            return labelled(UNREAD)

    async def refusal(self, klass: str | None, candidates: list[str]) -> str:
        """Text for a request that is not sent, or "".

        Only a request of the agent's own class, only while enforcement is on, and only when the
        provider's counter, read within the catalog period, shows that what is left today belongs to
        the reserves. Every request on the quota keeps the report fresh for the next one.
        """
        try:
            settings = self.settings()
            key = str(settings.get("quota_key") or "")
            if self._engine is None or not key or not candidates or self._gateway._quota_policy_key(candidates[0]) != key:
                return ""
            decide = klass == AGENT and bool(settings.get("enforce"))
            report = await self.report(settings, wait=decide)
            now = _now()
            if not decide or not report or not self._current(settings, now):
                return ""
            if report["remaining"] > sum(reserve_sizes(settings, report["limit"]).values()):
                return ""  # more is left than both reserves hold: nothing to decide, no rows read
            async with self._engine.connect() as conn:
                counts = await self._counts(conn, self._aliases(key), now - now % DAY)
            return balance(settings, report, counts, now, current=True)["refusal"]
        except Exception as exc:
            logger.warning("Allowance not applied, the request is sent: %s", exc)
            return ""
