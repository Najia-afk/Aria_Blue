# S-150: Telegram webhook requires its secret — fail closed, operator routes behind the admin key, not mounted while unused
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 1 | **Phase:** 1

## What this changes for Aria
Nothing in her prompt, tools or results. The Telegram channel has never been used (0 sessions). The
routes answer 404 while the bot token and the webhook secret are not both set; re-enabling the channel
later needs an edit of `stacks/brain/.env` by the owner, after she has made an encrypted copy of her
secret set (council resolution, section 9).
**Status:** Ready, not implemented (written 2026-12-18)

## Problem
A caller with no credential can make the API run a chat turn as agent `aria` with tools. Source: `REVIEW-4-privacy-multiuser.md`, "What can be reached without credentials" and risk 5 (ticket T3). Line numbers are those of commit `9674b01`; the working tree is identical for every file cited (re-verified 2026-12-18). Nothing was exercised against the live API. The path, in code:

1. **No API key on the router.** Every data router is mounted with `_api_deps` (`src/api/main.py:642-674`); the Telegram router is mounted bare (`src/api/main.py:675-677`).
2. **The secret is optional.** The webhook compares the secret header only if a secret is configured (`src/api/routers/telegram.py:175-177`). Presence check in the running `aria-api` container on 2026-12-18 (values never read): `TELEGRAM_WEBHOOK_SECRET` empty, `TELEGRAM_BOT_TOKEN` set, `TELEGRAM_ALLOWED_USER_ID` set. Today no header is required.
3. **The sender check is the only gate left, and it trusts the request.** It reads the sender id from the request body (`:137-141`), and with no allowed user configured it lets everyone through (`if allowed_user and …`).
4. **What an accepted update does.** It creates or reuses a session for agent `aria` (`:94`) and sends the text with `enable_tools: True` (`:114`), using the API's own key (`:88`, `:109`).
5. **The three operator routes share the bare mount.** `register-webhook` (`:187-212`) takes the destination from its caller and registers it with the bot token, adding the secret only if one is set (`:198-202`); `webhook-info` (`:215-225`) and `DELETE /webhook` (`:228-238`) also call Telegram with the token. The comment at `src/api/main.py:676` says they are "protected by the secret + token"; no code does that. The standard API key would not be enough either: the dashboard proxy adds it to every `/api/*` call that is not `admin/` (`src/web/app.py:104-108`), for anyone who reaches port 5050 (S-148).
6. **Message text is logged**: the first 80 characters at `:143`, and the id of a refused sender at `:140`.

Measured use, read-only: 0 sessions titled `Telegram — …` in `aria_engine.chat_sessions` and `chat_sessions_archive`; no `aria_memories/memory/telegram_sessions.json`; 0 webhook log lines in the current `aria-api` container (up 3 days). The channel is not in use.

## Root Cause
- Two conditions are written fail-open: `if expected_secret and …` (`telegram.py:176`) and `if allowed_user and …` (`:139`). An unset variable switches the check off instead of switching the route off.
- `stacks/brain/.env.example:209` documents the secret as "(optional)", and `stacks/brain/docker-compose.yml:523` defaults it to empty.
- One `APIRouter` (`telegram.py:27`) carries a route that Telegram must reach without an API key and three routes only the operator should reach, so one `include_router` call decides for all four.

## Fix
**Design choice: not mounted while not configured, and refusing inside the route as well.** `src/api/main.py` mounts the Telegram routers only when a bot token AND a webhook secret are both set; otherwise `/api/telegram/*` answers 404 like any unknown path, and one warning per API worker says so at start-up.
- Why unmounted rather than mounted-but-refusing: with no handler there is nothing to get wrong; `webhook-info` can no longer be used to make the API call Telegram (the review's own `GET` did that once); the OpenAPI document stops advertising a channel that does not work.
- What the dashboard shows: nothing changes. No template or script under `src/web/` calls `/api/telegram/*` (the only matches are the `telegram` skill description, `src/web/templates/skills.html:138`, and the platform tab of the social page, `social.html:296-320`, both about rows in `social_posts`), and the health router has no Telegram field.
- Cost: bringing Telegram back needs a container recreate, which a new `.env` value needs anyway (a restart does not re-read `.env`).
- The route still refuses by itself when the secret is empty, so mounting it by mistake, or a test that mounts it directly, cannot reopen the hole. The sender check stays as a second gate and also fails closed.
- The three operator routes move to a second router mounted with `_admin_deps` (`require_admin_key`). The standard key is not enough, see Problem 5. `require_admin_key` is fail-open only when `ARIA_ADMIN_KEY` is unset outside production mode (`src/api/auth.py:79-82`); it is set in the container.
### 1. `src/api/routers/telegram.py` — two routers and one switch
**BEFORE** (`src/api/routers/telegram.py:27`)
```python
router = APIRouter(prefix="/telegram", tags=["telegram"])
```
**AFTER**
```python
# Telegram calls /webhook itself and cannot send an API key: that route is guarded
# by the webhook secret. The three operator routes are on admin_router, which
# src/api/main.py mounts behind the admin key.
router = APIRouter(prefix="/telegram", tags=["telegram"])
admin_router = APIRouter(prefix="/telegram", tags=["telegram"])


def telegram_enabled() -> bool:
    """The channel exists only when a bot token AND a webhook secret are configured."""
    return all(
        os.environ.get(name, "").strip()
        for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_WEBHOOK_SECRET")
    )
```
### 2. `src/api/routers/telegram.py` — sender check fails closed; no message text and no sender id in the log
**BEFORE** (`src/api/routers/telegram.py:136-143`)
```python
    # Security: only respond to the allowed user
    allowed_user = os.environ.get("TELEGRAM_ALLOWED_USER_ID", "")
    from_id = str(message.get("from", {}).get("id", ""))
    if allowed_user and from_id != allowed_user:
        logger.warning("Blocked Telegram message from unknown user %s", from_id)
        return

    logger.info("Telegram incoming from chat_id=%s: %r", chat_id, text[:80])
```
**AFTER**
```python
    # The sender id is read from the request body, so it means something only
    # because the webhook secret has already shown the body comes from Telegram.
    # It is a second check, never the only one; with no allowed user configured
    # nobody is allowed.
    allowed_user = os.environ.get("TELEGRAM_ALLOWED_USER_ID", "").strip()
    from_id = str(message.get("from", {}).get("id", ""))
    if not allowed_user or from_id != allowed_user:
        logger.warning("Blocked Telegram message: the sender is not the allowed user")
        return

    logger.info("Telegram incoming: %d characters", len(text))
```
### 3. `src/api/routers/telegram.py` — the secret is mandatory
**BEFORE** (`src/api/routers/telegram.py:174-177`)
```python
    # Validate secret token if configured
    expected_secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
    if expected_secret and x_telegram_bot_api_secret_token != expected_secret:
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
```
**AFTER**
```python
    # Fail closed: with no secret configured every update is refused, whatever it
    # carries (main.py does not even mount this route then). Same answer for a
    # missing and a wrong secret; constant-time comparison.
    expected_secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
    presented = (x_telegram_bot_api_secret_token or "").encode()
    if not expected_secret or not secrets.compare_digest(presented, expected_secret.encode()):
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
```
### 4. `src/api/routers/telegram.py` — a webhook is never registered without the secret
**BEFORE** (`src/api/routers/telegram.py:197-202`)
```python
    webhook_url = url.rstrip("/") + "/api/telegram/webhook"
    secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")

    payload: dict = {"url": webhook_url}
    if secret:
        payload["secret_token"] = secret
```
**AFTER**
```python
    webhook_url = url.rstrip("/") + "/api/telegram/webhook"
    secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if not secret:  # a webhook is never registered without its secret
        raise HTTPException(status_code=503, detail="TELEGRAM_WEBHOOK_SECRET not set")

    payload: dict = {"url": webhook_url, "secret_token": secret}
```
### 5. `src/api/main.py` — mount only when configured, operator routes behind the admin key
**BEFORE** (`src/api/main.py:675-677`)
```python
# Telegram webhook: no API key (Telegram calls /webhook directly, validated by TELEGRAM_WEBHOOK_SECRET)
# Admin endpoints /register-webhook, /webhook-info protected by the secret + token
app.include_router(telegram_router)
```
**AFTER**
```python
# Telegram is mounted only when a bot token AND a webhook secret are configured.
# /webhook takes no API key (Telegram calls it) and is guarded by the secret;
# /register-webhook, /webhook-info and DELETE /webhook need the admin key.
if telegram_enabled():
    app.include_router(telegram_router)
    app.include_router(telegram_admin_router, dependencies=_admin_deps)
    _logger.warning("Telegram webhook mounted: bot token and webhook secret are set")
else:
    _logger.warning(
        "Telegram webhook NOT mounted: TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET "
        "must both be set; /api/telegram/* answers 404"
    )
```
### 6. One-line edits — BEFORE is each `-` line (exact current text), AFTER each `+` line; a line starting with a space is unchanged context
```diff
@@ src/api/routers/telegram.py:19-20
 import os
+import secrets
 from pathlib import Path
@@ src/api/routers/telegram.py:187
-@router.post("/register-webhook")
+@admin_router.post("/register-webhook")
@@ src/api/routers/telegram.py:215
-@router.get("/webhook-info")
+@admin_router.get("/webhook-info")
@@ src/api/routers/telegram.py:228
-@router.delete("/webhook")
+@admin_router.delete("/webhook")
@@ src/api/main.py:599
-    from .routers.telegram import router as telegram_router
+    from .routers.telegram import router as telegram_router, admin_router as telegram_admin_router, telegram_enabled
@@ src/api/main.py:636
-    from routers.telegram import router as telegram_router
+    from routers.telegram import router as telegram_router, admin_router as telegram_admin_router, telegram_enabled
@@ stacks/brain/.env.example:209
-# Webhook secret for Telegram webhook mode (optional)
+# Webhook secret, 1-256 characters of A-Z a-z 0-9 _ -. REQUIRED for the webhook: while it
+# or TELEGRAM_BOT_TOKEN is empty the API does not mount /api/telegram/* at all (S-150).
@@ tests/test_telegram.py:12-13
         r = api.post("/telegram/webhook", json={"update_id": 1})
-        assert r.status_code in (200, 403)
+        assert r.status_code in (403, 404)  # 404: channel not configured, router not mounted
@@ tests/test_telegram.py:30-31
         r = api.post("/telegram/webhook", json=invalid_payload)
-        assert r.status_code in (200, 403)
+        assert r.status_code in (403, 404)  # never accepted without the secret
@@ tests/test_telegram.py:39
-        assert r.status_code in (200, 503)
+        assert r.status_code in (403, 404)  # admin key required; 404 when not mounted
@@ tests/integration/audit_routes.py:111
-    "/telegram/webhook-info",
```
`tests/test_telegram.py` and `tests/integration/audit_routes.py` run against the live API and are not part of CI; they are edited only so they stop expecting an unauthenticated 200.
### 7. New file `tests/unit/test_telegram_webhook_secret.py` (21 cases, no network, no database)
Pattern: `tests/unit/test_artifacts_api.py` (minimal `FastAPI()` + `TestClient`, `from routers import telegram`). Environment through `monkeypatch.setenv`. One fixture `engine` replaces `telegram._get_or_create_session`, `telegram._chat` and `telegram._send_reply` with `AsyncMock` and replaces `telegram.httpx` with a `MagicMock` whose `AsyncClient` is recorded, so no test can reach Telegram or the engine. The update used everywhere: chat id 1001, sender id 1001, text `hello there`; allowed user `1001` unless stated.

| Test | Cases | Setup | Expected |
|---|---|---|---|
| `test_no_secret_configured_refuses_every_update` | 4: header absent, `""`, `"anything"`, a plausible secret | secret `""`, `router` mounted | 403; `_chat` not awaited; `httpx.AsyncClient` not called |
| `test_wrong_or_missing_secret_is_refused` | 5: absent, `""`, `"wrong"`, secret + `"x"`, secret minus last char | secret set | 403; `_chat` not awaited; no outbound call |
| `test_right_secret_and_allowed_sender_reaches_the_engine` | 1 | secret set, header equal | 200 `{"ok": true}`; `_chat` awaited once with `("session-1", "hello there")`; `_send_reply` awaited with `("1001", <reply>)` |
| `test_right_secret_is_not_enough_without_the_allowed_sender` | 2: allowed user `2002`, allowed user `""` | secret set, header equal | 200 (Telegram gets its 200); `_chat` and `_send_reply` not awaited |
| `test_message_text_and_sender_id_are_not_logged` | 1 | one accepted update, one blocked sender, `caplog` at DEBUG | log contains `Telegram incoming: 11 characters`; contains neither `hello there` nor `1001` |
| `test_channel_is_enabled_only_with_token_and_secret` | 5: both set; token only; secret only; neither; secret of spaces | — | `telegram_enabled()` true only for the first |
| `test_operator_routes_are_separate_and_refused_without_the_admin_key` | 1 | `admin_router` mounted with a dependency that raises 403 | `router` holds exactly `POST /telegram/webhook`; `admin_router` holds exactly the three operator routes; each answers 403; no outbound call |
| `test_a_webhook_is_never_registered_without_the_secret` | 1 | token set, secret `""`, `admin_router` mounted without dependency | 503 naming `TELEGRAM_WEBHOOK_SECRET`; no outbound call |
| `test_main_mounts_telegram_only_when_enabled` | 1 | reads `src/api/main.py` as text | the only two lines containing `include_router(telegram_` are the two directly below `if telegram_enabled():` |

Written and run against a patched copy outside the repository on 2026-12-18: 21 passed; against the code at `9674b01`: 14 failed, 7 passed.
### If Najia wants Telegram back
1. In `stacks/brain/.env`: set `TELEGRAM_WEBHOOK_SECRET` to a new random value (32 or more characters from `A-Z a-z 0-9 _ -`), keep `TELEGRAM_ALLOWED_USER_ID` as her own numeric id, and check that `TELEGRAM_BOT_TOKEN` is a token BotFather still accepts. The values are never printed, logged or committed.
2. Recreate only the API so it reads them, from `stacks/brain/`: `docker compose up -d --no-deps aria-api` (service-scoped, never the bare form; the one case where a restart is not enough; same timing rule as any deploy). The start-up log then says `Telegram webhook mounted`.
3. Register the webhook once through `POST /api/telegram/register-webhook` with the public HTTPS base as `url` and the admin key as `X-API-Key`. The route sends the secret to Telegram, which then returns it in `X-Telegram-Bot-Api-Secret-Token` with every update.
4. Check with `GET /api/telegram/webhook-info` (admin key): the URL is the one registered and there is no last error.

## Constraints
| # | Constraint | Applies | How |
|---|---|---|---|
| 1 | 5-layer architecture | Yes | The change is in the API layer only (router and mount). No skill, ORM or SQL is touched. |
| 2 | `.env` holds secrets | Yes | No value is read, printed or written. No new variable: the comment of the existing `TELEGRAM_WEBHOOK_SECRET` in `stacks/brain/.env.example` changes from "optional" to required. `.env` is not edited by this ticket. |
| 3 | `models.yaml` single source | No | No model name involved. |
| 4 | Docker-first | Yes | Tests run in the host venv with explicit paths. Deploy with `docker restart aria-api` only (no scheduler code changes), never while a cron job is running and not between 17:30 and 19:00 UTC. |
| 5 | Aria writes only under `aria_memories/` | No | Nothing is written. (`telegram_sessions.json` under `aria_memories/memory/` is written only by an accepted update; none exists.) |
| 6 | Soul and prompt files | No | No file under `aria_mind/` is touched. |

## Dependencies
- **None blocking.** Independent of S-151 and S-152; can ship in the same restart. S-158 edits another part of `src/api/main.py`: locate each change by its BEFORE text, the line numbers are those of `9674b01`.
- **S-148** (owner login on dashboard and ingress, decision): related. Until it lands the dashboard proxy hands the standard API key to any caller, which is why the operator routes here require the admin key.
- **S-175** (provenance and sensitivity on memories, decision): related. Not covered here and left to it: the session title contains the Telegram username (`telegram.py:89`) and the chat id is logged when a session is created (`:102`).
- Not covered, recorded for whoever revives Telegram: `aria_skills/social/telegram.py:136-167` is an unused polling handler with no sender check (no job calls `poll_once`); the reply and the error text go to the `chat_id` taken from the body (`telegram.py:158`, `:161`), which is safe only because the body is now authenticated.

## Verification
```bash
# 1. New tests
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x .venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" tests/unit/test_telegram_webhook_secret.py
# EXPECTED: 21 passed
# 2. One switch; nothing fail-open left; one unauthenticated route, three operator routes
grep -c "telegram_enabled()" src/api/main.py src/api/routers/telegram.py
# EXPECTED:
# src/api/main.py:1
# src/api/routers/telegram.py:1
grep -c "if expected_secret and\|if allowed_user and\|text\[:80\]" src/api/routers/telegram.py
# EXPECTED: 0
grep -c "^@router\." src/api/routers/telegram.py; grep -c "^@admin_router\." src/api/routers/telegram.py
# EXPECTED:
# 1
# 3
# 3. Both files still parse (a saved file is live at the next restart)
.venv/bin/python -c "import ast,sys; [ast.parse(open(f).read()) for f in sys.argv[1:]]; print('ok')" src/api/main.py src/api/routers/telegram.py
# EXPECTED: ok
# 4. After the restart: the channel is off, and the variable is still unset (presence only)
docker logs aria-api --since 15m 2>&1 | grep -q "Telegram webhook NOT mounted" && echo not-mounted
# EXPECTED: not-mounted
docker exec aria-api sh -c 'test -n "$TELEGRAM_WEBHOOK_SECRET" && echo set || echo empty'
# EXPECTED: empty
# 5. Live, read-only: still no Telegram session
docker exec -e PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=20000" aria-db psql -U admin -d aria_warehouse -P pager=off -At -c "SELECT count(*) FROM aria_engine.chat_sessions WHERE title LIKE 'Telegram —%'"
# EXPECTED: 0
# No request is sent to the API to "test" the refusal: command 1 covers it.
```

## Rollback
Reverse fixes 6 to 1 (AFTER back to BEFORE, `+` lines back to `-` lines), delete `tests/unit/test_telegram_webhook_secret.py`, then `docker restart aria-api` under the same timing rule. Rolling back reopens the unauthenticated webhook for as long as the secret is empty; if a rollback is needed for another reason, keep fix 5.

## Prompt for Agent
You are closing an unauthenticated route in the Aria repo at `~/aria`. The checkout is live production: source is bind-mounted into the containers, so every file you save must stay importable. Do not send any request to the API, the dashboard or Telegram. Do not read or print `.env`, `stacks/brain/.env` or anything under `stacks/brain/secrets/`. Do not commit.
**Read first:** `src/api/routers/telegram.py` (whole file, 238 lines); `src/api/main.py` lines 595-600, 632-641 and 670-680; `src/api/auth.py` lines 58-83; `stacks/brain/.env.example` lines 201-210; `tests/unit/test_artifacts_api.py` lines 1-35 (test pattern); `tests/test_telegram.py`.
**Steps**
1. Apply fixes 1 to 6. Every BEFORE block and every `-` line occurs exactly once in its file, except in `tests/test_telegram.py`, where the same `-` line stands at 13 and 31 and the context line tells them apart. If one does not match byte for byte, stop and report.
2. After each save: `.venv/bin/python -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" <file>`.
3. Write `tests/unit/test_telegram_webhook_secret.py` with the nine tests and 21 cases of fix 7. Every outbound call must be mocked; a test that can reach the network is a defect.
4. Run Verification 1 to 3 and compare with EXPECTED.
5. Report. Do not restart anything.
**Constraints that apply:** 1 (API layer only), 2 (no secret value read or written; `.env.example` comment only), 4 (host venv tests, explicit paths; never `pytest tests/`).
**Deploy rule (owner):** `docker restart aria-api`, never `docker compose up -d`; not while `SELECT count(*) FROM aria_engine.cron_jobs WHERE last_status = 'running'` is above 0; not between 17:30 and 19:00 UTC. Batch it with S-151 and S-152 if they are ready. Then run Verification 4 and 5.
