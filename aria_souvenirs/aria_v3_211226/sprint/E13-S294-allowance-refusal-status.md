# E13-S294: Return an allowance refusal as HTTP 429
**Epic:** E13 — API correctness | **Priority:** P2 | **Points:** 1

**Status:** Fix integrated in the isolated review branch; not deployed.

## Historical problem and resolution

The original proposal found that a wrapped allowance refusal was reported as
404 and a direct refusal as 502. It proposed 429 for both while preserving
provider-failure and other session-error handling.

Review found that the API client ordinarily retries 429 responses, including
chat POSTs. Therefore a status-only change was not behavior-neutral: replay
after an earlier tool iteration could have side effects. The isolated change
uses a machine-readable allowance discriminator so the updated client does
not retry that refusal while ordinary throttling retains its existing retry
behavior. Refusal detail and the delegated session are preserved. Older clients
or intermediaries may not honor the discriminator; their compatibility is not
established by this ticket.

## Verification and limits

Focused checks cover direct and wrapped refusal, non-retry behavior, ordinary
429 throttling, provider failures and session errors. The isolated attachment
HTTP-refusal correction is recorded separately on the
[review board](../SPRINT_CHAT_ACTORS_211226.md). These are source/test claims,
not proof of live PostgreSQL behavior or deployment.

## Constraints

| Rule | Evaluation |
|---|---|
| 0 | Existing tools and allowance policy remain; no new gate. |
| 1 | API and existing client path retain their layer boundaries. |
| 2 | No secret handling change. |
| 3 | No model selection change. |
| 4 | Isolated Compose acceptance remains a release gate. |
| 5 | No Aria runtime file writes added. |
| 6 | No soul changes. |
| 7 | No new dependency. |
| 8 | Share the refusal discriminator rather than duplicating policy. |
| 9 | No persistent store added. |
| 10 | No model-call routing change. |
