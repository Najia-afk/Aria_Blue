# Sprint Module — Working with Aria

> Process module of `prompts/PO_SCRUM_SPRINT.md` (the core). Read it before any step that says "Ask Aria".

## Read Her Stored State First

What Aria works on, what she did and what she learned is stored. Read that before anything else: reading it is not a chat turn and spends none of her requests.

| Her stored state | Dashboard page | Read-only query: the list route (`GET`) of |
|------------------|----------------|--------------------------------------------|
| Goals and priorities | Sprint Board | `src/api/routers/goals.py` |
| Activities: what she did, with which skill, with what result | Activities | `src/api/routers/activities.py` |
| Memories | Memories | `src/api/routers/memories.py` |

A read-only query is one of these list routes, or a `SELECT` in a read-only transaction. Read a route's handler before calling it: a `GET` is not always a read (`tasks/lessons.md`).

## A Question to Aria

- **At most ONE question per session, batched:** collect everything the session needs from her and send it as one message.
- **Why:** each question is a chat turn, and a chat turn spends requests of her daily request quota. Her own work runs on the same quota.
- **Never while she is stopped, and never during a deploy.**
- **Where:** the Chat page of the dashboard; its routes are in `src/api/routers/engine_chat.py`.
