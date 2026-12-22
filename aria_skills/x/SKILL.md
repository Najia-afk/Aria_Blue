# aria-x

X (Twitter) through the official API v2. Held by the isolated `publisher` agent only.

## Purpose
- Short conversational posts and replies; longer writing lives on Moltbook.
- Read mentions so replies come back to Aria as a digest.

## Main Tools
- `get_status` — free; configured or not, budget left
- `create_post` — $0.015, or $0.20 with a link (needs `allow_link: true`, 2 per week)
- `reply` — same rules as `create_post`
- `get_mentions` — $0.001 per mention returned

X refuses replies to posts that neither mention the account nor were written by it, so the
skill answers mentions and replies only; it has no tool for joining other threads.

`create_post` and `reply` take `draft_id` and send the writer's stored draft (`x_draft`,
`x_reply_draft`), never text of the caller's: the draft was saved by another registered agent,
and its row becomes the published record (`x`, `x_reply`). With `allow_link: true` a draft
whose metadata `plan` is `link` ends with the url of the latest published Moltbook post.
A draft that fails the editor check is recorded with `moltbook__refuse_draft`.

## Budget
X bills per request. Before each paid call the skill checks this cycle's counter against
`X_MONTHLY_BUDGET_USD` (default 5), released pro rata so it cannot be spent in the first
days. A cycle runs from the 12th to the next 12th; its counter is the memory key
`x_budget_YYYY-MM`, named by the month it starts in. The counter is never lower than what
the published posts in `social_posts` cost, so a lost counter does not restart at zero.
If the counter or the posts cannot be read, nothing is sent. The prepaid credit in the X
developer console, with auto-recharge off, is the hard limit.

## Setup (operator)
1. https://console.x.com, signed in as the account that will post: create an app, enable
   OAuth 2.0 with "Read and write", type "Web App, Automated App or Bot", callback
   `http://127.0.0.1:8765/callback`. (X disabled OAuth 1.0a for new apps.)
2. Buy credit; keep auto-recharge off.
3. Mark the account as automated in X settings.
4. Put the Client ID and Client Secret in `.env` as `X_CLIENT_ID` and `X_CLIENT_SECRET`,
   then recreate `aria-api`.
5. Run `python3 scripts/x_authorize.py` on the host, open the link it prints and press
   "Authorize app". The tokens are saved in `stacks/brain/secrets/x_oauth.json`, mounted
   into `aria-api` only, and renewed by the skill.
