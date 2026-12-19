# PKG 14-C — Digests, history of her files, lessons from events
Points 9 · Budget 90 tool calls · Restart `aria-api`, `aria-engine` · Review: none · Model: routine

1. **S-235 Digests for the review jobs and the social brief (3).** One call returns what a review job reads today in many calls (goals moved, failed jobs, proposals decided, posts), computed by the API without a model call. Review 9, R9-5. The job texts may offer the digest; they do not require it, and an edit keeps a reverse patch.
2. **S-228 History of her own files (3).** She can read the history of a file of her workspace through a tool (Z-30): what changed, when, by which agent. Commits are made by the API with the agent as author; nothing is pushed anywhere. Review 8b. State the clean-up rule.
3. **S-275 Lessons that accumulate (3).** Lessons derived from stored events without a model call, each naming the events it comes from (B-135), stored in the existing `lessons_learned`; `tasks/lessons.md` is searchable by her; one weekly reflection job, disabled in the file until the operator enables it.

**Read first.** `REVIEW-9-workspace-and-endpoints.md` (R9-5), `REVIEW-8b-trackers-and-forges.md` (workspace git), `src/api/routers/artifacts.py`, `aria_models/workspace.yaml`, the lessons routes (grep `lessons`), `aria_mind/cron_jobs.yaml`, `aria_skills/api_client/`.
**Rules.** A new tool goes into no skill set the isolated publisher carries. A new job is added disabled.
