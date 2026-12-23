"""How a turn ended when the engine ended it, not the model (S-167).

``finish_reason`` of a chat response is the model's own value unless the engine stopped the
turn. A reader of the response compares it with the name below, never with a typed string.
"""

# The engine ended the tool loop at the turn's budget (ChatEngine._turn_budget): the time limit
# passed, or every allowed round called tools. The answer is the last text or a closing summary.
TURN_CUT = "budget_exhausted"
# The answer the engine writes itself when the model gave none; not a text of the agent.
EMPTY_ANSWER = "I completed the requested actions, but the final summary content was empty."
