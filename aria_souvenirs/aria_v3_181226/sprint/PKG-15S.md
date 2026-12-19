# PKG 15-S — Security Events shows every guard
Points 7 · Budget 70 tool calls · Restart `aria-api`, `aria-engine`, `aria-web` · Review: lead reads the diff · Model: careful

The owner, 2026-12-19: "is it really working, security events? and matching our guardrails?"
Found by the lead (see `BACKLOG_FROM_DASHBOARD_191226.md`): `aria_data.security_events` holds 13
rows in ten months. Writers: chat screening (`aria_engine/session_protection.py`), her
`input_guard` tools, her weekly scan, anything that posts to `POST /security-events` (5 rows are
from tests). The newest three are false alarms: the operator's own job texts flagged `prompt_leak`.

1. **A refusal of a guard is one event (4).** One helper, used by every guard, writes a row
   (`threat_type` = the guard's name, `source`, `blocked` true, a preview of at most 200
   characters that holds no key, token or message body). It never raises, never delays and never
   changes the guard's answer; at most one row for the same guard, agent and reason in ten minutes
   (the row carries the count). Guards to cover, each found by reading the code, not by this list
   alone: the consent gate (changes held for the operator), the signed identity of an agent
   (`deps.verified_caller` and what refuses beside it), the allowance at the gateway (a blocked
   period is one event), the memory scopes and the private session, the refusal of a write outside
   `aria_memories/`, refused schema steps. For each guard a test proves its decision is the same
   with the helper failing.
2. **False alarms (1).** The text the scheduler sends for a job is exempt from the `prompt_leak`
   pattern only; every other pattern still reads it. A test with the publisher's job text.
3. **The route refuses test rows (1).** `POST /security-events` answers 422 for a source of tests
   (the list lives in the catalog or the router's settings, not in the page). Write
   `security_events_cleanup.py --dry-run|--apply` (export to
   `aria_memories/exports/security_events/`, then delete the rows of test sources): the lead runs it.
4. **The page (1).** First block "Guards": one line for each guard with its last refusal and its
   count for 24 hours and 7 days; a guard that never refused says "never". The list filters by
   guard. The advisory block stays. `api_client__get_security_events` answers as before.
**Do not** touch `NAVIGATION`. **Read first:** `src/api/routers/security.py`, `session_protection.py`,
`aria_skills/input_guard/`, `src/api/deps.py`, the consent, allowance, memory-scope and path
checks, the security page, their tests.
