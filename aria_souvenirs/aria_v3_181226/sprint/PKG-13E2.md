# PKG 13-E2 — Her own schedule; her allowance is hers to move
Points 7 · Budget 84 tool calls · Restart `aria-api`, `aria-engine` · Review: none · Model: top

1. **S-272 Her own schedule (5).** Recurring tickets and wake-ups she creates, honoured within her
   allowance, in a store she owns: `cron_jobs.yaml` is not touched and the consent gate on the job
   schedule stays as it is. An entry starts a session of hers or of an agent she can delegate to,
   never a skill payload, an isolated agent or an operator's job (B-131). A wake-up skipped for lack
   of allowance is a row she can read, with the reason. Needs 13-A and the allowance.
   Clean-up rule (resolution, section 5): a size bound, a question to her at the bound, an archive she can read.
2. **S-276 Her share is hers to move (2).** She can hold requests back for a larger task and move her
   own share (B-137). The reserves and the counter are out of reach of any tool, route or memory key;
   a test shows it.

**Read first.** `aria_engine/scheduler.py`, the allowance code (grep `allowance`),
`aria_skills/api_client/` (the allowance tool), `aria_mind/cron_jobs.yaml`, the `runs` table of 13-A.
**Lead checks after deploy.** Enabled jobs of `cron_jobs.yaml` equal before and after. A wake-up she
creates fires once and is charged to her share.
