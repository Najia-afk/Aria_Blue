"""The answer of a job as a message to the owner on Telegram (`deliver_to: owner_telegram`).

The scheduler calls this after the turn of such a job succeeded. The text goes to the one chat of
TELEGRAM_CHAT_ID, as plain text, at most once a day per job, and not when it is late. A passage whose
link is not among the supported items of the day's news check (job world_check) is taken out first.
What was sent is stored in the owner's Telegram chat session, so that Aria knows it when he answers.

No error raised or logged here holds the token or the chat number.
"""
import asyncio
import json
import logging
import os
import re
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from aria_engine.exceptions import SchedulerError
from aria_engine.seed_text import is_tool_call_text
from aria_engine.turn_outcome import EMPTY_ANSWER, TURN_CUT

logger = logging.getLogger("aria.engine.owner_delivery")

OWNER_TELEGRAM = "owner_telegram"    # the one value of deliver_to
NOTHING_TO_SEND = "NOTHING TO SEND"  # the answer that sends nothing; the text of the job names it
LATE_AFTER = timedelta(hours=3)
MESSAGE_UNITS = 4096                 # Telegram's limit of one message, in UTF-16 units
_TELEGRAM = "https://api.telegram.org/bot"
_TRIES = 3
_LONGEST_WAIT = 30


class DeliveryFailed(SchedulerError):
    """The text was written and not (wholly) delivered. A new turn would not help, so the job is not retried.

    ``maybe_sent``: Telegram has a part of it, or may have; the day then counts as delivered.
    """

    def __init__(self, reason: str, maybe_sent: bool = False):
        super().__init__(reason)
        self.maybe_sent = maybe_sent


# ── Where and when ───────────────────────────────────────────────────────────

def not_configured() -> str:
    """Why there is no owner's chat at all, or ''."""
    missing = [name for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID") if not os.environ.get(name, "").strip()]
    return f"not started: {' and '.join(missing)} not set, so there is no chat to write to" if missing else ""


def owner_chat() -> tuple[str, str]:
    """The token and the owner's chat; DeliveryFailed when the number cannot be the owner's own chat."""
    if reason := not_configured():
        raise DeliveryFailed(reason)
    token, chat = os.environ["TELEGRAM_BOT_TOKEN"].strip(), os.environ["TELEGRAM_CHAT_ID"].strip()
    if chat == token.split(":", 1)[0]:
        raise DeliveryFailed("TELEGRAM_CHAT_ID is the number of the bot itself: set it to the number of your own chat with the bot")
    if not (chat.isascii() and chat.isdigit()):
        raise DeliveryFailed("TELEGRAM_CHAT_ID is not the number of a private chat: a group or a channel gets no letter")
    return token, chat


def day_of(trigger: Any, now: datetime, manual: bool = False) -> str | None:
    """The day a letter sent now belongs to, in the time zone of its schedule; None when it is too late.

    A run somebody asked for is on time whenever they ask.
    """
    zone = getattr(trigger, "timezone", None) or timezone.utc
    if manual:
        return now.astimezone(zone).date().isoformat()
    due = trigger.get_next_fire_time(None, now - LATE_AFTER)
    return due.astimezone(zone).date().isoformat() if due and due <= now else None


# ── What may go out ──────────────────────────────────────────────────────────

def _memories() -> Path:
    return Path(os.environ.get("ARIA_MEMORIES_PATH", "/app/aria_memories"))  # as aria_mind/startup.py reads it


# An address Telegram would make a link of: with a scheme, www., or a bare host with a path.
_LINK = re.compile(
    r"[a-z][a-z0-9+.-]*://[^\s<>\"'`]+|www\.[^\s<>\"'`]+"
    r"|(?<![\w@/.-])(?:[a-z0-9-]+\.)+(?!(?:js|py|md|json|yaml)/)[a-z]{2,}/[^\s<>\"'`]*", re.IGNORECASE)


def links_of(text: str) -> list[str]:
    found = []
    for link in _LINK.findall(text):
        link = link.rstrip(".,;:!?*_…]")
        while link.endswith(")") and link.count(")") > link.count("("):
            link = link[:-1].rstrip(".,;:!?")
        found.append(link)
    return found


def _same(link: str) -> str:
    """One spelling of an address: no scheme, fragment or closing slash, the host in small letters."""
    try:
        parts = urlsplit(link if "://" in link else f"https://{link}")
    except ValueError:
        return link
    query = f"?{parts.query}" if parts.query else ""
    scheme = "" if parts.scheme in ("http", "https") else f"{parts.scheme}:"
    return f"{scheme}{parts.netloc.lower()}{parts.path.rstrip('/')}{query}"


def _read(name: str) -> str:
    try:
        return (_memories() / "research" / name).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def supported_links(day: str) -> set[str]:
    """The addresses of the digest of ``day`` that its check calls supported, with the words of the page.

    An address that another item of the same check does not support is left out: the link cannot tell
    which of the two claims the letter repeats.
    """
    digest = {_same(link) for link in links_of(_read(f"world_{day}.md"))}
    text = _read(f"world_{day}_checked.md")
    items: Any = []
    for start in reversed([found.start() for found in re.finditer(r'\{\s*"items"', text)]):
        try:
            items = json.JSONDecoder().raw_decode(text, start)[0]["items"]
            break
        except ValueError:
            continue
    good, bad = set(), set()
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and isinstance(item.get("url"), str):
            holds = item.get("verdict") == "supported" and str(item.get("words") or "").strip()
            (good if holds else bad).add(_same(item["url"].strip()))
    return (good - bad) & digest


_LIST_ITEM = re.compile(r"^\s*(?:[-*•–]|\d{1,2}[.)])\s+")


def _passages(text: str) -> list[str]:
    """The paragraphs and list items of a text, each with the blank lines that follow it."""
    passages: list[list[str]] = []
    after_blank = True
    for line in text.splitlines():
        if passages and (not line.strip() or not (after_blank or _LIST_ITEM.match(line))):
            passages[-1].append(line)
        else:
            passages.append([line])
        after_blank = not line.strip()
    return ["\n".join(lines) for lines in passages]


def _only_a_link(passage: str) -> bool:
    return bool(links_of(passage)) and len(re.findall(r"\w+", _LINK.sub(" ", passage))) <= 3


def checked_text(text: str, supported: set[str]) -> tuple[str, int, int]:
    """The text without the passages that may not go out, and how many went for a link and for a private detail."""
    from aria_skills.outbound_guard import outbound_leak_reason, redact_secrets

    passages = _passages(text.strip())
    unsupported, private = set(), set()
    for index, passage in enumerate(passages):
        if any(_same(link) not in supported for link in links_of(passage)):
            unsupported.add(index)
            if index and _only_a_link(passage) and not links_of(passages[index - 1]):
                unsupported.add(index - 1)  # the claim stands above its link
        elif outbound_leak_reason(redact_secrets(passage) or ""):
            private.add(index)
    kept = [passage for index, passage in enumerate(passages) if index not in unsupported | private]
    return (redact_secrets("\n".join(kept).strip()) or ""), len(unsupported), len(private - unsupported)


def letter_of(answer: str, day: str) -> str:
    """The letter as it goes out: its passages checked, and a line that says what was taken out."""
    text, unsupported, private = checked_text(answer, supported_links(day))
    if not text:
        raise DeliveryFailed("nothing of the letter could be sent: every passage held a link that today's news check "
                             "does not support, or a private detail")
    reasons = [f"{count} {'passage' if count == 1 else 'passages'} {why}" for count, why in (
        (unsupported, "with a link that today's news check does not support"), (private, "with a private detail"),
    ) if count]
    return f"{text}\n\n(Taken out before sending: {', '.join(reasons)}.)" if reasons else text


def _units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def parts_of(text: str, limit: int = MESSAGE_UNITS) -> list[str]:
    """The text in messages of at most ``limit`` units, cut at a line or a word where there is one."""
    parts = []
    while _units(text) > limit:
        end = limit
        while _units(text[:end]) > limit:
            end -= 1
        cut = max(text.rfind("\n", 0, end), text.rfind(" ", 0, end) if "\n" not in text[end // 2:end] else -1)
        cut = cut if cut >= end // 2 else end
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    return [part for part in [*parts, text] if part]


# ── Telegram ─────────────────────────────────────────────────────────────────

async def _send_part(http: Any, token: str, chat: str, part: str) -> None:
    import aiohttp

    refusal = ""
    for attempt in range(_TRIES):
        wait = 2 ** attempt
        try:
            async with http.post(
                f"{_TELEGRAM}{token}/sendMessage",
                json={"chat_id": int(chat), "text": part, "link_preview_options": {"is_disabled": True}},
            ) as answer:
                status = answer.status
                body = await answer.json(content_type=None)
        except aiohttp.ClientConnectorError:
            refusal = "Telegram could not be reached"
        except Exception as exc:  # its text can hold the address, and with it the token
            raise DeliveryFailed(f"Telegram did not confirm the message ({type(exc).__name__})", maybe_sent=True) from None
        else:
            body = body if isinstance(body, dict) else {}
            if status == 200 and body.get("ok"):
                return
            said = str(body.get("description") or "").replace(token, "[token]").replace(chat, "[chat]")[:200]
            refusal = f"Telegram answered HTTP {status} {said}".rstrip()
            if status != 429:
                raise DeliveryFailed(refusal, maybe_sent=status == 200 or status >= 500)
            wait = (body.get("parameters") or {}).get("retry_after") or wait
        if attempt + 1 < _TRIES:
            await asyncio.sleep(min(wait, _LONGEST_WAIT))
    raise DeliveryFailed(refusal)


async def send(text: str) -> None:
    """Send a text to the owner's chat, in as many messages as it needs."""
    import aiohttp

    token, chat = owner_chat()
    parts = parts_of(text)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as http:
        for number, part in enumerate(parts, 1):
            try:
                await _send_part(http, token, chat, part)
            except DeliveryFailed as exc:
                if number == 1:
                    raise
                raise DeliveryFailed(f"message {number} of {len(parts)} not delivered, the ones before it were: {exc}",
                                     maybe_sent=True) from None


# ── The owner's chat session ─────────────────────────────────────────────────

def sessions_file() -> Path:
    """The map of Telegram chat → chat session, shared with the listener (aria_mind/startup.py)."""
    return _memories() / "memory" / "telegram_sessions.json"


def _remember_session(chat: str, session_id: str) -> None:
    path = sessions_file()
    try:
        known = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except ValueError:
        known = {}
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_name(f"{path.name}.engine")
    fresh.write_text(json.dumps({**(known if isinstance(known, dict) else {}), chat: session_id}, indent=2), encoding="utf-8")
    os.replace(fresh, path)


async def chat_session(api: str, headers: dict[str, str]) -> str:
    """The session in which the listener continues the owner's chat; a new one, recorded for it, when there is none."""
    import aiohttp

    _, chat = owner_chat()
    try:
        known = json.loads(sessions_file().read_text(encoding="utf-8")).get(chat)
    except (OSError, ValueError, AttributeError):
        known = None
    base = f"{api}/api/engine/chat/sessions"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as http:
            if known:
                async with http.get(f"{base}/{known}", headers=headers) as answer:
                    if answer.status == 200:
                        return str(known)
                    if answer.status not in (400, 404):
                        raise DeliveryFailed(f"not sent: the Telegram chat session could not be read (HTTP {answer.status})")
            # As aria_mind/startup.py opens it.
            async with http.post(base, headers=headers, json={
                "agent_id": "aria", "title": "Telegram", "metadata": {"channel": "telegram"},
            }) as answer:
                if answer.status != 201:
                    raise DeliveryFailed(f"not sent: no Telegram chat session could be opened (HTTP {answer.status})")
                session_id = str((await answer.json())["id"])
        _remember_session(chat, session_id)
        return session_id
    except DeliveryFailed:
        raise
    except Exception as exc:
        raise DeliveryFailed(f"not sent: the Telegram chat session is not available ({type(exc).__name__})") from None


# ── The whole way ────────────────────────────────────────────────────────────

async def deliver(
    result: dict[str, Any], *, day: str,
    claim: Callable[[str], Awaitable[bool]], release: Callable[[str], Awaitable[None]],
    session: Callable[[], Awaitable[str]], store: Callable[[str, str], Awaitable[None]],
) -> str:
    """Send the answer of a turn to the owner. Returns what happened in words; DeliveryFailed when it did not.

    ``claim`` marks the day as delivered and is false when it already was: it comes before the first
    message, so a crash in between loses a letter and never sends two. ``release`` takes the mark
    back when Telegram certainly has nothing.
    """
    answer = str(result.get("content") or "").strip()
    if answer.strip("\"'`*. \n").upper() == NOTHING_TO_SEND:
        return "nothing to send, by her own choice"
    if result.get("finish_reason") == TURN_CUT:
        raise DeliveryFailed("not sent: the turn was cut at its limit, so the letter may be unfinished")
    if not answer or answer.startswith(EMPTY_ANSWER) or is_tool_call_text(answer):
        raise DeliveryFailed("not sent: the turn ended without a letter")
    letter = letter_of(answer, day)
    for private in owner_chat():
        letter = letter.replace(private, "[redacted]")
    session_id = await session()
    if not await claim(day):
        return f"not sent again: the letter of {day} was already delivered"
    try:
        await send(letter)
    except DeliveryFailed as exc:
        if not exc.maybe_sent:
            try:
                await release(day)
            except Exception as failed:
                logger.warning("The mark of a letter that was not sent stays, so %s gets none: %s", day, type(failed).__name__)
        raise
    try:
        await store(session_id, letter)
    except Exception as exc:
        raise DeliveryFailed(f"delivered, but not stored in the Telegram chat, so Aria will not know it when you answer "
                             f"({type(exc).__name__})", maybe_sent=True) from None
    return "delivered on Telegram"
