# PKG 16-A — Owner and sensitivity on memories and sessions; the private session
Points 13 · Budget 140 tool calls · Restart `aria-api`, `aria-engine`, `aria-web` · Review: none · Model: top

**Goal.** Every memory and session says whose it is and how sensitive it is, one filter decides what
may enter a prompt or leave the machine, and the owner can hold a conversation that is not kept.
The owner accepted the council's defaults on 2026-12-19.

1. **S-175 Provenance, sensitivity and owner; one scope filter (8).**
   - Columns on memories and on sessions (scope columns stay on session rows): who it belongs to,
     its sensitivity class, where it came from. Not null with a server default; the class is checked
     against one list in the configuration, in the route (no constraint on an existing table).
   - Four classes, as review 4 proposes them. A row written from the owner's own chat sessions starts
     as personal. `secret` means refused or redacted at write. Provenance is set by the server from
     the verified identity of package 13-A, never from a body or a tool argument.
   - One filter function, used by every read that feeds a prompt, an agent's search, an export or a
     public post. The scope is part of every cache key of the memory cache.
   - A personal memory is usable in the owner's own sessions at once (B-64): no "held until
     approved". A tool answer says how many rows were withheld and of which class; she sees the
     class of a row. The operator can change the class of a row (operator key).
   - Existing rows take the column default. Classing them by origin is an operator command with a
     dry run that prints counts; it is not run here and not at start-up.
2. **S-176 Private session (5).** Flagged when it is created; archival, sentiment and seeding skip it;
   its messages are deleted when it ends, and the fact and the time of the session are kept. The
   chat page offers it and says what remains: logs, that night's backup, what the provider received.
   She is told at the start of such a session that it is not kept. A hold never applies to it.

**Clean-up rule.** State it for the new columns' data and for what a private session leaves.
**Read first.** `REVIEW-4-privacy-multiuser.md` (T6, T7, T8 and the classes), `REVIEW-5-ux.md`
(finding 10), `src/api/db/models.py`, `src/api/db/session.py`, `src/api/routers/memories.py`,
`aria_engine/memory_cache.py`, `aria_engine/chat_engine.py`, `src/api/routers/engine_chat.py`, the
session archive and the seeding and sentiment code (grep `archive`, `seed`, `sentiment` in
`src/api/routers/`), the chat template under `src/web/templates/`.
**Not here.** Forget a session (S-177), retention (S-178), guests (S-180), the provider policy (S-179).
**Lead checks after deploy.** Schema steps ran, none failed. A private session leaves no message,
no archive row, no sentiment row and no semantic row. The publisher still receives no memory.
