"""What the seeding pipeline keeps of a job's answer and of an activity (S-163).

The scheduler turns the answer of a productive job into a thought, and POST /analysis/seed-memories
turns thoughts and activities into semantic memories. Both kept material without content: the first
500 characters of a report (its header), a tool call printed as text, the bare label of an activity.
"""
import json
import re

MIN_ANSWER_CHARS = 30  # a shorter answer says nothing worth a thought or a hand-off
THOUGHT_ANSWER_CHARS = 1500  # a thought holds the answer of its job up to here, cut at a line end
RESULT_PREVIEW_CHARS = 200
ARGS_PREVIEW_CHARS = 100
OUTCOME_FIELD_CHARS = 300
PREVIEW_KEYS = ("result_preview", "args_preview")
# A tool call printed as text, at the start of an answer or right after the "[job]" mark of a thought.
TOOL_CALL_TEXT = re.compile(r"^\s*(\[[^\]\n]*\]\s*)?(<tool_call>|<function=)")


def is_tool_call_text(text: str | None) -> bool:
    """Whether a text is a tool call printed as text instead of an answer."""
    return bool(TOOL_CALL_TEXT.match(text or ""))


def thought_text(job_key: str, answer: str | None) -> str | None:
    """The thought a productive job leaves: its answer in whole lines, up to THOUGHT_ANSWER_CHARS.

    None when the answer is too short to say anything or is a tool call printed as text.
    """
    answer = (answer or "").strip()
    if len(answer) <= MIN_ANSWER_CHARS or is_tool_call_text(answer):
        return None
    if len(answer) > THOUGHT_ANSWER_CHARS:
        cut = answer.rfind("\n", 0, THOUGHT_ANSWER_CHARS)
        answer = answer[:cut if cut >= THOUGHT_ANSWER_CHARS // 2 else THOUGHT_ANSWER_CHARS].rstrip()
    return f"[{job_key}] {answer}"


def _says_something(value) -> bool:
    """Whether a detail holds free text: a string of several words, directly or one level down."""
    if isinstance(value, str):
        return len(value.split()) > 1
    if isinstance(value, dict):
        value = list(value.values())
    return isinstance(value, list) and any(isinstance(item, str) and _says_something(item) for item in value)


def _as_text(value) -> str:
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, (list, dict)) and value:
        return json.dumps(value, default=str, ensure_ascii=False)
    return ""


def activity_record(action: str, skill: str | None, details: dict | None) -> str | None:
    """The text an activity is remembered by, or None when it carries nothing to remember.

    The label (action, skill) is followed by the result and argument previews. When the details
    state an outcome in words (goal, criterion, evidence, result ...), every text, list or object
    among them follows as "key: value". An activity with no preview and no such words is a label
    without payload: it is not stored.
    """
    details = details if isinstance(details, dict) else {}
    result_preview = _as_text(details.get("result_preview"))
    if is_tool_call_text(result_preview):
        result_preview = ""
    args_preview = _as_text(details.get("args_preview"))
    others = {key: value for key, value in details.items() if key not in PREVIEW_KEYS}
    stated = []
    if any(_says_something(value) for value in others.values()):
        stated = [f"{key}: {_as_text(value)[:OUTCOME_FIELD_CHARS]}" for key, value in others.items() if _as_text(value)]
    if not (result_preview or args_preview or stated):
        return None
    return (
        f"Action: {action}"
        + (f" | Skill: {skill}" if skill else "")
        + (f" | {result_preview[:RESULT_PREVIEW_CHARS]}" if result_preview else "")
        + (f" | Args: {args_preview[:ARGS_PREVIEW_CHARS]}" if args_preview else "")
        + "".join(f" | {item}" for item in stated)
    )
