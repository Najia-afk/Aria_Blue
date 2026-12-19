# PKG 13-A — Signed caller identity, runs, operator log
Points 9 · Budget 110 tool calls · Restart `aria-api`, `aria-engine` · Review: security · Model: top

**Goal.** The API knows which agent and which session is calling, or that it is the operator, in a way
that sandbox code or another holder of the API key cannot forge. Later packages grant things on it.

1. **S-220 Signed identity (3).** Today (S-220a, `aria_skills/turn_identity.py`): `X-Aria-Agent` and
   `X-Aria-Caller-Session` are set from the session row by `ChatEngine.send_message` and
   `StreamManager._handle_message`, sent by `api_client._request_with_retry`, read by
   `deps.registered_caller` and `deps.calling_session_id`. They are unsigned, so they may only be used
   to refuse. Make them verifiable: the engine signs agent, session and time with a secret that only
   the engine and the API can read; the API verifies and offers a verified identity beside today's
   readers; the operator's identity comes from the operator key. No new environment variable, compose
   line or container recreate: generate the secret at first start and keep it where both servers
   already read (a row created by the schema steps), and say in the commit why that place. A missing
   or bad signature is treated as today (refuse-only), never as an error for her. The dashboard proxy
   keeps dropping `X-Aria-*`. A turn-scoped token for her sandbox scripts is a design note in the
   commit body only (C-1 waits for the owner). Readings: Z-20, B-44, B-55.
2. **Transcript from her next cycle (1).** `agent_manager__read_delegate_transcript` answers only in
   the session that delegated (`metadata.started_by_session`). With a verified agent identity, serve
   it to the same agent in a later session too. Refusals keep their reasons.
3. **DA-4 `runs` table (3).** One row per scheduled run and per delegated run, written by the
   scheduler and the engine: job, session, agent, start, end, outcome, provider requests (from the
   usage rows). Kept when sessions are purged later (B-60): say so as its clean-up rule. Evidence:
   `COUNCIL-3-data-architecture.md`, "D-4" and the design above it.
4. **C-9 Operator action log (2).** One append-only table for operator actions that have no ticket
   (approve, reject, delete, admin routes): key class, action, target, time. Append-only by code now,
   by database role later (DA-7). Evidence: `COUNCIL-2-cybersecurity.md`, row C-9.

**Read first.** `aria_skills/turn_identity.py`, `aria_skills/api_client/__init__.py`, `src/api/deps.py`,
`src/api/auth.py`, `aria_engine/chat_engine.py`, `aria_engine/streaming.py`, `aria_engine/scheduler.py`,
`aria_engine/telemetry.py`, `src/api/db/models.py`, `src/api/db/session.py`, the transcript route
(grep `started_by_session`), `tests/unit/test_turn_identity.py`, `tests/unit/test_delegate_transcript.py`.
**Not here.** Tickets (13-B), idempotent repeats (14-P), login (15-A).
**Lead checks after deploy.** Schema steps ran, none failed. One work cycle writes a `runs` row. An
unsigned header still only refuses. The publisher's tool names are equal before and after.
