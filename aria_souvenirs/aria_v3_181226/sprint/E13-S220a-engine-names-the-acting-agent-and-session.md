# S-220a: The engine names the acting agent and session on every API request of a turn
**Epic:** E13 — Sprint 12 | **Priority:** P0 | **Points:** 2 | **Phase:** 1 (deploy batch 1b; first slice of S-220)

## What this changes for Aria
Nothing she can see: no tool, argument, answer or prompt changes. Every API request made by a tool
during one of her turns, or a turn of one of her agents, now carries two headers that say which agent
and which chat session is acting. Two tickets use them: S-152 (a public post needs a draft written by
another registered agent) and S-167 (she reads the transcripts of the sessions she started, and only
those).

## Problem
- The API cannot tell which agent or session made a request. Every skill uses the same key
  (`aria_skills/api_client/__init__.py:75-78`), and `assigned_to`, authorship and "who started this
  session" are body fields a model can write.
- Two agents stopped on 2026-12-18 had each started to build this, differently: one context variable
  for the agent inside `aria_skills/api_client`, another for the session in a new engine module, both
  set in `aria_engine/chat_engine.py` and `aria_engine/streaming.py`. Two mechanisms for one fact would
  have conflicted at integration.

## Root Cause
Identity was never carried from the engine, which knows the session row, to the API. S-220 is the full
answer (signed identity, operator from the key); this slice is the part two tickets of the first wave need.

## Fix
Commits `c2cdaba` and `fbb2185` on the integration branch.
1. New `aria_skills/turn_identity.py`: header names `X-Aria-Agent` and `X-Aria-Caller-Session`, two
   context variables, `begin_turn(agent_id, session_id)`, `turn_headers()`. A value that is not a plain
   header value (empty, longer than 100 characters, not printable ASCII) is not sent.
2. `aria_engine/chat_engine.py` (`send_message`) and `aria_engine/streaming.py` (`_handle_message`):
   `begin_turn(session.agent_id, <session id>)` right after the session row is loaded. The names come
   from the database row, never from a request field or a tool argument.
3. `aria_skills/api_client/__init__.py` (`_request_with_retry`): the turn's headers are added to every
   request and win over a header of the same name passed by a skill.
4. `src/api/deps.py`: the only readers. `calling_session_id(request)` returns the session id when the
   header is a UUID, else `""`. `registered_caller(request, db)` returns the agent name when it has a
   row in `aria_engine.agent_state`, else `""`.
5. `tests/check_architecture.py`: `turn_identity` joins the shared modules of the skills package.
6. Tests (`tests/unit/test_turn_identity.py`, 20 cases): no header outside a turn; two turns at once
   keep their own names; a task started inside a turn carries the turn; a forged header passed by a
   skill is replaced; both engines call `begin_turn` once with `session.agent_id`; the readers; the
   dashboard proxy's allow-list (S-287) does not hold the two names.

**Not a proof of identity yet.** Any caller that holds the API key can send the headers; the dashboard
proxy drops them (S-287). A route may use them to refuse, never to grant more than the key grants.
Signing them is S-220.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer | ✅ | The module sits in the skills package; the engine sets, `api_client` sends, the API reads |
| 2 | .env for secrets | ✅ | No secret involved; the headers hold an agent name and a session id |
| 3 | models.yaml single source | ❌ | No model reference |
| 4 | Docker-first testing | ✅ | All three Python containers have `aria_skills` (checked) |
| 5 | aria_memories only writable path | ❌ | Not touched |
| 6 | No soul modification | ❌ | Not touched |

## Dependencies
S-287 first (the proxy must drop the headers before a route trusts them to refuse). S-152 and S-167
build on this. S-220 replaces the trust model.

## Verification
```bash
# 1. Tests under the three environments:
~/.aria_clones/run_suite.sh api <clone> s220a
# EXPECTED: 0 failing ids

# 2. After the restart, a turn's API calls carry the agent (count only, from the API's access log or
#    from a draft row whose author was recorded from the header; see S-152, Verification).
```

## Rollback
Revert the two commits and restart `aria-api` and `aria-engine`. No data is involved.

## Prompt for Agent
Done by the lead. To repeat: read `aria_skills/api_client/__init__.py` (`_request_with_retry`),
`aria_engine/chat_engine.py` (`send_message`, the session load), `aria_engine/streaming.py`
(`_handle_message`), `src/api/deps.py`; apply Fix 1 to 6. Constraints 1, 2 and 4 apply.
