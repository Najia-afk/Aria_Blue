# Review 4 — Privacy and multi-user segmentation (2026-12-18)

1. Aria has no user concept and no privacy switch: every chat message is copied into at least six stores, none of which can be turned off per session or per message.
2. The dashboard on port 5050 needs no credential, adds the API key and the operator key for the caller, and prints the API key in its HTML. Anyone who reaches it can read every memory and act as the operator.
3. "Delete session" removes two tables only. The copies in `session_messages`, `sentiment_events`, `semantic_memories`, the archive tables, files and backups stay. Nothing can delete an archived conversation.
4. Text leaves the machine twice: to the OpenRouter free router on every turn (with recalled memories), and to a public GitHub repository that holds 19 tracked `aria_memories/` files, the owner profile and 769 souvenir files.
5. The isolated `publisher` holds no memory tools, but the engine still puts working memory into every one of its prompts and does not exclude it from memory recall.
6. Recommended direction: close the dashboard first, then add provenance and sensitivity to memories (serves both of Najia's questions), then a private session and a "forget" action; for other people, a restricted guest agent rather than a second Aria.

**Handling of this file.** It sits in `aria_souvenirs/`, which is published with the repository and embedded into Aria's semantic memory (`aria_engine/memory_file_ingest.py:43`, `:107-110`). It contains no personal content and no secret value, but it describes open weaknesses. Decide whether to commit it before risk 1 is closed.

**Method and limits.** Read-only. Code citations are to the working tree at `9674b01` (2026-12-14) and were opened. Database figures come from read-only `SELECT`s; pattern counts are regex matches, not confirmed personal data. Archive tables were sampled over the last 3 to 4 days only. Unauthenticated access was tested with `GET` on `http://localhost:5050` only, recording status and size, never content. Two of those `GET`s had side effects that were not intended: `/api/memories/search` (one call, limit 1) raised the access counter and timestamp of one semantic memory row (`src/api/routers/memories.py:494-506`), and `/api/telegram/webhook-info` made one outbound status call to Telegram (`src/api/routers/telegram.py:215-225`). No model call was made. Container environment was checked for presence of variables only, never values. Not verified: write actions through the dashboard (no `POST` was sent; those claims rest on code), reachability from a second device, the OpenRouter account settings, and whether the one key-like string found is a real key.

## Where a message goes today

One message typed in the dashboard chat (WebSocket path; the REST path is equivalent).

| # | Destination | What is stored | Code | Can it be switched off today |
|---|---|---|---|---|
| 1 | `aria_engine.chat_messages`, user row | Full text | `aria_engine/streaming.py:613-626`; REST `aria_engine/chat_engine.py:397-404` | No |
| 2 | `chat_messages`, assistant and tool rows | Answer, thinking, tool calls and tool results | `aria_engine/streaming.py:1039-1053`, `:1228-1240`, `:1386-1402` | No |
| 3 | `chat_sessions.title` | First 80 characters of the first message | `aria_engine/streaming.py:1426-1432`; `aria_engine/chat_engine.py:908-910`, `:1261-1272` | Only by passing a title when the session is created (`src/api/routers/engine_chat.py:47`, `:220`) |
| 4 | Recall query | The message is embedded locally and used to search all memories; up to 5 memories (500 chars each) and 5 archived excerpts (400 chars each) are added to the prompt | `aria_engine/memory_cache.py:396-441`, `:493-499`, `:502-548`; `aria_engine/streaming.py:1657-1669` | No |
| 5 | Model provider (leaves the machine) | System prompt, recalled memories, archive excerpts, the recent history from the database and the new message | `aria_engine/llm_gateway.py:470-489`; default model `aria_models/models.yaml:137-159` | Per session, by choosing a local model (`src/api/routers/engine_chat.py:45`; `aria_models/models.yaml:65-81`); no rule enforces it |
| 6 | In-process caches | Embedding keyed by SHA-256 of the text; recalled memory contents | `aria_engine/memory_cache.py:34`, `:151-160`, `:195-210` | No; expires by TTL, lost on restart |
| 7 | `aria_data.session_messages` | Second full copy of the text, within about 60 s | `src/api/sentiment_autoscorer.py:32`, `:277-283`, `:311-326` | No; the scorer has global settings only (`:42-43`) |
| 8 | `aria_data.sentiment_events` | Scores plus the first 100 characters of the message | `src/api/sentiment_autoscorer.py:414`, `:424-441`, `:568` | No |
| 9 | `chat_sessions_archive`, `chat_messages_archive` | The whole session with embeddings, moved after 12 to 24 h without activity; never deleted | `aria_engine/session_manager.py:659-835`; `aria_mind/cron_jobs.yaml:13`, `:327-330` | No |
| 10 | `semantic_memories`, category `archived_session` | Title, up to 5 user excerpts and 3 assistant excerpts of 300 chars, embedded | `src/api/routers/analysis.py:69-111`, `:604-614`, `:686-705`; run every 3 h (`aria_mind/cron_jobs.yaml:382-386`, `aria_mind/heartbeat.py:691`) | No; only cron, swarm and subagent sessions are excluded (`analysis.py:610`) |
| 11 | `semantic_memories` from thoughts, activities, summaries | Whatever Aria wrote down during or after the turn; the summary prompt itself goes to the provider | `src/api/routers/analysis.py:433-600`; `src/api/routers/memories.py:547-676` | No |
| 12 | `thoughts`, `working_memory`, `activity_log`, knowledge graph, goals | Rows Aria creates with her tools | `src/api/routers/thoughts.py:43`, `working_memory.py:145`, `activities.py:895`, `knowledge.py:359` | Not by the user; it depends on Aria's tool use |
| 13 | `security_events` | 300-character preview when an injection pattern matches | `aria_engine/session_protection.py:478-530` (`:510`, `:523`) | No |
| 14 | Files under `aria_memories/` | Consolidation and tier files; a session export only on request | `aria_mind/memory.py:647-701`, `:804-844`; `aria_engine/export.py:132-138`, `:280-286` | Export is opt-in |
| 15 | Container logs | Chat path logs ids and counts, not text (`aria_engine/streaming.py:603`; `aria_engine/memory_cache.py:482-485`). The Telegram path logs the first 80 characters (`src/api/routers/telegram.py:143`) | as cited | No |
| 16 | Nightly backup | Every schema plus `aria_memories.tar.gz`, not encrypted; 7 days on the Mac, never pruned on the NAS | `scripts/aria_backup.sh:74-164`, `:336-352`; `DEPLOYMENT.md:672-673` | No |
| 17 | `model_usage`, `skill_invocations` | Counters, model names, durations; no text columns | table definitions | n/a |

Existing flags: none. A search for ephemeral, incognito, private, no_store and off-the-record found only the delegation level called "ephemeral" (`src/api/db/models.py:1109`). `aria_engine/session_isolation.py:31-56` separates sessions by `agent_id`, not by person. `aria_engine/session_protection.py` is rate limiting and injection checks. No live session carries a privacy key in `metadata` (0 of 82).

## What can be reached without credentials

Evidence: `docker ps` shows `aria-web` on `0.0.0.0:5050`, `aria-api` on `0.0.0.0:8000` and Traefik on `0.0.0.0:80`, `:443`, `:8081` (`stacks/brain/docker-compose.yml:201-204`, `:465-466`, `:578-579`). The macOS firewall is on, with Docker allowed to accept incoming connections. Reachability from another device was not probed.

How the dashboard authenticates for the caller:
- The Flask proxy forwards `/api/*` and adds `X-API-Key` when the client sent none (`src/web/app.py:88-108`). The route is exempt from CSRF (`:142`).
- For any non-GET request to `goals*` or `proposals*` it adds `X-Operator-Key` with the admin key (`src/web/app.py:101-103`). The API treats that header as proof of the operator (`src/api/auth.py:88-98`).
- Every page contains the API key as a JavaScript constant (`src/web/app.py:54-65`; `src/web/templates/base.html:542`; `src/web/templates/engine_chat.html:2494`, `:2553`). Verified: the constant is present and non-empty in the HTML of `/` and `/chat/` fetched without credentials.
- Traefik on 80 and 443 routes `/api` straight to the API and injects the API key for every client (`stacks/brain/traefik-dynamic.template.yaml:46-55`, `:140-150`, `:210-213`).

Verified by unauthenticated `GET` on localhost:5050 (HTTP 200): key-value memories, semantic memories, semantic search, working memory and its context, thoughts, the session lists (live and archived), proposals, goals, knowledge graph, activities, social posts, security events, model usage, cron jobs, roundtables, the memory timeline, the listing of all files under `aria_memories/` (1.2 MB of JSON), `aria_mind/USER.md` through `/api/soul/USER.md` (`src/api/routers/admin.py:105-121`), the source tree, GraphQL and the OpenAPI document.

From code, not exercised:
- Chat as the operator: create a session and send messages (`src/api/routers/engine_chat.py:183`, `:371`); this runs Aria's tools and spends model quota. With the key from the HTML, also directly on port 8000 and over the WebSocket (`engine_chat.py:488-512`).
- Approve, reject or delete proposals and resume goals on hold (`src/api/routers/proposals.py:30-35`, `:93-131`; `src/api/routers/goals.py:456-471`).
- Delete sessions, memories, thoughts, working memory and artifacts (the proxy forwards `DELETE`).

Refused: `/api/table-stats` (403) and `/api/admin/files/memories` (401). Service control needs a separate token and is disabled in the running container (`src/api/routers/admin.py:66-73`).

Telegram: the router is mounted without the API key (`src/api/main.py:675-677`). The webhook secret is checked only when configured (`src/api/routers/telegram.py:175-177`) and it is empty in the running container. The allowed-user check reads the sender id from the request body (`:137-141`). A caller who knows the owner's numeric Telegram id can therefore submit a message that runs as agent `aria` with tools (`:94`, `:114`).

The October attempt. Commit `5ea4cb4` added a login page using the admin key as password, an 8-hour signed session cookie, CSRF on login, a `before_request` gate on every route, Traefik `forwardAuth` on the WebSocket and Traefik dashboard routes, and moved `/api` behind the portal instead of injecting the key. It was reverted ten minutes later by `284a59f`. The recorded reason is "removed at the user's request" (`docs/PRODUCTION_REVIEW_2026-10-18.md:881-883`); the same review had listed this exposure as its first finding (`:58-63`). Possible sources of friction, all HYPOTHESIS:
- The password was the long admin key, to be pasted on each device.
- The session cookie is `Secure` in production (`src/web/app.py:27-30`), so a login over plain `http://host:5050` cannot hold.
- All `/api` traffic would have passed through the Flask proxy, which buffers and stops at 30 s (`src/web/app.py:110-117`).
- Scripts that call port 5050 without a key (`scripts/health_check.sh`, `scripts/first-run.sh`, `scripts/apply_patch.sh`) would have received 401.

## Part A — Not storing personal things

### What is stored now

Pattern counts (rows with at least one match). Version numbers match the IP pattern and tool output matches the e-mail pattern, so these are upper bounds.

| Store | Rows | E-mail-like | Phone-like | IPv4 (private) | Key-like | Street-like | Host path |
|---|---|---|---|---|---|---|---|
| `semantic_memories.content` | 37,521 | 2 | 0 | 18 (12) | 0 | 1 | 23 |
| `session_messages.content` | 50,220 | 96 (57 in user rows) | 2 | 117 (9) | 1 | 2 | 17 |
| `chat_messages` (live) | 1,599 | 47 (all in tool rows) | 0 | 15 (0) | 0 | 0 | 6 |
| `chat_messages_archive`, last 3 days | 5,908 | 96 | not counted | not counted | 0 | not counted | 15 |
| `sentiment_events.metadata` | 50,220 | 3 | 0 | 7 (7) | 0 | 4 | 8 |
| `thoughts` | 5,227 | 0 | 0 | 0 | 0 | 0 | 6 |
| `activity_log.details` | 18,226 | 0 | 0 | 4 (0) | 0 | 0 | 0 |
| `security_events` | 13 | 0 | 0 | 3 (3) | 0 | 0 | 0 |
| `memories`, `working_memory`, `goals`, `knowledge_entities`, `social_posts`, `improvement_proposals` | 241 / 346 / 901 / 184 / 524 / 50 | 0 | 0 | 0 | 0 | 0 | 1 (in `memories`) |
| Files on disk under `aria_memories/` (10,062 text files) | — | 1 | 0 | 1 | 0 | 0 | 3 |
| Tracked `aria_souvenirs/` (769 files) | — | 0 | 0 | 14 | 0 | 1 | 32 |

Other facts:
- The key-like match is one assistant row of 2026-03-08 in `session_messages` (id prefix `fb7d2fa8`) with an `sk-`-style string. The same text contains placeholder words, so it may be an example. Value not read.
- Every sentiment row carries a text snippet (50,223 of 50,223).
- `semantic_memories` by origin: 13,475 from activities, about 14,700 from thoughts, 3,927 from archived sessions, 2,032 from consolidation, 2,035 from pattern detection, at least 570 from souvenir files. 3,927 rows carry a session reference, 31,072 an `origin` value, 0 any sensitivity or visibility value.
- Archive: 9,489 sessions, of which 8,727 cron, 489 scoped, 182 interactive, 74 chat. Oldest archived message is dated 2025-10-24.
- People: 8 `person` entities in the knowledge graph, 4 named as a public handle.
- `aria_mind/USER.md` is not sent in every prompt: the default file list excludes it (`aria_engine/prompts.py:124-133`) and no agent lists it in its `mind_files` (table `aria_engine.agent_state`). It holds nine fields (name, pronouns, timezone, languages, style, stack, projects, workstation, primary channel). It is readable through the API without the admin key and is in the public repository, as is `stacks/brain/identity_seed.default/identity_najia_v1.md`.

### Controls that exist

| Control | What it does | What it leaves behind |
|---|---|---|
| `DELETE /engine/sessions/{id}` (`src/api/routers/engine_sessions.py:376-385`) | Deletes the session and its messages (`aria_engine/session_manager.py:401-432`; cascade at `src/api/db/models.py:905`) | The copy in `session_messages` (linked by a string id only, `sentiment_autoscorer.py:312-313`), its `sentiment_events`, any semantic rows, security previews, exports, caches, backups |
| `DELETE /engine/chat/sessions/{id}` (`src/api/routers/engine_chat.py:419-433`) | Marks the session ended. It deletes nothing | Everything |
| Archive and cleanup (`engine_sessions.py:351-372`, `:499-513`) | Moves rows to the archive tables | No route or function deletes archive rows (no `delete(...)` on the archive models anywhere in `src`, `aria_engine`, `aria_skills`) |
| Single message delete (`aria_engine/session_manager.py:621-642`) | Exists as a method | No route exposes it |
| `DELETE /memories/{key}` (`src/api/routers/memories.py:869-873`) | Key-value memory only | No delete route exists for semantic memories; the only deletes there are for sentiment references (`src/api/routers/sentiment.py:1274`, `:1547`) |
| Row deletes for thoughts, activities, working memory, social posts, security events, goals | One row | The embedded copy made by the seeder (`src/api/routers/analysis.py:501`, `:589`) |
| Export (`src/api/routers/engine_chat.py:436-482`) | One session as JSONL or Markdown | No export of everything held about a person |
| Retention | Working memory has a TTL and a cleanup (`src/api/routers/working_memory.py:457-491`); empty sessions are purged (`engine_sessions.py:329-347`); local backups expire after 7 days | No other store expires. NAS copies are never pruned |
| Redaction | `aria_skills/outbound_guard.py:5-35` blocks credentials, private addresses and host paths, called by the `moltbook` and `x` skills only (`aria_skills/moltbook/__init__.py:18`, `aria_skills/x/__init__.py:24`) | Nothing is redacted before storage or embedding; chat and memory routes are exempt from body scanning (`src/api/security_middleware.py:99-117`) |

### What is missing for a credible "forget this"

1. A link from derived rows back to their source. Only `archived_session` rows carry `original_session_id`; thoughts, activities, working memory, consolidation and lessons written because of a conversation carry none.
2. One operation that removes a conversation from the live tables, the archive, `session_messages`, `sentiment_events`, semantic rows, security previews, export files and caches.
3. Any way to delete from the archive tables.
4. A statement about backups: a deleted row is still in up to 7 local dumps and in every NAS dump since backups began.
5. A statement about the provider: text already sent cannot be recalled.

### Options

**a. Private (incognito) session**
- How: a `privacy_mode` column on `chat_sessions` (`normal`, `private`, `private_local`), set at creation (the request already takes `metadata`, `src/api/routers/engine_chat.py:52`) and shown as a toggle and a banner in the chat page.
- Hooks: skip the auto-title (`streaming.py:1426`, `chat_engine.py:909`); exclude the session in the sentiment sync (`sentiment_autoscorer.py:277-283`) and in the memory seeder (`analysis.py:608-611`); hard-delete instead of archiving (`session_manager.py:659`, `:886`, `:1023`); store no security preview (`session_protection.py:510`); offer no memory-writing tools in that session.
- "Nothing persisted" needs care: the engine rebuilds context from the database each turn (`streaming.py:1674-1679`), so messages must exist while the session is live. Either accept rows that are hard-deleted at the end, or keep them in a table left out of the dumps (`scripts/aria_backup.sh:74-148`); otherwise a session open at 03:15 is in that night's backup.
- `private_local`: force a local model and disable fallback (`aria_engine/llm_gateway.py:470-476`). A local chat model is already declared (`aria_models/models.yaml:65-81`, 4B parameters) and an `aria-local` agent exists. This conflicts with the decision to use local models only for embeddings and sentiment, and a 4B model gives weaker answers and unreliable tool calls.
- Protects against: later recall, later viewing, the public writer, backups (if excluded), and the provider (only in `private_local`).
- Does not protect against: the provider in `private` mode, someone reading the live session while risk 1 is open, process memory.
- Cost: medium, about ten touch points. Usefulness: Aria will not remember the conversation, which is the purpose.

**b. "Off the record" marker and retroactive forget**
- Marker: a flag on the message row. The message stays in live context, is skipped by the sentiment sync and the seeder, and is deleted instead of archived.
- Forget: one API operation (`POST /engine/sessions/{id}/forget`, last N messages or the whole session) that removes, in one transaction: live and archived messages; `session_messages` rows through the stored `engine_msg_id` (`sentiment_autoscorer.py:321`), which cascades to `sentiment_events` (`models.py:563`); semantic rows with that `original_session_id` (`analysis.py:694`); the title; security events for the session; export files (`export.py:134`). Then invalidate the caches (`memory_cache.py:228-241`) and write a tombstone without content.
- Protects against: future recall and viewing. Does not reach rows without provenance (gap 1), the provider, or existing backups.
- Backups: keep the tombstone list outside the dump and re-apply it after any restore; real removal from old dumps needs a retention window or encrypted backups whose keys expire.
- Cost: medium. Depends on provenance (option c).

**c. Sensitivity classes**
- Columns `sensitivity` (`public`, `internal`, `personal`, `secret`), `origin_session_id` and `origin_channel` on `semantic_memories`, `memories`, `working_memory`, `thoughts` and knowledge entities, and a default on `chat_sessions` that writes inherit.
- Proposed rules: `secret` is refused at write. `personal` is recalled only into the owner's interactive sessions, and into third-party prompts only if Najia accepts that. `internal` serves cron and delegated work. `public` is the only class the public writer and publisher receive, and the only class allowed in souvenirs and git.
- Enforcement in one API-layer function used by every read path: recall (`memory_cache.py:433-441`), archive recall (`:519-535`), search and list (`memories.py:363-388`, `:460-490`), working-memory context (`working_memory.py:73`), and the scheduler's injection (`aria_engine/scheduler.py:703-738`), which must say which agent is asking.
- Backfill: rows from interactive sessions and `origin = user` become `personal`; the rest `internal`. A summary inherits the strictest class of its inputs.
- Protects against: personal content reaching public text or routine prompts. Does not protect against wrong classification or against what was already sent.
- Cost: medium to large (all read paths); the migration is small (`ADD COLUMN ... DEFAULT` does not rewrite the table).

**d. Write-time redaction and detection**
- A regex pass, reusing and extending `outbound_guard` (credentials, private addresses, host paths, plus e-mail, phone, IBAN, card numbers), at three points: before embedding (`memories.py:396-432` and the seeders), before the sentiment snippet (`sentiment_autoscorer.py:414`), before logging (`telegram.py:143`). Replace with typed placeholders.
- Realistic reach: regex finds structured identifiers reliably. It does not find names, relationships, health or location written in prose. The small local models (0.5B and 4B) are not consistent enough to redact silently; use them at most to raise a row's sensitivity.
- Keep the transcript itself intact; redact derivatives.
- Cost: small for regex, medium with a model. Low effect on usefulness.

**e. Retention windows**
- Suggested starting values: cron sessions in the archive 30 days (they are 92% of archived sessions); interactive archive 12 months or keep; `session_messages` and `sentiment_events` 90 days with daily aggregates kept; semantic rows follow their source; security events 180 days; counters 12 months.
- How: one maintenance endpoint with ORM deletes and a dry-run default, like `engine_sessions.py:351-372`, called by the existing `session_cleanup` job.
- Backups: today expiry would not be real, because NAS copies are never pruned (`DEPLOYMENT.md:673`) and are not encrypted. A NAS window (for example 30 daily and 12 monthly) is needed, and the restore runbook must re-run retention and tombstones after a restore.
- Side effect: less load on a 512 MiB database that holds an 830 MB archive table.
- Cost: small to medium.

### Recommendation

Minimal first step, in order:
1. Close the dashboard (risk 1). No privacy control means anything while every store is readable without a credential.
2. Add provenance and sensitivity columns, with the backfill above.
3. Private session in the hard-delete form, without the local-only variant.
4. Forget-session operation covering the archive.
5. A NAS retention window.

Fuller target: classes enforced on every read path, `private_local`, the retention engine, regex redaction on derivatives, encrypted backups with tombstone replay.

## Part B — Several users

### Framing

| Case | Who | What it needs | Distance from today |
|---|---|---|---|
| (i) Household or trusted friends | A few people who each chat with Aria | A login per person; private memory per person plus a shared part; limits on tools; per-person quota | Nothing exists: no login, no owner on any row |
| (ii) Public correspondents | Moltbook, X and Telegram readers | Their text is data, never instruction; no access to private memory; a minimal record per handle; a way to be forgotten | Partly built: isolated publisher, digests passed as data, readers stored as knowledge-graph persons |
| (iii) Multi-tenant hosting | Strangers as customers | Full isolation, quotas, billing, legal duties | Far; not suggested by the request |

The architecture is a single-owner system with case (ii) half done. It is closest to (ii) and has nothing for (i).

How a person is identified today:

| Channel | Identity | Where their text goes |
|---|---|---|
| Dashboard | None; whoever reaches it is the operator | All stores in the table above |
| API | One shared key. `security_events.user_id` is filled with the agent id (`aria_engine/session_protection.py:525`) | — |
| Telegram | One allowed numeric id from the environment (`src/api/routers/telegram.py:137-141`); a chat-id to session map in a file (`:31-33`, not present today); the session title contains the username (`:89`) | A normal `aria` session with tools, then all stores |
| Moltbook | `<author>@moltbook` as a `person` entity written by the daily brief (`aria_mind/cron_jobs.yaml:129-134`) | Digest in `social_posts` with platform `moltbook_feedback` (`:163-169`), then activities and embeddings |
| X | Author id inside the `x_feedback` digest (`aria_mind/cron_jobs.yaml:188`) | Same |
| RPG | Characters in YAML under `aria_memories/rpg/` and graph entities; sessions are found by title match (`src/api/routers/rpg.py:247-250`) | Ordinary interactive sessions; transcript by session id (`:272-282`) |

### What would leak if `user_id` were added to sessions only

| # | Path | Why it crosses users | Code |
|---|---|---|---|
| 1 | Semantic recall into every prompt | No owner filter; it excludes only sentiment references | `aria_engine/memory_cache.py:433-441` |
| 2 | Archive recall | `ILIKE` over all archived messages | `aria_engine/memory_cache.py:519-535` |
| 3 | Semantic result cache | Key is the hash of embedding, limit and threshold; another user asking the same text gets the cached rows | `aria_engine/memory_cache.py:195-210`; embedding key `:151-152`; graph key `:215-216` |
| 4 | Prompt assembler | Cache key is agent and two flags; goals in the prompt are the ten active goals of everyone; one global set of mind files and one `USER.md` | `aria_engine/prompts.py:117-121`, `:124-133`, `:296-305` |
| 5 | Working memory | Global list and context; pushed into every cron prompt | `src/api/routers/working_memory.py:47`, `:73`; `aria_engine/scheduler.py:703-738` |
| 6 | Key-value memories | Global list; keys are global, so users overwrite each other | `src/api/routers/memories.py:202-219`, `:242` |
| 7 | Memory pages | List, search, graph, timeline, projection and archive search have no owner | `src/api/routers/memories.py:363-388`, `:460-490`, `:685`, `:890`, `:1091`, `:1284`, `:1344` |
| 8 | Sentiment | Copies every engine message without an owner; history and score are global | `src/api/sentiment_autoscorer.py:277-283`, `:311-326`; `src/api/routers/sentiment.py:1010`, `:1118` |
| 9 | Memory seeder | Turns any archived non-cron session into shared memory | `src/api/routers/analysis.py:604-614`, `:686-705` |
| 10 | Thoughts, goals, proposals, knowledge graph | Global tables and lists | `src/api/routers/thoughts.py:22`; `goals.py:124`, `:185`; `proposals.py:61`; `knowledge.py:269`, `:314`, `:328` |
| 11 | Session access | Lists are global; a session is opened by id with no owner check; the WebSocket accepts any session id with the shared key; transcripts and exports by id | `src/api/routers/engine_chat.py:240-301`, `:304-368`, `:436-482`, `:488-519`; `engine_sessions.py:128`, `:243`; `rpg.py:272-282` |
| 12 | Session isolation helper | Scoped by agent, not by person | `aria_engine/session_isolation.py:31-56` |
| 13 | Files | Full listing and content of `aria_memories/`; artifacts; exports stored per agent; one `context.json` | `src/api/routers/admin.py:227-228`, `:252-253`; `artifacts.py:323`, `:376`; `aria_engine/export.py:134`; `aria_skills/working_memory/__init__.py:265`, `:319` |
| 14 | Souvenir ingest | Every Markdown file in `aria_souvenirs/` becomes shared memory and is published | `aria_engine/memory_file_ingest.py:43`, `:107-110`, `:316` |
| 15 | Cron | Jobs create sessions with an agent and no person | `aria_engine/scheduler.py:745-761` |
| 16 | Quota and rate limits | Windows are per session or agent; one free-tier quota for all | `src/api/db/models.py:1300`; `aria_models/models.yaml:161-163` |
| 17 | GraphQL | Same tables, same key | `src/api/main.py:700` |
| 18 | Backups and provider | One dump for everyone; one provider account for everyone's text | `scripts/aria_backup.sh:74-164`; `aria_models/models.yaml:158-159` |

### Options

**a. One Aria, scoped memory**
- Data: a `principals` table (owner, member, guest, external correspondent) and `owner_id` plus `scope` (`private`, `shared`, `public`) on every memory-bearing table: sessions and their archive, `session_messages`, `sentiment_events`, `semantic_memories`, `memories`, `working_memory`, `thoughts`, goals, knowledge entities and relations, `activity_log`, `social_posts`, proposals. `social_posts.visibility` exists (`src/api/db/models.py:164`) but all 524 rows hold `public`, internal briefs included, so it cannot be reused as is.
- Enforcement: one FastAPI dependency resolves the principal (dashboard login passed as a signed header, in the way `X-Operator-Key` is passed today, `src/web/app.py:101-103`; cron as a system principal; tools carry the session's principal through `api_client`). One ORM-level criterion adds the scope filter to every select on scoped models. Row-level security can be a second lock, but the application connects as `admin`, which bypasses it, so a separate database role is needed first.
- Caches keyed by principal and scope (`memory_cache.py:151`, `:195`, `:215`; `prompts.py:117`). Files under `aria_memories/principals/<id>/`.
- Rule for autonomous work: cron and goals read `shared` and Aria's own rows, never a member's `private`; public posts draw on `public` only.
- Migration: add columns with a default (no table rewrite), then set existing user-origin rows to owner-private and Aria's operational rows to shared.
- Authentication: a login per principal. Credentials for people do not fit "secrets only in `.env`" beyond a handful of keys; hashed credentials in the database would need Najia's agreement as an exception.
- Five layers: respected; `api_client` gains one header. Backups: one dump; per-person export or delete needs tooling by `owner_id`.
- Aria: one continuous person who knows several people. The risk is her own generalisation (lessons, consolidation) mixing people; summaries must inherit the strictest scope.
- Size: large. Every router, the engine, the caches and the UI.

**b. One Aria instance per user**
- A second Compose project with its own schemas or database in the same Postgres, its own `aria_memories` root, ports and keys; images are shared.
- Memory: the per-user containers use about 560 MiB today (API 404, web 83, brain 55, engine 22). The Docker VM has 1.97 GiB with about 1.13 GiB in use, so one more instance is the limit without enlarging the VM.
- Quota: the free tier is shared when the key is shared. The `aria` agent alone ran 240 cron sessions in four days; a second instance with its own schedule doubles that unless its cron is disabled.
- Maintenance: every migration, backup, upgrade and incident twice. Memory directories must move out of the shared repository.
- Five layers: unchanged, no code. Authentication: still needed per instance.
- Aria: several copies that diverge from the first day. This conflicts with one continuous identity.
- Size: small in code, medium in operations, and it grows with each person.

**c. Hybrid: owner keeps the full Aria, guests get a restricted agent**
- A `guest` agent declared `isolated` (`aria_engine/tool_registry.py:596-614`; model: the publisher, `aria_mind/AGENTS.md:172-199`) with at most a small guest-memory skill; no API client, goals, sandbox or browser.
- Per-guest memory: semantic rows with `owner_id` of the guest and scope private; recall filtered by owner.
- Required first, and needed today for the publisher: the engine must not push memory into isolated agents (`aria_engine/chat_engine.py:985-1002`, `aria_engine/streaming.py:1657-1669`, `aria_engine/scheduler.py:703-738`).
- Guest sessions get their own `session_type`, excluded from the seeder (`analysis.py:610`). What the owner's Aria learns from a guest arrives as a digest treated as data, the pattern already used for readers (`aria_mind/cron_jobs.yaml:130`).
- Authentication: a token or link per guest and a per-guest rate limit; the owner logs in to the dashboard.
- Five layers: respected. Backups: one dump; a guest is deleted by `owner_id`. Migration: only the default owner and scope on existing rows.
- Aria: one person; guests meet a limited side of her, with the same identity and soul files.
- Size: medium.

| Criterion | a. Scoped memory | b. Instance per user | c. Hybrid |
|---|---|---|---|
| Isolation | Depends on one filter being applied everywhere | Strongest | Strong for guests (no tools, own rows) |
| Extra RAM | None | About 560 MiB per person | None |
| Model quota | Shared; needs per-person limits | Shared and multiplied by cron | Shared; guest limits are simple |
| Code change | Large | Small | Medium |
| Migration | Backfill owner and scope on all tables | New empty instance | Backfill owner and scope on memory tables |
| Backup and restore | One dump, per-person tooling | One dump per instance | One dump, delete by owner |
| Aria's identity | One, knows several people | Several copies | One, with a restricted guest side |
| Authentication | Login per person | Login per instance | Owner login plus guest tokens |
| Fits case | (i) | (i), and (iii) at small scale | (ii) and light (i) |

### Recommendation and first slice

Direction: option c, built on the data model of option a. It keeps one Aria, costs no memory on a 2 GiB VM, reuses the isolation already written for the publisher, and can later grow into option a for one or two household members. Option b is reasonable only for one fully separate person and only with more memory.

First slice, useful even if multi-user never ships:
1. Dashboard login for the owner (also risk 1).
2. `owner_id` (default: the owner), `scope`, `sensitivity`, `origin_session_id` and `origin_channel` on `semantic_memories` and `chat_sessions`. This is the same change as Part A option c.
3. One recall filter that takes the requesting agent and session, with isolated agents receiving `public` rows only (also risk 4).
4. Cache keys that include that scope.

## Risks today

1. **P0 — Dashboard and Traefik give API and operator rights to anyone who reaches them, and hand out the API key.** VERIFIED for reading (more than 30 API paths returned 200 without credentials on localhost) and for the key in the HTML. Write actions (chat, proposal review, goal resume, deletes) follow from `src/web/app.py:88-108` and `src/api/auth.py:88-98` and were not exercised. Listening on all interfaces is VERIFIED; access from another device was not tested. Known since October (`docs/PRODUCTION_REVIEW_2026-10-18.md:58-63`).
2. **P1 — Personal and internal data in a public repository.** VERIFIED: the GitHub API answers 200 for the repository without authentication, and raw URLs return 200 for `aria_memories/memory/context.json`, `aria_mind/USER.md` and the owner identity seed. 19 files under `aria_memories/` are tracked despite `.gitignore:34-36`; `context.json` has fields for user id, goals, working memory, activities and user preferences and is modified locally, so the next commit publishes its current content. Of 769 tracked souvenir files, 14 contain private addresses, 32 host paths and 1 a street-like string. The X profile links to this repository.
3. **P1 — Prompts with recalled memory go to free third-party models without a data-policy setting.** VERIFIED: the default model is the OpenRouter free router (`aria_models/models.yaml:137-159`) and no request sets `provider.data_collection` or `zdr` (none in `aria_models/`, `aria_engine/llm_gateway.py`, `stacks/brain/litellm-config.yaml`). In 24 hours the API logged 154 memory injections and 211 archive injections. HYPOTHESIS: providers behind free models may retain or train on prompts; OpenRouter documents a separate account setting for free models and a per-request filter, and the account setting could not be read from the repository.
4. **P1 — The isolated publisher receives memory in its context.** VERIFIED: 9 of 9 publisher cron prompts in the last four days contain the working-memory block (`aria_engine/scheduler.py:703-738`). Recall into its prompts is not excluded in code (`aria_engine/chat_engine.py:985-1002`) but was not observed for the publisher specifically. Its tools are isolated; its input is not. The outbound guard checks credentials, addresses and paths only (`aria_skills/outbound_guard.py:5-35`).
5. **P1 — Telegram webhook accepts unsigned requests.** VERIFIED from code and from the empty secret in the container (`src/api/main.py:675-677`; `src/api/routers/telegram.py:137-141`, `:175-177`). Not exercised; it needs the owner's numeric id. It remains a side door after risk 1 is closed.
6. **P1 — No deletion path for a conversation.** VERIFIED (controls table above). Relevant because it is exactly what Najia asked for.
7. **P2 — Backups are not encrypted and NAS copies never expire.** VERIFIED (`scripts/aria_backup.sh:14`, `:74-164`, `:336-352`; `DEPLOYMENT.md:672-673`). 19 older dump and export files in the backup root have group and world read bits; the parent directory is owner-only, which limits this.
8. **P2 — Two extra copies of every message.** VERIFIED: `session_messages` (50,220 rows) and a 100-character snippet in every `sentiment_events` row.
9. **P2 — One key-like string in stored messages.** HYPOTHESIS that it is real (see Part A). The October review also recorded a credential in older logs that needed rotation (`docs/PRODUCTION_REVIEW_2026-10-18.md:884-887`); its status was not checked.
10. **P2 — Whatever is written in souvenirs is both published and recalled into prompts.** VERIFIED (`aria_engine/memory_file_ingest.py:107-110`, `:316`). This applies to this review.
11. **P3 — `social_posts.visibility` is `public` on all 524 rows**, including internal briefs and reader digests. VERIFIED. The column gives a false sense of control.
12. **P3 — API authentication runs in development mode** (`ARIA_ENV` unset): if a key variable were ever empty the API would accept everything (`src/api/auth.py:32`, `:64-67`). VERIFIED; keys are set today.
13. **P3 — Readers are recorded as persons with no retention rule** (8 entities). VERIFIED. Telegram message text is logged (`src/api/routers/telegram.py:143`).

## Proposed tickets

| # | Title | Problem | Proposed change | Files | Risk | Size | Depends on | Najia first |
|---|---|---|---|---|---|---|---|---|
| T1 | Owner login on dashboard and ingress | Anyone reaching 5050, 80 or 443 is the operator | Login gate; stop adding keys for anonymous callers; stop printing the key in pages; decide HTTP or HTTPS only | `src/web/app.py`, `src/web/templates/base.html`, `engine_chat.html`, `stacks/brain/traefik-dynamic.template.yaml` | High: can lock her out; was reverted once | M | — | Yes (D1) |
| T2 | Bind service ports to localhost or one interface | 5050, 8000, 80, 443, 8081 listen everywhere | Explicit host address in port mappings | `stacks/brain/docker-compose.yml`, `.env.example` | Medium: breaks access from her laptop if wrong | S | D1 | Yes |
| T3 | Require the Telegram webhook secret | Unsigned updates run as `aria` | Refuse when the secret is unset; disable the router while Telegram is unused | `src/api/routers/telegram.py`, `src/api/main.py` | Low | S | — | No |
| T4 | Remove user data from the public repository | 19 tracked memory files, owner profile, internal details in souvenirs | Untrack `aria_memories/` files; decide on `USER.md`, seeds and souvenirs; history rewrite is a separate decision | `.gitignore`, tracked files | Medium: history rewrite affects clones | S to M | — | Yes (D2) |
| T5 | Do not push memory into isolated agents | Publisher gets working memory and recall | Skip the working-memory block and both recalls for agents flagged isolated | `aria_engine/scheduler.py`, `chat_engine.py`, `streaming.py`, `memory_cache.py` | Low | S | — | No |
| T6 | Provenance and sensitivity on memories | Derived rows cannot be traced or classed | Columns, backfill, write-path defaults | `src/api/db/models.py`, migration, `routers/memories.py`, `analysis.py`, `sentiment_autoscorer.py` | Medium: migration on a 512 MiB database | M | — | Yes (D4) |
| T7 | One scope filter for all recall and search | Every reader sees every memory | API-layer filter by agent, session and class; scope in cache keys | `aria_engine/memory_cache.py`, `routers/memories.py`, `working_memory.py`, `aria_skills/api_client` | Medium: recall quality changes | M | T6 | No |
| T8 | Private session | No way to chat without storage | `privacy_mode`; skip title, sentiment, seeding, archive; hard delete; UI toggle | `engine_chat.py`, `streaming.py`, `chat_engine.py`, `session_manager.py`, `sentiment_autoscorer.py`, `analysis.py`, `engine_chat.html` | Medium | M | T1 | Yes (D5) |
| T9 | Forget a session or its last messages | Delete leaves copies; archive cannot be deleted | One transactional operation plus tombstone; cache invalidation | `engine_sessions.py`, `session_manager.py`, new service module, `export.py` | Medium: irreversible by design | M | T6 | Yes (D6) |
| T10 | Retention windows | Stores grow without limit | Policy and maintenance endpoint with dry run; hook into `session_cleanup` | `engine_sessions.py`, `session_manager.py`, `aria_mind/cron_jobs.yaml` | Medium: deletes data | M | D6 | Yes |
| T11 | Backup retention and encryption | NAS copies never expire, not encrypted | NAS window; encrypt dumps; restore runbook replays tombstones and retention | `scripts/aria_backup.sh`, `DEPLOYMENT.md` | High: a restore must still work | M | D6 | Yes |
| T12 | Provider data policy | No data-policy setting on free models | Set the per-request filter in the model catalogue and check the account setting; measure the effect on available free models | `aria_models/models.yaml`, `aria_engine/llm_gateway.py` | Medium: fewer free models may qualify | S | — | Yes (D3) |
| T13 | Redact derivatives | Snippets, embeddings and logs keep identifiers | Regex pass before embedding, snippet and log | `aria_skills/outbound_guard.py` (shared patterns), `sentiment_autoscorer.py`, `routers/memories.py`, `telegram.py` | Low | S | — | No |
| T14 | Guest agent | No safe way for another person to talk to Aria | Isolated `guest` agent, guest tokens, per-guest rows and limits | `aria_mind/AGENTS.md`, `tool_registry.py`, `engine_chat.py`, `src/web` | Medium | M | T1, T5, T6, T7 | Yes (D7) |
| T15 | Check and rotate | A key-like string in stored text; an older credential in logs | Najia inspects row `fb7d2fa8…`; rotate if real; confirm the October rotation | — | Low | S | — | Yes |
| T16 | Fix `social_posts.visibility` | All rows say `public` | Set by platform at write; backfill | `src/api/routers/social.py`, `activities.py` | Low | S | — | No |

## Decisions only Najia can make

| # | Question | Options | Recommended default |
|---|---|---|---|
| D1 | How do you reach the dashboard, and what login will you accept? | (a) localhost only plus an SSH tunnel or Tailscale; (b) a short passphrase with a long-lived cookie on HTTPS; (c) the October design | (b) on HTTPS only, with port 5050 bound to localhost. State what made you revert in October so it is not repeated |
| D2 | What may be public in the repository? | (a) code only; (b) code and curated souvenirs; (c) as today | (a) or (b); untrack `aria_memories/` now; decide separately on rewriting history |
| D3 | May personal memories be sent to free third-party models? | (a) yes; (b) only with a no-training filter; (c) never, local model for personal sessions | (b) now, (c) for private sessions later |
| D4 | Which classes, and what is "personal" for you? | Four classes as proposed, or fewer | Four classes; rows from your own chats start as personal |
| D5 | Private session: is "deleted at the end" enough, or must it never touch the database and backups? | (a) hard delete at end; (b) table excluded from backups; (c) local model as well | (a) first, (b) next |
| D6 | How long to keep each store, and what about existing NAS copies? | Windows per store; keep or prune old dumps | Values in option e; 30 daily and 12 monthly on the NAS; decide whether to prune what is there |
| D7 | Who else should talk to Aria, and how much may she remember about them? | Nobody; guests with a small memory; household members with full private memory | Guests with a small memory (option c) |
| D8 | Should Aria stay one person? | One Aria who knows several people; one copy per person | One Aria |
| D9 | May Aria keep records of public readers? | Handle and topic indefinitely; with a time limit; none | Handle and topic for 12 months, deleted on request |
| D10 | May credentials for other people be stored hashed in the database? | Yes as an exception to "secrets only in `.env`"; no, tokens in `.env` | Tokens in `.env` while there are fewer than five people |
