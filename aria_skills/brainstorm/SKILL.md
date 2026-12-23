# aria-brainstorm

Support level: advanced compatibility (specialist use)

A place to put several answers to one question side by side, choose one, and say later what became of it.

## When it is worth it
- You do not know yet how to go on, and more than one way is possible.
- A first idea is there and you want to see what it hides before you spend a day on it.

When the next step is clear, take it: no brainstorm is needed, also not because a day began or a list is short.
This is advice. You decide, and you may brainstorm for the pleasure of it.

## One way to use it
1. `start_session` with one concrete question.
2. `add_idea` for each idea. The skill has none of its own: it keeps yours. The answer holds the `idea_id`.
3. Choose one, or none. Two real ideas and a choice are worth more than ten without one.
4. Say what became of it with `follow_idea`, now or weeks later:

```
brainstorm__follow_idea({"idea_id": "3f2a9c1b-2", "became": "ticket", "ref": "goal-1a2b3c4d", "note": "smallest first step"})
```

`became` is `chosen`, `ticket` (also a goal), `post`, `file` or `dropped`. A ticket, post or file is checked: it must
exist, and a private ticket is refused. Its later state is read from it, so one call is enough. `dropped` is a good
answer. An idea you say nothing about is shown as "not said", never as a failure.

## What is kept
- The session, each idea and what became of it are activity rows; the page Creative Pulse shows them.
- The session itself, its techniques and connections live in memory until the API restarts. `follow_idea` works after that.
- `apply_technique` and `get_random_prompt` answer with questions, `evaluate_ideas` with the ideas and the criteria:
  the thinking and the rating are yours.
