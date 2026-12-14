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

## Budget
X bills per request. Before each paid call the skill checks this month's ledger
(memory key `x_budget_YYYY-MM`) against `X_MONTHLY_BUDGET_USD` (default 5), released
pro rata through the month so it cannot be spent in the first days. The prepaid credit
in the X developer console, with auto-recharge off, is the hard limit.

## Setup (operator)
1. https://console.x.com with the account that will post: create an app, user
   authentication "Read and write", generate API key/secret and access token/secret.
2. Buy credit; keep auto-recharge off.
3. Mark the account as automated in X settings.
4. Fill `X_API_KEY`, `X_API_SECRET`, `X_ACCESS_TOKEN`, `X_ACCESS_SECRET` in `.env`,
   then recreate `aria-api`.
