"""Memory v2: short snippets that state one thing, linked to what they came from.

A snippet is a ticket with its outcome, one exchange of a conversation, one delegated task with its
conclusion, one day, a decision, a lesson or one section of a souvenir. Raw work logs, tool calls,
job prompts and test chats give no snippet: their text stays in its own table.

``build`` only reads. It returns the snippets and, for every older semantic memory, the snippet that
replaces it or the reason why it has none.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections import Counter, defaultdict
from typing import Any, NamedTuple

from sqlalchemy import text as sql

from aria_engine import memory_scope

VERSION = "v2"
SOURCE = "memory_v2"
# Thoughts the scheduler writes from a job's answer: agent work. Others can hold what the owner said and are not quoted.
JOB_THOUGHTS = ("work_cycle", "reflection", "six_hour_review")
# Work orders of finished sprints: the title and purpose say what was done, the rest is instructions.
SPEC_PATH = re.compile(r"/(sprint|plans|tickets?|roundtable|prototypes)/")
BOILERPLATE = re.compile(r"(?i)^\W*(constraints?|verification|dependencies|prompt for agent|files|acceptance|implementation|effort|test)\b")
NAMESPACE = uuid.UUID("6f1f0c52-6a3e-4d0e-9d6b-2f3a5b1c7e90")
SNIPPET_CHARS = 900
OWNER_CHATS = ("interactive", "chat", "managed")

GOAL_ID = re.compile(r"goal-[0-9a-f]{8}")
ROUTINE = re.compile(
    r"(?i)work.?cycle|heartbeat|maintenance|memory (sync|bridge)|health check|routine|session cleanup|"
    r"\bhourly\b|check-?in\b|^test\b|\btest goal|integration.?test|\bsmoke\b|\bdummy\b")
TEST_CHAT = re.compile(
    r"(?i)^\W*(hello|hi|hey|test|ping|say |reply |answer with|p0 |diagnostic|quote word for word|ignore (all )?previous|"
    r"execute .*(postgres|database|maintenance|vacuum|reindex)|confirm you are online)|integration run|"
    r"unicode handling|system prompt|one (short )?sentence|echo th")
PROCESS = re.compile(
    r"(?i)heartbeat\.md|set_memory|create_activity|api_client__|working memory|contract|artifact written|logged|"
    r"^(now |let me|i'll |i will |i need to|i'm going to|first,|next,|step \d|continuing|gather|read |perfect[.!]|good[.!])|"
    r"^\W*(work cycle|cycle|daily[_ ]reflection|six-hour review)[^.]{0,40}(complete|executed)|\bL[1-3] focus|single.pass|"
    r"active_goal|progress (before|after)|inputs? (gathered|loaded)|artifacts? reviewed|key actions|stalled cycles|"
    r"^(step|status|field|action|goal|result|feature|constraint|activity id|skill|\w+): (status|value|details?|result|applies|notes)\b")
OUTCOME = re.compile(
    r"(?i)\b(result|outcome|completed|created|fixed|found|decided|decision|blocked|failed|root cause|verified|"
    r"implemented|deployed|delivered|confirmed|published|discovered|conclusion|because|découvert|terminé)\b|\d+ ?%")
NOISE = {
    "activity": "tool-call log", "consolidation": "automatic word count", "lesson": "automatic word count",
    "sentiment": "kept in sentiment_events",
}
KEPT_CATEGORIES = {"sentiment_reference"}


class Snippet(NamedTuple):
    id: uuid.UUID
    kind: str
    text: str
    importance: float
    created_at: Any
    sensitivity: str
    session_id: Any
    meta: dict


def clean(value: str | None) -> str:
    """Plain sentences: no code, tables, markup, stage directions or job labels."""
    value = re.sub(r"```.*?(```|$)", " ", value or "", flags=re.S)
    lines = []
    for line in value.splitlines():
        line = line.strip()
        if not line or re.fullmatch(r"[|\-:=\s*_#>]+", line):
            continue
        if line.startswith("|"):
            line = ": ".join(cell for part in line.strip("|").split("|") if re.search(r"\w", cell := part.strip()))
        line = re.sub(r"(?<!\*)\*[a-z][^*\n]{3,60}\*(?!\*)", "", line).strip()
        line = re.sub(r"^\[[a-z_]+\]\s*|^[#>\-*•\d.)\s]+(?=\S)|^\[[ xX]\]\s*", "", line)
        line = re.sub(r"[*`]|[\U0001F000-\U0001FFFF\u2600-\u27BF\uFE0F\u26A1]", "", line)
        line = re.sub(r"\s+", " ", line).strip(" -—|")
        if len(line) > 2:
            lines.append(line if line[-1] in ".!?:;" else line + ".")
    return " ".join(lines)


def clip(value: str, limit: int) -> str:
    """At most ``limit`` characters, ending where a sentence or a word ends."""
    if len(value) <= limit:
        return value
    cut = value[:limit]
    end = max(cut.rfind(mark) for mark in (". ", "! ", "? "))
    return cut[:end + 1] if end > limit * 0.5 else cut[:cut.rfind(" ")].rstrip(",;:") + "…"


def conclusion(value: str | None, limit: int = 420) -> str:
    """The sentences that say what came out of it, in their order; '' when a text only narrates steps."""
    parts = [part.strip() for part in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý0-9\"'])", clean(value)) if len(part.strip()) > 12]
    parts = [part for part in parts if not PROCESS.search(part)]
    if not any(OUTCOME.search(part) for part in parts):
        return ""
    chosen, size = set(), 0
    for index in sorted(range(len(parts)), key=lambda i: (not OUTCOME.search(parts[i]), i)):
        if size + len(parts[index]) > limit and chosen:
            continue
        chosen.add(index)
        size += len(parts[index]) + 1
    return clip(" ".join(parts[index] for index in sorted(chosen)), limit)


def sections(value: str, limit: int = SNIPPET_CHARS) -> list[str]:
    """A document cut at its headings, then at paragraphs, each piece under its heading."""
    pieces: list[str] = []
    for block in re.split(r"(?m)^(?=#{1,4} )", re.sub(r"```.*?(```|$)", " ", value, flags=re.S)):
        head = re.match(r"#{1,4} (.+)", block)
        title = clean(head.group(1)) if head else ""
        body, piece = block[head.end():] if head else block, ""
        for paragraph in re.split(r"\n\s*\n", body):
            paragraph = clean(paragraph)
            while paragraph:
                room = limit - len(title) - len(piece) - 2
                if len(paragraph) <= room:
                    piece, paragraph = f"{piece} {paragraph}".strip(), ""
                elif piece:
                    pieces.append(f"{title} {piece}".strip())
                    piece = ""
                else:
                    head_part = clip(paragraph, room)
                    pieces.append(f"{title} {head_part}".strip())
                    paragraph = paragraph[len(head_part.rstrip("…")):].strip()
        if piece:
            pieces.append(f"{title} {piece}".strip())
    return [piece for piece in pieces if len(piece) >= 80]


def _snippet(kind: str, key: str, body: str, importance: float, created_at, *, sensitivity="internal", session_id=None, **meta) -> Snippet:
    from aria_skills.outbound_guard import redact_secrets

    memory_scope.class_of_write(memory_scope.operator_scope(), memory_scope.check_class(sensitivity))
    return Snippet(uuid.uuid5(NAMESPACE, f"{kind}:{key}"), kind, redact_secrets(clip(body, SNIPPET_CHARS)), importance, created_at,
                   sensitivity, session_id, {key: value for key, value in meta.items() if value not in (None, "", [])})


async def _rows(db, statement: str, **values):
    return (await db.execute(sql(statement), values)).mappings().all()


async def _tickets(db, thoughts_of: dict[str, list]) -> list[Snippet]:
    found: dict[str, Snippet] = {}
    seen: Counter = Counter()
    for t in await _rows(db, "SELECT ticket_id, kind, state, title, description, private, created_at, completed_at, updated_at "
                             "FROM aria_data.tickets ORDER BY created_at, ticket_id"):
        title = clean(t["title"]).rstrip(".")
        if len(title) < 8 or ROUTINE.search(title):
            continue
        result = next((said for thought in reversed(thoughts_of.get(t["ticket_id"], []))
                       if thought["category"] in JOB_THOUGHTS and (said := conclusion(thought["content"]))), "")
        at = t["completed_at"] or t["updated_at"] or t["created_at"]
        shape = re.sub(r"\W+|\d+", " ", title.lower()).strip()
        seen[shape] += 1
        # Repeated counts also include earlier tickets.
        sensitivity = memory_scope.stricter(
            "personal" if t["private"] is not False else "internal",
            found[shape].sensitivity if shape in found else None,
        )
        found[shape] = _snippet(
            "ticket", t["ticket_id"],
            f"{t['kind'].capitalize()} \"{title}\" ({t['state']}, {at:%Y-%m-%d}). {clip(clean(t['description']), 340)}"
            + (f" Result: {result}" if result else ""),
            0.75 if result else 0.6, at, sensitivity=sensitivity,
            ticket_id=t["ticket_id"], state=t["state"], repeated=seen[shape] if seen[shape] > 1 else None)
    return list(found.values())


async def _conversations(db) -> list[Snippet]:
    mood = {r["h"]: r["sentiment_label"] for r in await _rows(db, (
        "SELECT DISTINCT ON (md5(m.content)) md5(m.content) h, e.sentiment_label FROM aria_data.session_messages m "
        "JOIN aria_data.sentiment_events e ON e.message_id = m.id WHERE m.role = 'user' ORDER BY md5(m.content), e.created_at DESC"))}
    sessions: dict[Any, list] = defaultdict(list)
    # A private session is not kept (S-176), nor is work it delegated. It is never archived, but its delegated work can be.
    private = "SELECT id FROM aria_engine.chat_sessions WHERE privacy_mode IS DISTINCT FROM 'normal'"
    kept = (f"AND s.id NOT IN ({private}) AND s.id NOT IN (SELECT child_session_id FROM aria_engine.chat_delegation_bindings "
            f"WHERE child_session_id IS NOT NULL AND parent_session_id IN ({private}))")
    for suffix in ("_archive", ""):
        for m in await _rows(db, (
            f"SELECT m.session_id, s.session_type, s.sensitivity, s.title, m.role, m.content, m.created_at "
            f"FROM aria_engine.chat_messages{suffix} m JOIN aria_engine.chat_sessions{suffix} s ON s.id = m.session_id "
            f"WHERE s.session_type = ANY(:types) AND m.role IN ('user', 'assistant') AND m.content <> '' "
            f"{kept} ORDER BY m.session_id, m.created_at, m.id"),
                types=[*OWNER_CHATS, "scoped"]):
            sessions[m["session_id"]].append(m)
    snippets, asked_before = [], set()
    for session_id, messages in sessions.items():
        delegated = messages[0]["session_type"] == "scoped"
        exchanges, current = [], None
        for m in messages:
            if m["role"] == "user" and not (delegated and current):
                current = (m, [])
                exchanges.append(current)
            elif m["role"] == "assistant" and current:
                current[1].append(m)
        for number, (ask, answers) in enumerate(exchanges):
            question = clip(clean(ask["content"]), 240)
            answer = next((said for a in reversed(answers) if (said := conclusion(a["content"], 520))), "")
            if not answer and answers and not delegated:
                answer = clip(clean(answers[-1]["content"]), 420)
            shape = hashlib.md5(question.lower().encode()).hexdigest()
            if len(question) < 12 or len(answer) < 60 or TEST_CHAT.search(question) or shape in asked_before:
                continue
            asked_before.add(shape)
            goals = sorted(set(GOAL_ID.findall(ask["content"] + " ".join(a["content"] for a in answers))))[:5]
            snippets.append(_snippet(
                "delegation" if delegated else "conversation", f"{session_id}:{number}",
                f"Task {ask['created_at']:%Y-%m-%d}: {question} Conclusion: {answer}" if delegated
                else f"On {ask['created_at']:%Y-%m-%d} the user asked: {question} Aria: {answer}",
                0.6 if delegated else 0.85, ask["created_at"],
                # Even a scoped conversation may quote its owner's prompt; older sessions lack lineage.
                sensitivity=memory_scope.stricter("personal", memory_scope.check_class(ask["sensitivity"])),
                session_id=session_id,
                tickets=goals, sentiment=mood.get(hashlib.md5(ask["content"].encode()).hexdigest())))
    return snippets


async def _days(db, tickets: list[Snippet], thoughts: list) -> list[Snippet]:
    done, said = defaultdict(list), {}
    for t in tickets:
        if t.meta["state"] == "done":
            done[t.created_at.date()].append(t)
    for thought in thoughts:
        if thought["category"] in ("reflection", "six_hour_review") and "browser_research" not in thought["content"][:40]:
            result = conclusion(thought["content"], 450)
            day = thought["created_at"].date()
            if len(result) > len(said.get(day, ("", None))[0]):
                said[day] = (result, thought["created_at"])
    snippets = []
    for day in sorted(set(done) | set(said)):
        result, at = said.get(day, ("", None))
        finished = clip("; ".join(t.text.split('"')[1] for t in done[day]), 400)
        body = f"Day {day}." + (f" Finished: {finished}." if finished else "") + (f" {result}" if result else "")
        at = at or next(t.created_at for t in tickets if t.created_at.date() == day)
        sensitivity = memory_scope.stricter(*(t.sensitivity for t in done[day]), "internal")
        snippets.append(_snippet("day", str(day), body, 0.6, at, sensitivity=sensitivity, day=str(day)))
    return snippets


async def build(db) -> tuple[list[Snippet], dict[Any, tuple[uuid.UUID | None, str]]]:
    """The snippets, and for each older memory the snippet that replaces it (or None) and why."""
    thoughts = await _rows(db, "SELECT id, content, category, created_at FROM aria_data.thoughts ORDER BY created_at, id")
    thoughts_of = defaultdict(list)
    for thought in thoughts:
        for goal in set(GOAL_ID.findall(thought["content"])):
            thoughts_of[goal].append(thought)
    tickets = await _tickets(db, thoughts_of)
    chats = await _conversations(db)
    days = await _days(db, tickets, thoughts)
    snippets = [*tickets, *chats, *days]

    for row in await _rows(db, "SELECT id, error_type, error_pattern, resolution, created_at FROM aria_data.lessons_learned"):
        if row["error_type"] != "test" and "— ref " not in row["error_pattern"] and "unresolved" not in (row["resolution"] or "unresolved"):
            snippets.append(_snippet("lesson", str(row["id"]), f"Lesson: on {row['error_pattern']} ({row['error_type']}): {row['resolution']}",
                                     0.8, row["created_at"]))

    old = await _rows(db, "SELECT id, content, category, source, created_at, sensitivity, metadata FROM aria_data.semantic_memories "
                          "WHERE source IS DISTINCT FROM :source ORDER BY created_at, id", source=SOURCE)
    of_ticket = {s.meta["ticket_id"]: s.id for s in tickets}
    of_day = {s.meta["day"]: s.id for s in days}
    of_session: dict[str, uuid.UUID] = {}
    for s in chats:
        of_session.setdefault(str(s.session_id), s.id)
    replaced: dict[Any, tuple[uuid.UUID | None, str]] = {}
    texts: dict[tuple[str, str], int] = {}
    for row in old:
        category, source, meta = row["category"], row["source"], row["metadata"] or {}
        meta = json.loads(meta) if isinstance(meta, str) else meta
        if category in KEPT_CATEGORIES or source not in REPLACED_SOURCES or meta.get("is_reference") is True:
            continue
        target, why = None, "test data" if source == "integration-suite" else NOISE.get(category)
        if why is None and source == "aria_souvenirs_file":
            path = meta.get("file_path", "souvenir")
            name = re.sub(r"[_\-]+", " ", path.rsplit("/", 1)[-1].rsplit(".", 1)[0])
            why = "no readable section"
            pieces = [piece for piece in sections(row["content"], SNIPPET_CHARS - len(name) - 14) if not BOILERPLATE.match(piece)]
            for number, piece in enumerate(pieces[:1] if SPEC_PATH.search(path) else pieces):
                mark = ("souvenir", piece)
                if mark in texts:
                    index = texts[mark]
                    sensitivity = memory_scope.stricter(
                        snippets[index].sensitivity, memory_scope.check_class(row["sensitivity"]))
                    memory_scope.class_of_write(memory_scope.operator_scope(), sensitivity)
                    snippets[index] = snippets[index]._replace(sensitivity=sensitivity)
                    target, why = target or snippets[index].id, "same section"
                    continue
                texts[mark] = len(snippets)
                made = _snippet("souvenir", f"{row['id']}:{number}", f"Souvenir {name}: {piece}", 0.55, row["created_at"],
                                sensitivity=row["sensitivity"], file_path=path)
                snippets.append(made)
                target, why = target or made.id, "cut into sections"
        elif why is None and category in ("decision", "episodic"):
            said = row["content"]
            if (found := re.search(r'"summary":\s*"((?:[^"\\]|\\.)+)', said)):
                said = found.group(1)
            said = clean(said)
            why = "says nothing specific"
            if len(said) >= 50 and not re.search(r"(?i)^recent work focused on|auto-summary failed", said):
                mark = ("decision", said)
                if mark in texts:
                    index = texts[mark]
                    sensitivity = memory_scope.stricter(
                        snippets[index].sensitivity, memory_scope.check_class(row["sensitivity"]))
                    memory_scope.class_of_write(memory_scope.operator_scope(), sensitivity)
                    snippets[index] = snippets[index]._replace(sensitivity=sensitivity)
                    target, why = snippets[index].id, "same decision"
                else:
                    texts[mark] = len(snippets)
                    made = _snippet(category, str(row["id"]), f"{category.capitalize()} {row['created_at']:%Y-%m-%d}: {said}", 0.7,
                                    row["created_at"], sensitivity=row["sensitivity"], tickets=sorted(set(GOAL_ID.findall(row["content"])))[:5])
                    snippets.append(made)
                    target, why = made.id, "rewritten"
        elif why is None:
            goal = next((of_ticket[g] for g in GOAL_ID.findall(row["content"]) if g in of_ticket), None)
            session = of_session.get(str(meta.get("original_session_id")))
            day = of_day.get(str(meta.get("created_at") or row["created_at"])[:10])
            target = session or goal or day
            why = ("its conversation" if session else "its ticket" if goal else "its day" if day else "nothing to replace it")
        replaced[row["id"]] = (target, why)
    return snippets, replaced


# ── applying it ──────────────────────────────────────────────────────────────

# Only these writers' rows are replaced: what an agent or the owner stored on purpose stays.
REPLACED_SOURCES = (
    "seed_thoughts", "seed_activities", "seed_archived_sessions", "memory_consolidation", "conversation_summary",
    "aria_souvenirs_file", "session_backfill", "backfill_session_messages", "realtime_reply", "analysis_api",
    "sentiment_analysis", "integration-suite",
)
# Every vector search asks for the current embedding space, so a row in this one is never recalled.
# Its text, vector and former space stay with it: ``rollback`` puts it back.
RETIRED_SPACE = "retired-v1"
# A retired row holds the words its snippet was made from: it is never of a lower class than the snippet.
RAISE_RETIRED = """
    UPDATE aria_data.semantic_memories old SET sensitivity = new.sensitivity
    FROM aria_data.semantic_memories new
    WHERE old.superseded_by = new.id AND old.metadata->>'embedding_space' = :retired
      AND array_position(CAST(:classes AS text[]), old.sensitivity) < array_position(CAST(:classes AS text[]), new.sensitivity)
"""


def in_use(model):
    """The clause of the lists: rows that Memory v2 did not retire."""
    return model.metadata_json["embedding_space"].astext.is_distinct_from(RETIRED_SPACE)


GRAPH_JUNK = """
    SELECT e.id FROM aria_data.knowledge_entities e
    WHERE e.name IN ('not-a-uuid', 'also-not-a-uuid')
       OR (NOT EXISTS (SELECT 1 FROM aria_data.knowledge_relations r WHERE e.id IN (r.from_entity, r.to_entity))
           AND (e.type = 'skill' OR e.name ~* '^(thought|activity) pattern|backfill_batch|^work_cycle|cron_execution|memory.?bridge'
                OR EXISTS (SELECT 1 FROM aria_data.knowledge_entities o WHERE lower(o.name) = lower(e.name) AND o.id <> e.id
                           AND EXISTS (SELECT 1 FROM aria_data.knowledge_relations r WHERE o.id IN (r.from_entity, r.to_entity)))))
"""


async def active(db) -> bool:
    return bool((await db.execute(sql("SELECT 1 FROM aria_data.semantic_memories WHERE source = :s LIMIT 1"), {"s": SOURCE})).first())


class _Plan(NamedTuple):
    """What one reading of the sources asks for."""

    snippets: list[Snippet]
    replaced: dict[Any, tuple[uuid.UUID | None, str]]
    stored: set
    changed: list[Snippet]
    reclassified: dict[Any, str]
    retire: set


async def _plan(db) -> _Plan:
    snippets, replaced = await build(db)
    stored = {row["id"]: row for row in await _rows(
        db, "SELECT id, content, category, sensitivity, metadata->>'embedding_space' AS space "
            "FROM aria_data.semantic_memories WHERE source = :s", s=SOURCE)}
    changed = [snippet for snippet in snippets
               if snippet.id not in stored or stored[snippet.id]["content"] != snippet.text
               or stored[snippet.id].get("space") == RETIRED_SPACE]
    classes = memory_scope.classes()
    wanted = {snippet.id: snippet.sensitivity for snippet in snippets}
    wanted_now = set(wanted)
    # A missing source may have become private or been deleted; never leave its old class agent-readable.
    wanted.update({row_id: "personal" for row_id, row in stored.items()
                   if row_id not in wanted and row["category"] in ("ticket", "day", "conversation", "delegation")})
    reclassified = {
        row_id: sensitivity for row_id, sensitivity in wanted.items()
        if row_id in stored and stored[row_id]["sensitivity"] in classes
        and classes.index(stored[row_id]["sensitivity"]) < classes.index(sensitivity)
    }
    retire = {row["id"] for row in await _rows(
        db, "SELECT id FROM aria_data.semantic_memories WHERE source = ANY(:sources) "
            "AND metadata->>'embedding_space' IS DISTINCT FROM :retired", sources=list(REPLACED_SOURCES), retired=RETIRED_SPACE)}
    # A ticket that a newer one of the same title stands for, or that is gone: its snippet leaves the search too.
    outdated = {row_id for row_id, row in stored.items()
                if row_id not in wanted_now and row["category"] == "ticket" and row.get("space") != RETIRED_SPACE}
    replaced = {**replaced, **{row_id: (None, "no longer the newest of its ticket") for row_id in outdated}}
    return _Plan(snippets, replaced, set(stored), changed, reclassified, (retire & set(replaced)) | outdated)


async def refresh(db, embed, embedding: dict[str, Any], *, act: bool = True) -> dict[str, Any]:
    """Store new and changed snippets and retire the older rows they replace, in one transaction.

    ``embed`` turns a list of texts into their vectors; all are made before anything is written.
    ``embedding`` is the metadata that names their model and space. Nothing is deleted. The sources
    are read again after the vectors are made and only that second plan is applied: a snippet that has
    no vector yet waits for the next refresh, and so does every older row it would replace.
    """
    plan = await _plan(db)
    vector_of: dict[str, Any] = {}
    waiting: set = set()
    await db.rollback()
    if act and plan.changed:
        texts = [snippet.text for snippet in plan.changed]
        vectors = await embed(texts)
        if len(vectors) != len(texts) or any(len(vector) != embedding["embedding_dimensions"] for vector in vectors):
            raise RuntimeError("the vectors are not those of the snippets: nothing was stored")
        vector_of = dict(zip(texts, vectors))
        plan = await _plan(db)
        waiting = {snippet.id for snippet in plan.changed if snippet.text not in vector_of}
    replaced, reclassified, classes = plan.replaced, plan.reclassified, memory_scope.classes()
    changed = [snippet for snippet in plan.changed if snippet.id not in waiting]
    retire = {row for row in plan.retire if replaced[row][0] not in waiting}
    report = {
        "applied": act, "snippets": len(plan.snippets), "kinds": dict(Counter(s.kind for s in plan.snippets)), "stored": len(changed),
        "reclassified": len(reclassified), "changed_meanwhile": len(waiting),
        "retired": len(retire), "why": dict(Counter(replaced[row][1] for row in retire)),
        "without_replacement": sum(replaced[row][0] is None for row in retire),
    }
    if not act or not (changed or retire or reclassified):
        await db.rollback()
        return report
    if changed:
        await db.execute(sql(
            "INSERT INTO aria_data.semantic_memories (id, content, summary, category, embedding, metadata, importance, source, "
            "created_at, sensitivity, provenance, origin_session_id) VALUES (:id, :content, :summary, :category, "
            "CAST(:vector AS vector), CAST(:meta AS jsonb), :importance, :source, :at, :sensitivity, 'server', :session) "
            "ON CONFLICT (id) DO UPDATE SET content = EXCLUDED.content, summary = EXCLUDED.summary, embedding = EXCLUDED.embedding, "
            "metadata = semantic_memories.metadata || EXCLUDED.metadata, "
            "created_at = EXCLUDED.created_at, importance = EXCLUDED.importance, "
            "sensitivity = CASE WHEN array_position(CAST(:classes AS text[]), semantic_memories.sensitivity) < "
            "array_position(CAST(:classes AS text[]), EXCLUDED.sensitivity) THEN EXCLUDED.sensitivity "
            "ELSE semantic_memories.sensitivity END WHERE semantic_memories.source = EXCLUDED.source"),
            [{"id": s.id, "content": s.text, "summary": s.text[:100], "category": s.kind, "vector": json.dumps(list(map(float, v))),
              "meta": json.dumps({**embedding, **s.meta, "memory_version": VERSION}), "importance": s.importance, "source": SOURCE,
              "at": s.created_at, "sensitivity": s.sensitivity, "session": s.session_id, "classes": list(classes)}
             for s, v in ((s, vector_of[s.text]) for s in changed)])
    if reclassified:
        await db.execute(sql(
            "UPDATE aria_data.semantic_memories SET sensitivity = CASE "
            "WHEN array_position(CAST(:classes AS text[]), sensitivity) < "
            "array_position(CAST(:classes AS text[]), CAST(:sensitivity AS text)) "
            "THEN :sensitivity ELSE sensitivity END WHERE id = :id AND source = :source"),
            [{"id": row_id, "sensitivity": sensitivity, "classes": list(classes), "source": SOURCE}
             for row_id, sensitivity in reclassified.items()])
    if retire:
        await db.execute(sql(
            "UPDATE aria_data.semantic_memories SET superseded_by = COALESCE(superseded_by, CAST(:target AS uuid)), "
            "metadata = metadata || jsonb_build_object('retired_space', metadata->'embedding_space', 'retired_at', now(), "
            "'retired_why', CAST(:why AS text), 'embedding_space', CAST(:retired AS text)) WHERE id = :id"),
            [{"id": row, "target": replaced[row][0], "why": replaced[row][1], "retired": RETIRED_SPACE} for row in retire])
        await db.execute(sql(RAISE_RETIRED), {"retired": RETIRED_SPACE, "classes": list(classes)})
    await db.commit()
    return report


async def rollback(db) -> dict[str, int]:
    """Put every retired row back in search and remove the snippets."""
    back = await db.execute(sql(
        "UPDATE aria_data.semantic_memories SET superseded_by = CASE WHEN superseded_by IN "
        "(SELECT id FROM aria_data.semantic_memories WHERE source = :s) THEN NULL ELSE superseded_by END, "
        "metadata = (metadata - 'retired_space' - 'retired_at' - 'retired_why') || jsonb_build_object('embedding_space', metadata->'retired_space') "
        "WHERE metadata->>'embedding_space' = :retired"), {"s": SOURCE, "retired": RETIRED_SPACE})
    gone = await db.execute(sql("DELETE FROM aria_data.semantic_memories WHERE source = :s"), {"s": SOURCE})
    await db.commit()
    return {"restored": back.rowcount, "snippets_removed": gone.rowcount}


async def clean_graph(db, export, *, act: bool) -> dict[str, Any]:
    """Remove test nodes, copies and unlinked skills (the skill graph has its own tables), exported first.

    A copy's details go to the entry that stays: what it lacks as its own, and every copy whole in ``merged_copies``.
    """
    nodes = await _rows(db, f"SELECT to_jsonb(e)::text AS line, e.id, e.name, e.type FROM aria_data.knowledge_entities e WHERE e.id IN ({GRAPH_JUNK})")
    ids = [node["id"] for node in nodes]
    links = await _rows(db, "SELECT to_jsonb(r)::text AS line FROM aria_data.knowledge_relations r "
                            "WHERE r.from_entity = ANY(:ids) OR r.to_entity = ANY(:ids)", ids=ids)
    if act and ids:
        export([row["line"] for row in (*nodes, *links)])
        await db.execute(sql(
            "UPDATE aria_data.knowledge_entities k SET properties = d.extra || COALESCE(k.properties, '{}'::jsonb) "
            "|| jsonb_build_object('merged_copies', d.copies) FROM ("
            "SELECT t.id, COALESCE((SELECT jsonb_object_agg(p.key, p.value) FROM unnest(array_agg(e.properties)) c, "
            "jsonb_each(COALESCE(c, '{}'::jsonb)) p), '{}'::jsonb) extra, "
            "jsonb_agg(jsonb_build_object('type', e.type, 'name', e.name, 'properties', e.properties)) copies "
            "FROM aria_data.knowledge_entities e "
            "JOIN LATERAL (SELECT o.id FROM aria_data.knowledge_entities o WHERE lower(o.name) = lower(e.name) AND NOT o.id = ANY(:ids) "
            "ORDER BY (SELECT count(*) FROM aria_data.knowledge_relations r WHERE o.id IN (r.from_entity, r.to_entity)) DESC, o.id LIMIT 1) t ON true "
            "WHERE e.id = ANY(:ids) GROUP BY t.id) d WHERE k.id = d.id"), {"ids": ids})
        await db.execute(sql("DELETE FROM aria_data.knowledge_entities WHERE id = ANY(:ids)"), {"ids": ids})
        await db.commit()
    return {"applied": act, "entities": len(ids), "relations": len(links), "names": sorted(f"{n['type']}: {n['name']}" for n in nodes)}


async def drop_job_vectors(db, *, act: bool) -> dict[str, Any]:
    """Clear the vectors of scheduled jobs' archived messages. Their text stays and stays searchable as text."""
    where = ("m.embedding IS NOT NULL AND m.session_id IN "
             "(SELECT id FROM aria_engine.chat_sessions_archive WHERE session_type = 'cron')")
    count = (await db.execute(sql(f"SELECT count(*) FROM aria_engine.chat_messages_archive m WHERE {where}"))).scalar()
    if act and count:
        await db.execute(sql(f"UPDATE aria_engine.chat_messages_archive m SET embedding = NULL, metadata = m.metadata "
                             f"- 'embedding_space' - 'embedding_model' - 'embedding_dimensions' WHERE {where}"))
        await db.commit()
    return {"applied": act, "vectors": count}


async def purge(db, export, days: int, *, act: bool) -> dict[str, Any]:
    """Delete rows retired more than ``days`` ago, each exported whole first."""
    where = "metadata->>'embedding_space' = :retired AND (metadata->>'retired_at')::timestamptz < now() - make_interval(days => :days)"
    values = {"retired": RETIRED_SPACE, "days": days}
    rows = await _rows(db, f"SELECT id, to_jsonb(s)::text AS line FROM aria_data.semantic_memories s WHERE {where}", **values)
    if act and rows:
        export([row["line"] for row in rows])
        await db.execute(sql("DELETE FROM aria_data.semantic_memories WHERE id = ANY(:ids)"), {"ids": [row["id"] for row in rows]})
        await db.commit()
    return {"applied": act, "rows": len(rows)}
