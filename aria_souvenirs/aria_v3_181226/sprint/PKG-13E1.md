# PKG 13-E1 — Executor for what she queues; the cycle packet
Points 8 · Budget 100 tool calls · Restart `aria-api`, `aria-engine` · Review: defects · Model: top

**Before it starts.** Tickets are in use (13-B to 13-D deployed, the switch done). The lead has sent
her the one batched question about the packet (L-7, B-139) and her answer is in the task. Silence is
no answer if she never saw the question.

**S-226 (8).** An executor runs only what she queues; it never chooses work for her. Claim and lease;
the packet in the specialist's prompt, labelled as data; one closing call that is one transaction
with an idempotency key; the result returns to her as an event. When she names a focus instead of an
agent, route as `agent_manager__spawn_focused_agent` does today; the transcript is kept while the
ticket is open (B-136). An entry starts a session of hers or of an agent she can delegate to: never a
skill payload directly, never an isolated agent, never the operator's jobs (B-131). The `work_cycle`
job text offers the packet and the closing write and does not require them (L-7); the edit keeps a
reverse patch. Measure provider requests per cycle before and after, from the usage rows.

**Clean-up rule.** Leases expire by time; state where the expired ones go.
**Read first.** `REVIEW-8-work-tracking-synthesis.md` "What a work cycle costs";
`REVIEW-8c-agent-native-task-systems.md`; `REVIEW-9-workspace-and-endpoints.md` (R9-1, R9-2);
`aria_engine/scheduler.py`, `aria_engine/chat_engine.py`, `aria_skills/agent_manager/`,
`aria_mind/cron_jobs.yaml` (`work_cycle`), the allowance code (grep `allowance`).
**Lead checks after deploy.** Three completed cycles against the baseline; requests per cycle; no
session started for the publisher by the executor.
