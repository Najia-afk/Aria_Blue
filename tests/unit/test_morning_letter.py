"""The morning letter: written by Aria, checked against the news check, sent once to the owner's chat, known to the listener.

The real delivery, scheduler loop and listener; a stand-in for HTTP, for the row of the job and for the message table.
"""
import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import pytest
import yaml

from aria_engine import owner_delivery as delivery
from aria_engine import scheduler as module
from aria_engine.scheduler import DELIVERED_KEY, EngineScheduler
from aria_engine.turn_outcome import EMPTY_ANSWER, TURN_CUT

startup = pytest.importorskip("aria_mind.startup")

ROOT = Path(__file__).resolve().parents[2]
JOBS = {job["name"]: job for job in yaml.safe_load((ROOT / "aria_mind" / "cron_jobs.yaml").read_text(encoding="utf-8"))["jobs"]}
SECRET, OWNER = "secret-part-of-the-token", "5550001"
TOKEN = f"123456:{SECRET}"
DAY = "2026-12-22"
ON_TIME = datetime(2026, 12, 22, 6, 33, tzinfo=timezone.utc)  # 07:33 in Zurich, in winter
GOOD, OTHER, BAD = "https://news.example/good", "https://news.example/other?id=3", "https://news.example/joined"
LETTER = f"Good morning.\n\nA model was released.\n{GOOD}\n\nYesterday I closed one goal; one test failed.\n\nShall I go on with it?"


class Http:
    """Stands in for aiohttp.ClientSession: Telegram and the chat routes of the API."""

    def __init__(self):
        self.sent, self.opened, self.telegram, self.sessions = [], [], [], {}

    def __call__(self, **_):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def _answer(self, status, body):
        context = MagicMock()
        context.__aenter__ = AsyncMock(return_value=SimpleNamespace(status=status, json=AsyncMock(return_value=body)))
        context.__aexit__ = AsyncMock(return_value=False)
        return context

    def get(self, url, **_):
        return self._answer(self.sessions.get(url.rsplit("/", 1)[1], 404), {})

    def post(self, url, json, **_):
        if "api.telegram.org" not in url:
            self.opened.append(json)
            return self._answer(201, {"id": "new-session"})
        assert url == f"https://api.telegram.org/bot{TOKEN}/sendMessage"
        said = self.telegram.pop(0) if self.telegram else (200, {"ok": True})
        if isinstance(said, Exception):
            raise said
        if said[0] == 200:
            self.sent.append(json)
        return self._answer(*said)


class Clock(datetime):
    at = ON_TIME

    @classmethod
    def now(cls, tz=None):
        return cls.at.astimezone(tz)


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", OWNER)
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(tmp_path))
    monkeypatch.setattr(startup, "_TG_SESSIONS_FILE", tmp_path / "memory" / "telegram_sessions.json")
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(Clock, "at", ON_TIME)
    monkeypatch.setattr(module, "datetime", Clock)
    monkeypatch.setattr(module, "select", lambda column: SimpleNamespace(where=lambda _: column))
    http = Http()
    monkeypatch.setattr(aiohttp, "ClientSession", http)
    (tmp_path / "research").mkdir()
    write_news(tmp_path)

    row = {"schedule": JOBS["morning_letter"]["cron"], "metadata": {"deliver_to": "owner_telegram"}}
    stored = []

    class Rows:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, column):
            value = row["schedule"] if column is module.EngineCronJob.schedule else row["metadata"]
            return SimpleNamespace(scalar_one_or_none=lambda: value)

    async def claim(_, day):
        free = row["metadata"].get(DELIVERED_KEY) != day
        row["metadata"][DELIVERED_KEY] = day
        return free

    async def release(_, day):
        row["metadata"].pop(DELIVERED_KEY)

    class Manager:
        def __init__(self, _):
            pass

        async def add_message(self, *message, **more):
            stored.append(message)

    import sys
    monkeypatch.setitem(sys.modules, "aria_engine.session_manager", SimpleNamespace(NativeSessionManager=Manager))
    monkeypatch.setattr(module, "runs", MagicMock(open_run=AsyncMock(), end_run=AsyncMock(), record_skipped=AsyncMock(),
                                                  outcome_of=lambda _: "success", FAILED="failed"))
    scheduler = EngineScheduler.__new__(EngineScheduler)
    scheduler._job_semaphore, scheduler._db_engine, scheduler._session_factory = asyncio.Semaphore(1), None, Rows
    for name in ("_update_job_state", "_write_heartbeat_log", "_run_redo_steps"):
        setattr(scheduler, name, AsyncMock())
    scheduler._allowance_skip, scheduler._cron_job_is_enabled = AsyncMock(return_value=""), AsyncMock(return_value=True)
    scheduler._claim_delivery, scheduler._release_delivery = claim, release
    scheduler._dispatch_to_agent = AsyncMock(return_value={"content": LETTER})

    def run(manual=False):
        scheduler._update_job_state.reset_mock()
        asyncio.run(scheduler._execute_job("morning_letter", "aria", "prompt", "go", "isolated", 30, 1, manual=manual))
        state = scheduler._update_job_state.await_args.kwargs
        return state["status"], state.get("last_error") or scheduler._write_heartbeat_log.await_args.kwargs["details"]

    return SimpleNamespace(run=run, http=http, row=row, stored=stored, turns=scheduler._dispatch_to_agent, path=tmp_path)


def write_news(path, day=DAY, items=None):
    items = items or [
        {"url": GOOD, "verdict": "supported", "words": "We release the model today."},
        {"url": OTHER, "verdict": "supported", "words": "It passed."},
        {"url": BAD, "verdict": "not_supported", "words": ""},
        {"url": "https://elsewhere.example/x", "verdict": "supported", "words": "Not in the digest."},
    ]
    (path / "research" / f"world_{day}.md").write_text(f"One.\n{GOOD}\n\nTwo ({OTHER}).\n\nThree and four.\n{BAD}\n")
    (path / "research" / f"world_{day}_checked.md").write_text(
        f"The check.\n\n```json\n{json.dumps({'items': items}, indent=1)}\n```\n")


# ── Sent once ────────────────────────────────────────────────────────────────

def test_the_letter_goes_to_the_owner_and_into_the_chat_the_listener_continues(world):
    status, details = world.run()

    assert status == "success" and "delivered on Telegram" in details
    assert world.http.sent == [{"chat_id": int(OWNER), "text": LETTER, "link_preview_options": {"is_disabled": True}}]
    assert world.stored == [("new-session", "assistant", LETTER)]
    assert world.http.opened == [{"agent_id": "aria", "title": "Telegram", "metadata": {"channel": "telegram"}}]

    asked = []

    class Client:
        async def post(self, url, **_):
            asked.append(url)
            return SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: {"content": "ok"})

    in_memory = {}  # the listener started before the letter
    assert asyncio.run(startup._tg_ask(OWNER, "Yes, go on", in_memory, "http://api", Client())) == "ok"
    assert asked == ["http://api/api/engine/chat/sessions/new-session/messages"]


@pytest.mark.parametrize("answers, session, opened", [({"known": 200}, "known", 0), ({}, "new-session", 1)])
def test_a_chat_that_exists_is_used_and_an_archived_one_replaced(world, answers, session, opened):
    startup._tg_save_sessions({OWNER: "known", "other": "kept"})
    world.http.sessions = answers
    world.run()
    assert world.stored[0][0] == session and len(world.http.opened) == opened
    assert startup._tg_load_sessions() == {OWNER: session, "other": "kept"}


def test_a_chat_that_cannot_be_read_is_not_doubled(world):
    startup._tg_save_sessions({OWNER: "known"})
    world.http.sessions = {"known": 503}
    status, reason = world.run()
    assert (status, world.http.sent, world.http.opened) == ("failed", [], []) and "HTTP 503" in reason
    assert DELIVERED_KEY not in world.row["metadata"]


@pytest.mark.parametrize("manual", [False, True])
def test_a_second_run_of_the_day_writes_no_second_letter(world, manual):
    world.run()
    status, reason = world.run(manual)
    assert (status, len(world.http.sent), world.turns.await_count) == ("skipped", 1, 1)
    assert "already delivered" in reason
    Clock.at = ON_TIME + timedelta(days=1)
    write_news(world.path, "2026-12-23")
    assert world.run()[0] == "success" and len(world.http.sent) == 2


def test_a_retry_after_a_failed_turn_sends_one_letter_and_a_failed_job_none(world):
    world.turns.side_effect = [RuntimeError("HTTP 502"), {"content": LETTER}]
    assert world.run()[0] == "success" and len(world.http.sent) == 1
    del world.row["metadata"][DELIVERED_KEY]
    world.turns.side_effect = RuntimeError("HTTP 502")
    assert world.run() == ("failed", "HTTP 502") and len(world.http.sent) == 1


# ── Not sent ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("at, day", [
    (datetime(2026, 7, 1, 5, 30, tzinfo=timezone.utc), "2026-07-01"),   # 07:30 in summer
    (datetime(2026, 7, 1, 8, 29, tzinfo=timezone.utc), "2026-07-01"),
    (datetime(2026, 7, 1, 8, 31, tzinfo=timezone.utc), None),
    (datetime(2026, 12, 22, 9, 29, tzinfo=timezone.utc), "2026-12-22"),  # 07:30 in winter is an hour later in UTC
    (datetime(2026, 12, 22, 9, 31, tzinfo=timezone.utc), None),
    (datetime(2026, 12, 22, 5, 30, tzinfo=timezone.utc), None),          # before its time
])
def test_a_letter_has_three_hours(at, day):
    assert delivery.day_of(module.parse_schedule(JOBS["morning_letter"]["cron"]), at) == day


def test_a_late_letter_is_not_written_and_one_that_became_late_is_not_sent(world):
    Clock.at = ON_TIME + timedelta(hours=4)
    status, reason = world.run()
    assert (status, world.turns.await_count) == ("skipped", 0) and "3 hours after its time" in reason

    Clock.at = ON_TIME + timedelta(hours=2, minutes=50)

    async def slow(**_):
        Clock.at += timedelta(minutes=20)
        return {"content": LETTER}
    world.turns.side_effect = slow
    status, reason = world.run()
    assert (status, world.http.sent) == ("failed", []) and "too late" in reason

    assert world.run(manual=True)[0] == "success"  # somebody asked for it: it is not late


@pytest.mark.parametrize("answer", ["NOTHING TO SEND", "Nothing to send.", '"NOTHING TO SEND"'])
def test_she_may_send_nothing(world, answer):
    world.turns.return_value = {"content": answer}
    status, details = world.run()
    assert status == "success" and "nothing to send" in details
    assert (world.http.sent, world.stored, world.http.opened) == ([], [], [])


@pytest.mark.parametrize("result", [
    {"content": LETTER, "finish_reason": TURN_CUT}, {"content": ""}, {"content": f"{EMPTY_ANSWER} Please continue."},
    {"content": "<tool_call>{}</tool_call>"},
])
def test_a_turn_without_a_whole_letter_sends_nothing_and_is_a_failure(world, result):
    world.turns.return_value = result
    status, reason = world.run()
    assert (status, world.http.sent, world.turns.await_count) == ("failed", [], 1) and reason.startswith("not sent")


@pytest.mark.parametrize("chat, status, said", [
    ("123456", "failed", "number of the bot itself"), ("-100200", "failed", "not the number of a private chat"),
    ("@channel", "failed", "not the number of a private chat"), ("", "skipped", "TELEGRAM_CHAT_ID not set"),
])
def test_only_the_owners_own_chat_gets_a_letter(world, monkeypatch, chat, status, said):
    monkeypatch.setenv("TELEGRAM_CHAT_ID", chat)
    outcome, reason = world.run()
    assert outcome == status and said in reason
    assert (world.http.sent, world.turns.await_count) == ([], 0)


# ── Failures of Telegram ─────────────────────────────────────────────────────

@pytest.mark.parametrize("answers, day_is_free", [
    ([(400, {"description": f"chat {OWNER} not found for {TOKEN}"})], True),
    ([aiohttp.ClientConnectorError(MagicMock(), OSError(TOKEN))] * 3, True),
    ([(502, {})], False),                                     # Telegram may have it
    ([aiohttp.ServerDisconnectedError(f"/bot{TOKEN}/")], False),
    ([TimeoutError(TOKEN)], False),
])
def test_a_failed_delivery_fails_the_run_with_the_reason_and_without_the_token(world, caplog, answers, day_is_free):
    world.http.telegram = answers
    with caplog.at_level(logging.DEBUG):
        status, reason = world.run()
    assert (status, world.http.sent, world.stored, world.turns.await_count) == ("failed", [], [], 1)
    assert "Telegram" in reason and reason in caplog.text
    assert SECRET not in reason + caplog.text and OWNER not in reason + caplog.text
    assert (DELIVERED_KEY not in world.row["metadata"]) is day_is_free
    assert world.run()[0] == ("success" if day_is_free else "skipped")


def test_telegram_is_asked_again_when_it_says_wait(world):
    world.http.telegram = [(429, {"parameters": {"retry_after": 5}})]
    assert world.run()[0] == "success" and len(world.http.sent) == 1


def test_a_long_letter_is_cut_at_the_limit_of_telegram(world):
    world.turns.return_value = {"content": "\n".join(["A line with a 🌍 in it."] * 400)}
    world.run()
    parts = [message["text"] for message in world.http.sent]
    assert len(parts) == 3 and all(len(part.encode("utf-16-le")) // 2 <= 4096 for part in parts)
    assert "\n".join(parts) == world.stored[0][2]


# ── What may go out ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("bad", [
    f"Two things became one.\n{BAD}",                    # the page does not say it
    f"Two things became one.\n\n{BAD}",                  # the link in a paragraph of its own
    "Invented.\nhttps://news.example/invented",           # not checked at all
    "Smuggled.\nhttps://elsewhere.example/x",             # called supported, but not an item of the digest
    "Smuggled: www.elsewhere.example",
    "Smuggled: elsewhere.example/x",
    f"One good and one bad: {GOOD} {BAD}",
])
def test_a_passage_with_an_unsupported_link_is_taken_out(world, bad):
    world.turns.return_value = {"content": LETTER.replace("Yesterday", f"{bad}\n\nYesterday")}
    assert world.run()[0] == "success"
    sent = world.http.sent[0]["text"]
    assert sent.startswith(LETTER) and "Taken out before sending" in sent
    assert "became one" not in sent and "elsewhere" not in sent and "nvented" not in sent and BAD not in sent
    assert world.stored[0][2] == sent


def test_a_list_loses_only_its_unsupported_item():
    text, links, private = delivery.checked_text(
        f"1. A. {GOOD}/\n2. B. {BAD}\n3. [C](https://NEWS.example/other?id=3).\n\nNode.js/Express and research are no links.",
        {delivery._same(GOOD), delivery._same(OTHER)})
    assert text == f"1. A. {GOOD}/\n3. [C](https://NEWS.example/other?id=3).\n\nNode.js/Express and research are no links."
    assert (links, private) == (1, 0)


def test_secrets_and_machine_addresses_stay_here(world):
    key = "sk-" + "a" * 24
    world.turns.return_value = {"content": f"{LETTER}\n\nThe key is {key} and the bot {TOKEN}.\n\nI wrote to 192.168.1.20."}
    world.run()
    sent = world.http.sent[0]["text"]
    assert key not in sent and SECRET not in sent and "192.168" not in sent and "private detail" in sent


@pytest.mark.parametrize("break_it", [
    lambda folder: (folder / f"world_{DAY}_checked.md").unlink(),
    lambda folder: (folder / f"world_{DAY}.md").unlink(),
    lambda folder: (folder / f"world_{DAY}_checked.md").write_text('All good. {"items": [{"url": '),
])
def test_without_a_check_no_news_link_is_supported(world, break_it):
    assert delivery.supported_links(DAY) == {delivery._same(GOOD), delivery._same(OTHER)}
    break_it(world.path / "research")
    assert delivery.supported_links(DAY) == set()


def test_a_verdict_needs_the_words_of_the_page_and_one_doubt_is_enough(world):
    write_news(world.path, items=[
        {"url": GOOD, "verdict": "supported", "words": " "},
        {"url": OTHER, "verdict": "supported", "words": "Yes."}, {"url": OTHER, "verdict": "not_opened", "words": ""}])
    assert delivery.supported_links(DAY) == set()


# ── The jobs ─────────────────────────────────────────────────────────────────

def test_the_three_jobs_follow_each_other_and_the_checker_is_not_the_author():
    watch, check, letter = (JOBS[name] for name in ("world_watch", "world_check", "morning_letter"))
    assert check["agent"] != watch["agent"] and letter["agent"] == "aria"
    midnight = datetime(2026, 7, 1, tzinfo=timezone.utc)
    times = [module.parse_schedule(job["cron"]).get_next_fire_time(None, midnight) for job in (watch, check, letter)]
    for job, begins, next_begins in zip((watch, check), times, times[1:]):
        attempts = 2  # the sync gives an enabled job one retry
        assert begins + timedelta(seconds=attempts * job["max_duration_seconds"]) <= next_begins
    assert delivery.NOTHING_TO_SEND in letter["text"]
    assert {job.get("deliver_to") for job in JOBS.values()} == {None, delivery.OWNER_TELEGRAM}


def test_after_a_stop_the_jobs_are_caught_up_in_the_order_of_their_times(world, monkeypatch):
    monkeypatch.setattr(module, "select", MagicMock())
    rows = [{"id": name, "name": name, "agent_id": "aria", "payload_type": "prompt", "payload": "", "retry_count": 0,
             "session_mode": "isolated", "max_duration_seconds": 1, "schedule": JOBS[name]["cron"],
             "last_run_at": ON_TIME - timedelta(days=1), "metadata": {"catch_up": "True"}}
            for name in ("morning_letter", "world_check", "world_watch")]
    connection = MagicMock()
    connection.__aenter__ = AsyncMock(return_value=SimpleNamespace(execute=AsyncMock(
        return_value=SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: rows)))))
    connection.__aexit__ = AsyncMock(return_value=False)
    scheduler = EngineScheduler.__new__(EngineScheduler)
    scheduler._db_engine, scheduler._execute_job = SimpleNamespace(begin=lambda: connection), AsyncMock()
    asyncio.run(scheduler._catch_up())
    assert [call.kwargs["job_id"] for call in scheduler._execute_job.await_args_list] == [
        "world_watch", "world_check", "morning_letter"]
