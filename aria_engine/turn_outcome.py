"""How a turn ended when the engine ended it, not the model (S-167).

``finish_reason`` of a chat response is the model's own value unless the engine stopped the
turn. A reader of the response compares it with the name below, never with a typed string.
"""
import re

# The engine ended the tool loop at the turn's budget (ChatEngine._turn_budget): the time limit
# passed, or every allowed round called tools. The answer is the last text or a closing summary.
TURN_CUT = "budget_exhausted"
# The answer the engine writes itself when the model gave none; not a text of the agent.
EMPTY_ANSWER = "I completed the requested actions, but the final summary content was empty."
# The engine asked once more and still has no answer: the turn, its job, its delegation and its ticket
# run are not done, and the text of the answer says why.
UNANSWERED = "no_answer"
EMPTY, PRINTED = "empty", "printed_call"
# What the model is told when it is asked once more.
ASK_AGAIN = {
    EMPTY: ("Your last answer was empty. If a tool result asks for a next step you have not taken, take it first with its tool. Then give the answer this task asks for, in the form it asks for (a letter stays a "
            "letter): from what you have read, with nothing about this notice or the job. Say in it what you could not find."),
    PRINTED: ("Your last answer was a tool call written as text. It was not run: text is never run. Make the call through "
              "the tool interface if you still need it, or give now the answer this task asks for, in the form it asks for."),
}
LAST_ROUND = (
    "The budget of this task is used and no tool runs any more. Give now the answer this task asks for, in "
    "the form it asks for, not a tool call: from what you found or produced (returned paths, tool output), and say what is missing.")
LAST_ROUND_SECONDS = 40  # one try of the round after the budget; two fit the margin the caller waits
_WHY = {
    EMPTY: "the model gave an empty answer",
    PRINTED: "the model wrote a tool call as text instead of making it, and text is never run",
}
_TIMED_OUT = "the model did not answer in time"


def fault_of(text: str | None) -> str:
    """What is wrong with a final answer, or "": it is empty, or a tool call printed as text."""
    from aria_engine.seed_text import is_tool_call_text

    if not (text or "").strip() or (text or "").startswith(EMPTY_ANSWER):
        return EMPTY
    return PRINTED if is_tool_call_text(text) else ""


def unanswered(fault: str, tools_ran: bool = False) -> str:
    """The text of a turn without an answer: the plain reason, and what may have happened all the same."""
    return (f"There is no answer to this: {_WHY.get(fault, fault)}, also when it was asked once more."
            + (" The tools it had called before did run; their results are in this session." if tools_ran else ""))


def model_failed(error: object) -> str:
    """A model or provider that did not answer, in plain words for the one who waits."""
    text = str(error)
    if "timed out" in text.lower():
        return f"There is no answer to this: {_TIMED_OUT}, also when it was asked once more."
    if "refuses the key" in text or "AuthenticationError" in text:
        return "There is no answer to this: the provider refuses my key, it has expired or was withdrawn. Only a new key helps."
    if "quota cooldown" in text.lower() or "free-models-per-day" in text.lower():
        return "There is no answer to this: my free model requests of today are used up. They come back at midnight UTC."
    return "There is no answer to this: the model could not be reached or refused the request."


# A greeting in place of the work. Narrow on purpose: it counts only for a task that needs a tool and used none.
_GREETING = re.compile(
    r"^\W*(?:hi|hello|hey|greetings|good (?:morning|afternoon|evening|day)|bonjour|salut|hallo|guten (?:morgen|tag|abend))\b", re.I)
_OFFER = re.compile(
    r"\b(?:how (?:can|may) i (?:help|assist)|what (?:can|may) i do for you|what would you like|how can i be of|"
    r"comment puis-je|wie kann ich)\b", re.I)


def only_greets(text: str | None) -> bool:
    text = (text or "").strip()
    return bool(_GREETING.match(text) and _OFFER.search(text)) and len(text.split()) <= 60
