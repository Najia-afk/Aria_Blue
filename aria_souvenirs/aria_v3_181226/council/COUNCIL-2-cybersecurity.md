# Council round 1 — Cybersecurity seat (2026-12-18)

1. The first risk is larger than S-148 as titled. One shared API key is added for every caller of ports 5050, 80 and 443, is printed in every page, is written to the API log on each WebSocket connection, and can be read by Aria's own tools; her sandbox is on a network with the API. A login alone does not close this.
2. Of the eleven written tickets, S-152 needs changes before merge; S-146, S-151, S-158, S-166 and S-167 need conditions, S-144 and S-145 minor ones; S-143, S-150 and S-153 are sound. The files of S-153 and S-167 still carry the form from before D-0 (argument removed, cap applied at once) and must be rewritten to the board's form before a sub-agent executes them. No ticket weakens an existing gate. S-158 and S-167 carry model-written text into prompts and must label it.
3. Identity (S-220) has to be a value signed inside the API process, not a header that any holder of the shared key can set. Tickets, authorship and per-agent recall rest on it, and under D-0 it is what makes Aria's authority over her board real: a worker cannot borrow it.
4. Order: S-150, sandbox-to-API closure (C-1), S-151 and S-152, then S-148 with Traefik and key rotation in one recreate window, then scanning and S-149 before anything is pushed.
5. The execution method is acceptable with separate clones instead of worktrees that share one `.git`, a technical push block, and a syntax gate on the container's interpreter.
6. Secrets proposal: SUPPORT WITH CHANGES (file secrets, an encrypted source of truth, no vault container now). Owner decisions D-0 and D-11: every verdict here is a build condition or a rule for callers other than Aria; the hard stops kept are the December gates (section "Autonomy and capabilities").

Handling: this file describes open weaknesses at mechanism level. It sits under `aria_souvenirs/`, which is mounted into `aria-api` (`stacks/brain/docker-compose.yml:575`) and scanned by the souvenir ingest (`aria_engine/memory_file_ingest.py:43,45,108`). Do not commit it and keep `council/` out of the ingest until the P0 list is closed.
Method: read-only. No request was sent to any service. Container facts are names, counts and presence only. The board and the architecture file were changed at 08:01-08:02 local time during this review (rule 0, Track 12, 127 tickets); the table below follows that version. The eleven ticket files were last written between 06:05 and 07:01 and do not carry those changes. Short names: compose = `stacks/brain/docker-compose.yml`; tpl = `stacks/brain/traefik-dynamic.template.yaml`; web = `src/web/app.py`; reg = `aria_engine/tool_registry.py`; cli = `aria_skills/api_client/__init__.py`. `[n]` = source list at the end, read 2026-12-18.

## Threat model

Assets: A1 operator authority (admin key, operator header); A2 provider keys and spend (1,000 requests a day, X budget); A3 memory and conversations (database, `aria_memories`, backups); A4 the host (home directory, `.env`, SSH keys, NAS); A5 public channels and reputation (Moltbook, X); A6 the repository (code that runs at the next restart; public history).

| Boundary today | Members | What matters |
|---|---|---|
| Published on all interfaces, IPv4 and IPv6 (`docker ps`) | traefik 80, 443, 8081; aria-web 5050; aria-api 8000 (`compose:201-204,465-466,578-579`) | Default of the runtime [1]. Host: Ollama 11434, MLX 8080, host-stats 8888 also on all interfaces (`deploy/mac/com.aria.mlx-server.plist:20-23`, `deploy/mac/host-stats-server.py:136`) |
| `frontend` | traefik, aria-web, aria-api | Traefik and the web proxy add keys for the caller (`tpl:210-213`; `web:101-108`) |
| `backend` | aria-db, litellm, aria-browser, aria-engine, aria-brain, aria-api | The browser renders internet pages, has an empty token (presence check) and shares this network with the database and the proxy (`compose:21-23,34,42-43,258-259`) |
| `sandbox-net` (internal) | aria-sandbox, sandbox-egress, aria-api, aria-engine, aria-brain | Sandbox code reaches the API, the engine health port and the brain; `NO_PROXY` names them (`compose:674,692-696`). The API on this network is not stated as intended anywhere |
| `sandbox-egress` | sandbox-egress | Any public address on 80 and 443 (`stacks/sandbox/egress_proxy.py:52-68`) |
| `docker-api` (internal) | docker-socket-proxy, aria-api | `CONTAINERS=1, POST=1` (`compose:614-615`) for a feature that is off (`compose:529`) |
| `data` | aria-db, aria-api | Every service connects as the database owner (`compose:56,237,343,498`) |

| Actor | Open today | Closed since Sprint 11 | Opened by a ticket on the board |
|---|---|---|---|
| Device on the LAN or tailnet | A1, A2, A3, A5 through 5050 and 80/443 (keys added), key in pages (`src/web/templates/base.html:542`), WebSocket on 8000 with the key, Telegram webhook without secret, host model servers, quota exhaustion (GET is not rate limited, `src/api/security_middleware.py:245-248`), Traefik's own API without login (`tpl:30-35,122-127`) | TLS 1.2 refused | S-223, S-230 (more operator actions behind the same open door); S-240 (new admin route) |
| Text from the internet | Web page → `creator`, `aria`, `devops` (browser plus `api_client`; `aria`, `devops` also a sandbox with egress): read memory, write drafts, send data out. Scripts of a loaded page can call anything `backend` and the host answer: the skill checks the first URL only (`aria_skills/browser/__init__.py:46-86`). Reader text → publisher → link, profile and community fields (S-152) | Publisher holds no memory tools; `../` in ids (`cli:1291-1292`); artifact traversal; credential check on outbound text | S-158 (job output into every cron prompt), S-159 (souvenirs, including these reviews), S-214 (advisory text), S-226 and S-235 (ticket and digest text in prompts), S-280 (a note written under the influence of outside text persists) |
| Compromised dependency or image | `aria-api` holds 14 secret names, a writable workspace and token directory, and the socket proxy (by its README every write operation of the containers API [14]; not exercised). 28 references to scripts on four third-party hosts, no integrity attribute. No hashed locks. Proxy 1.81.12 with known advisories (review 7 F) | Six images by digest; sandbox off `backend` | S-210, S-212 (own images: need S-202); S-228 (a git binary in the API image) |
| The agent on a wrong belief | The shared key is readable by her tools: it is in page markup, the browser skill may open LAN pages and returns element content (`aria_skills/browser/__init__.py:36,441-511`), and `aria` and `devops` hold browser and sandbox (agent table, read today). With it the raw API has no consent gate, no capability map, no path guard. Also: arguments beyond the manifest (`reg:861`), consent queue in a memory key she can write (`reg:174-232`) | Consent from arguments; route escape; HEARTBEAT write; self-approval of proposals; sandbox to socket proxy, database, proxy | S-222 (checks the server runs), S-161 (memory on purpose), S-226 (starting other agents), S-228, and the new tools S-272, S-273, S-280: each safe under the conditions in "Autonomy and capabilities" |
| Future guest | No guest concept: whoever has the dashboard address is the operator | — | S-180, S-175 to S-178 |
| Person who clones the repository | Reads the network map, the key-adding ingress, default credentials (`compose:9,58,440`; `aria_skills/llm/__init__.py:119`), the owner profile, 19 tracked workspace paths. As an adopter: an API without authentication on all interfaces when keys are unset (`src/api/auth.py:32,64-67`) | No provider-shaped secret in the tree or in history (9 patterns, see S-149) | Committing today's folder |

## Ticket review

| ID | Verdict | One line |
|---|---|---|
| **Track 0** | | |
| S-143 | APPROVE | Done. The 24 egress-proxy tests now run only in the host suite: make that file part of every deploy gate |
| **Track 1** | | |
| S-144 | CONDITIONS | The marker may only refuse, never relax a check; ingress drops client `X-Aria-*` headers |
| S-145 | CONDITIONS | `set_config(..., true)` with a bound value or an `int()` cast; a statement timeout for the search |
| S-146 | CONDITIONS | Require HTTP 429 besides the text marker; clamp restored deadlines; operator clear. Not before S-147 |
| S-147 | CONDITIONS | An allowance she sees and spends (D-0): ledger written by the gateway only, not derived from rows the shared key can delete (`src/api/routers/model_usage.py:219`); reserves in an operator-controlled catalog |
| S-148 | CONDITIONS | P0. Requirements below; includes C-2, C-7, C-14 and the rotation C-5; her browser keeps reading her pages through an observer session |
| S-149 | CONDITIONS | Untrack in the live tree with `git rm --cached`; scanner gate C-4 before any push; history is a separate decision |
| S-150 | APPROVE | Fail closed, constant time, no text in logs. Deploy first |
| S-151 | CONDITIONS | Add the fifth channel (context compression); isolation flag writable by the operator only |
| S-152 | CHANGE | Refuse an unidentified sender; sign the agent header; link, community and profile text come from the writer's draft, like posts |
| S-216 | — | Sort order only |
| S-203 | APPROVE | Clears reachable advisories; removing GraphQL removes an unused surface |
| S-243 | CONDITIONS | Also delete the Traefik `/ollama` routers; bind address as a setting; verify by usage rows |
| S-181 | APPROVE | Higher priority from this seat: a writing GET is reachable by any page load. Before S-239 |
| **Track 2** | | |
| S-220 | CONDITIONS | P0 for the track. Signed by the engine, verified by the API; requirements below |
| S-221 | CONDITIONS | Not before S-220; actor fields set by the server; events append-only by database privilege |
| S-222 | CONDITIONS | The verification service is a closed list of read-only check kinds; her own mark on a criterion stays hers (D-0) |
| S-223 | CONDITIONS | Not before S-148 and S-193 with C-3: every ticket text is model-written |
| S-224 | CONDITIONS | Decisions and answers written only from the owner session; consent requests become server-written tickets |
| S-225 | CONDITIONS | No identity in tool arguments; arguments checked against the manifest once what she uses is declared (C-13); old tools stay until her usage moves (D-0) |
| S-226 | CONDITIONS | Executes only what the coordinator or the operator queued, for agents she can delegate to today, charged to her allowance |
| S-227 | APPROVE | Cost from gateway rows only |
| S-228 | CHANGE | git does not run inside `aria-api`; requirements below |
| S-229 | CONDITIONS | Retire only what her usage shows unused (D-0); while two paths exist the same server rules apply to both |
| S-230 | CONDITIONS | Same rendering rules as S-223; bulk actions need the same-origin check and an audit row each |
| S-231 | DEFER | A forge is one more web application to patch; not while memory and the dashboard are open issues |
| S-157 | — | Absorbed |
| S-168 | — | Absorbed |
| S-173 | — | Absorbed; see S-222 |
| S-174 | — | Absorbed; see S-224 |
| **Track 3** | | |
| S-153 | APPROVE | De-duplication is always on in the server; the flag stays accepted and answered (board). The ticket file still removes it: rewrite before execution. Dedup key gains the scope with S-175 |
| S-158 | CONDITIONS | The hand-off row puts job output into every cron prompt: render it as quoted data with its source |
| S-165 | — | Keep personal content out of the set if it is committed |
| S-154 | CONDITIONS | Operator-run, after a verified and restorable backup; audit file outside the repository |
| S-155 | APPROVE | Fewer actions on false beliefs; `superseded` set by the operator or a server rule only |
| S-156 | APPROVE | Log ids, not text; isolated agents stay at none |
| S-159 | CONDITIONS | SOUVENIR and INDEX files now; `reviews/`, `council/`, `sprint/` once their findings are closed (recalled text is sent to third-party models); see Autonomy |
| S-160 | APPROVE | Contract tests |
| S-161 | CONDITIONS | Provenance from the S-220 identity; retract marks, never deletes; a safety bound she can read, not a small quota |
| S-162 | — | |
| S-163 | — | |
| S-164 | APPROVE | No zero-vector fallback: fail visibly |
| **Track 4** | | |
| S-166 | CONDITIONS | Redact provider text before storage; usage rows not writable or deletable with the shared key |
| S-167 | CONDITIONS | Neutralise the notice marker inside tool content; label the delegate's answer as data; transcript on demand for her own sessions. The ticket file still caps at once: rewrite to the board's form |
| S-210 | CONDITIONS | Requirements below: virtual key in the API, UI off, own database role, prompts not stored, retries 0 |
| S-169 | — | Absorbed by S-271 |
| S-170 | — | Absorbed by S-271 |
| S-171 | — | |
| S-172 | — | |
| **Track 5** | | |
| S-202 | APPROVE | Hash-checking installs [12]. Precondition for S-210, S-212 and any rebuild: move up |
| S-212 | CONDITIONS | Requirements below; not on `backend`; the egress filter enforces the policy the skill already states, for redirects and page scripts too |
| S-213 | APPROVE | Input to the advisory watch; not writable by Aria |
| S-214 | CONDITIONS | Advisory text is untrusted; narrow token for the submit routes; no model reads free text |
| S-204 | APPROVE | Also delete unused profiles with default passwords (`compose:307,415`) and their routers |
| S-205 | APPROVE | Smaller dependency set |
| S-206 | CONDITIONS | Re-run the authentication tests of every router after the upgrade |
| S-207 | APPROVE | Additive steps only |
| S-208 | CONDITIONS | After S-202, rehearsed. One interpreter for tests and containers removes a deploy risk |
| S-209 | APPROVE | Security fixes, verified dump first. Use the window for separate database roles (C-12) |
| S-211 | APPROVE | Removes the brain's 6 set secrets and its database URL with its duplicate duties |
| S-215 | CONDITIONS | Re-test sandbox isolation, the browser allow-list and host reachability after the move [2] |
| S-217 | — | |
| **Track 6** | | |
| S-240 | CHANGE | No admin key on the host: a write-only token for one route with a fixed schema |
| S-241 | APPROVE | Replaces an unauthenticated in-process HTTP call by an ORM lookup |
| S-242 | APPROVE | One unauthenticated server fewer |
| S-244 | CONDITIONS | Alert text from templates and numbers; the mail password is a new secret for one container |
| S-245 | CONDITIONS | A planned exit must not cut a publishing step, and must show as an alert |
| S-246 | CONDITIONS | Add a credential filter (C-14) and move host logs out of `/tmp` (`com.aria.mlx-server.plist:43-46`) |
| S-247 | APPROVE | Use the same window for recreate-only security changes (ports, `ARIA_ENV`, C-12) |
| S-248 | APPROVE | They carry default passwords and unauthenticated routers |
| **Track 7** | | |
| S-175 | CONDITIONS | One filter below the routers plus a database role that row-level security applies to |
| S-176 | CONDITIONS | "Private" covers logs, the sentiment copy, security previews and backups; say what still goes to the provider |
| S-177 | CONDITIONS | Operator-only, audited, tombstones replayed after a restore; not credible before C-11 |
| S-178 | CONDITIONS | Dry-run default and a verified backup; NAS retention needs C-11 |
| S-179 | APPROVE | P1 from this seat: recalled memory leaves the machine on every turn |
| S-180 | DEFER | Until S-148, S-220, S-175 and S-147 are live |
| **Track 8** | | |
| S-182 | — | |
| S-183 | APPROVE | Shows the cooldown state that S-146 makes durable |
| S-184 | — | "Needs me" entries are model-written: escape |
| S-185 | — | |
| S-186 | — | |
| S-187 | CONDITIONS | Do not fix `/soul` by sending the admin key for more paths (`web:104-106`); remove the unused write route (`src/api/routers/admin.py:123-150`) |
| S-188 | CONDITIONS | Edit and forget are operator actions: owner session, same-origin check, audit row |
| S-189 | CONDITIONS | Same |
| S-190 | APPROVE | Provenance visible to the operator |
| S-191 | — | |
| S-192 | APPROVE | Less load available to an unauthenticated page loader |
| S-193 | CONDITIONS | Move up, before S-223: vendored scripts with integrity, one sanitiser configuration, C-3 |
| **Track 9** | | |
| S-232 | APPROVE | The path-containment code reads the one catalog |
| S-233 | CONDITIONS | Same roots and secret-name refusal as `read_source` (`src/api/routers/source.py:56-63,100-101`); regular expressions with a time bound |
| S-234 | APPROVE | |
| S-235 | CONDITIONS | Digests of reader text are data: capped, labelled, no markup |
| S-236 | APPROVE | Catalog ids only; spend stays under the gateway's daily cap; unknown values answered with the valid ones |
| S-237 | APPROVE | Nothing deleted |
| S-238 | — | A cost question. Under D-0 keep them reachable on demand; the four delete tools stay behind the consent gate |
| S-239 | DEFER | Last; requirements below |
| **Track 10** | | |
| S-194 | — | |
| S-195 | APPROVE | Removes the documented command that reaches the live API |
| S-196 | CONDITIONS | The sprint prompt carries the execution rules of this report |
| S-197 | — | |
| S-198 | CONDITIONS | Generated pages print no default of a secret variable and no internal address |
| S-199 | CONDITIONS | Recovery steps and host addresses stay out of the public tree |
| S-200 | — | |
| S-201 | CONDITIONS | Each mind-file edit checked for guardrail text; reverse patch kept |
| **Track 11** | | |
| S-250 | — | Repair or keep on demand (D-0); a repaired route gets the same authentication and identity rules |
| S-251 | APPROVE | Its check mode asserts the security settings of the proxy configuration |
| S-252 | — | |
| S-253 | APPROVE | No model rows editable through the API |
| S-254 | CONDITIONS | Move up: `ARIA_ENV` and one accessor are preconditions of C-8 and of the secrets migration |
| S-255 | CONDITIONS | Skills, isolation flag and prompt of an agent written only by the owner session or by sync |
| S-256 | APPROVE | With it, creating or editing jobs through the API becomes operator-only (C-6) |
| S-257 | — | |
| S-258 | CONDITIONS | The one router list states each router's authentication level; a test fails without one |
| S-259 | — | |
| S-260 | CONDITIONS | Escaped output; no new inline script |
| **Track 12** | | |
| S-270 | APPROVE | Add one line to the check: which December gate, if any, the ticket touches |
| S-271 | CONDITIONS | A pull returns schemas of tools her agent holds, from the registry; execution still decided by the capability map and the consent gate; the always-loaded core keeps the December gate rules |
| S-272 | CONDITIONS | Entries created with the coordinator identity; they start sessions, never a skill payload directly; not before S-220 and S-147 |
| S-273 | CONDITIONS | Snapshot = tracked files of the deployed commit, with the path refusals of `read_source`; tests run by the server in the sandbox, never in `aria-engine`; nothing applied automatically; needs S-202 |
| S-274 | CONDITIONS | An answer is written only from the owner session, so not before S-148; an answer is not consent |
| S-275 | CONDITIONS | Lessons derived from typed events; her note text quoted; an operator decision appears only from its event row |
| S-276 | CONDITIONS | She holds back and moves her own share; ledger and reserves are written by the gateway and the operator's catalog only |
| S-277 | APPROVE | Operator-authored, no secret or host detail; lowers the risk of acting on a stale belief |
| S-278 | — | Batch the question: it is paid from her allowance |
| S-279 | CONDITIONS | The list is an operator-controlled file; measures computed by the server; edits by the operator, recorded; not before S-148 |
| S-280 | CONDITIONS | Najia decides. Bounded, versioned with the writing session, leak check, grants no consent, not loaded for isolated agents |
| S-281 | CONDITIONS | Through the existing resolvers; the full result on demand for results of her own sessions, with the same labelling |

## The written tickets

- **S-143.** OK as applied. Residual: the egress-proxy tests are skipped in the container, so they run only when someone runs the host suite.
- **S-144.** No escalation found: the marker only refuses. No registered tool can set a header (0 of 46 manifests declare one; the client builds headers at `cli:70-78`). Two callers can: anyone behind the web proxy, which forwards client headers (`web:94-97`), and code that holds the shared key. Conditions: one comment and one guard test state that `X-Aria-Test` may only cause a refusal; the web proxy and Traefik drop client-supplied `X-Aria-*` headers (with S-148).
- **S-145.** `SET LOCAL hnsw.max_scan_tuples = {…}` is formatted from a module constant: safe as written. Rule 8 moves that value to configuration, and then it is SQL built from a setting. Conditions: `SELECT set_config('hnsw.max_scan_tuples', :n, true)` with a bound value [12] or `int()` at the point of use; a statement timeout in the same helper, because a filtered search may now visit the whole index and GET is not rate limited.
- **S-146.** Defects: (a) a quota error is recognised by substring only (`aria_engine/llm_gateway.py:289-293`, markers at `aria_models/models.yaml:162-163`). After this ticket one match blocks both free models for up to 25 hours and survives a restart, which was the only way to clear a wrong block. Provider error text can echo request content (HYPOTHESIS), and with S-210 the text is wrapped by the proxy. (b) `_quota_restore` loads any future `blocked_until` without the 25-hour bound the parser applies. (c) Nothing clears a row. Conditions: require status 429 or the SDK's rate-limit class in addition to a marker; clamp on restore; an operator-only clear and the state on the dashboard (S-183). A failed lookup costs one request: acceptable.
- **S-150.** OK as written. It also closes the one route that sandbox code or a page in the headless browser can use without a key. Note: `require_admin_key` is open if the admin key is ever empty while `ARIA_ENV` is unset (`src/api/auth.py:32,79-82`): C-8.
- **S-151.** "A failed lookup counts as isolated" is right. Defects: (a) a fifth channel is missing. Above the soft token limit the engine calls `memory_compression__compress_session` (`aria_engine/chat_engine.py:1371-1407`, `aria_engine/streaming.py:231-276`), which summarises the activity log of all agents (`src/api/routers/memories.py:553-561`) into the session. It triggers in long sessions; for the publisher that is the abnormal run with much reader text. (b) The flag is a database value that the shared key can rewrite (`src/api/routers/agents_crud.py:231-246`), as are `skills` and `system_prompt` (`src/api/routers/engine_agents.py:143-160`). (c) An agent without a row is "not isolated". Conditions: no compression call for isolated agents (cut instead); those three fields written by the operator or by sync only (C-6; agent definitions come from an operator-controlled file, and her tools do not reach these routes today, so nothing she can do is removed); a session that holds an `exclusive` skill and has no row counts as isolated.
- **S-152.** The rule is sound: the API decides and the stored text is sent. All three contract edits narrow what the publisher may do. Defects: (1) an unidentified sender passes. `publish_decision` refuses when author equals caller, so an empty caller is "another agent"; the caller is empty when a session has no agent (`aria_engine/chat_engine.py:422-424`) or a tool runs outside a turn (`aria_engine/scheduler.py:894-908`). (2) `X-Aria-Agent` is asserted, not proven: the web proxy forwards it (`web:94-97`), Traefik passes it, sandbox code can send it; a row forged as the writer's is published by the next run. (3) `moltbook__create_post` keeps `url` and `submolt` from the publisher (`aria_skills/moltbook/__init__.py:191-237`): a link chosen after reading strangers goes out with the writer's text. (4) `update_profile` and `create_submolt` send free text with no draft and no leak check (`:538-552`, `:613-628`); the ticket lists them as follow-ups. (5) The header value is stored unvalidated and shown on the social page. (6) Check and send are not atomic (low). Changes before merge: refuse an empty or unregistered caller; sign the header with a key held only in the API process memory and ignore unsigned values; compare `url` and `submolt` with the writer's draft, which carries them; `update_profile` and `create_submolt` take a writer's draft and the leak check like posts (2 calls ever, none successful, the last on 2026-02-17: nothing she uses is lost).
- **S-153.** OK. The security property is the server rule: de-duplication is always on. The ticket removes the switch from the manifest and the Python signature; arguments are checked against the signature (`reg:861`), so a later call with the old argument fails with a type error. Under D-0 the server instead accepts it and answers that de-duplication is always on and how many rows were already present; the board now says so, but the ticket file (written 06:44) still removes the argument and must be rewritten before a sub-agent executes its blocks.
- **S-158.** The purge follows TTL values any writer can set, which equals the right to overwrite: no new power. Defect: the hand-off, which never worked, starts to work. The first 400 characters of the answer of `work_cycle`, `social_post`, `browser_research` and four other jobs (`aria_engine/scheduler.py:810-812,834-852`) enter working memory at importance 0.7 and from there every cron prompt of every non-isolated agent (`:707-738`). `browser_research` reads the open web. Condition: render these rows as quoted data with their source. Isolated agents keep reporting through their digest rows, as designed in December.
- **S-166.** Defects: (a) `error_message` and `response_model` store provider-controlled text. A credential in a transport URL has reached logs here before (`docs/PRODUCTION_REVIEW_2026-10-18.md:849,884-887`), and providers are pluggable. (b) `POST /model-usage` and `DELETE /model-usage/{id}` are open to the shared key (`src/api/routers/model_usage.py:111,219`), and S-147 counts from this table. Conditions: one redaction function for both fields (the patterns of `aria_skills/outbound_guard.py:5-17`); the route never accepts the two new columns; delete becomes operator-only.
- **S-167.** It lowers the amount of raw untrusted text that reaches the orchestrator: a delegate's tool output no longer returns. Defects: (a) the notice sits inside untrusted content and teaches the model that such a bracketed line is an engine instruction; content can contain the same line. (b) `status: blocked` is read from the delegate's first word (low). Conditions: neutralise the marker string in the content before the real notice is inserted; describe the notice once in the system prompt; label `content` as the delegate's answer. Under D-11 she keeps a way to read a delegate's transcript on demand: safe when limited to sessions she started, capped and labelled. The board now says so and applies the cap only once range reads exist (S-281); the ticket file (written 06:50) still caps at once and must be rewritten before execution.

## Designs not yet written

**S-148 (owner login).** October: the record says "removed at the user's request" (`docs/PRODUCTION_REVIEW_2026-10-18.md:881-883`). The diff of `5ea4cb4` shows four likely causes (HYPOTHESIS): the password was the long admin key; the web image sets `FLASK_ENV=production` (`src/web/Dockerfile`), so the session cookie is `Secure` (`web:27-28`) and a browser does not keep it over `http://host:5050` [9]; `/ws` got a cookie-only check while the chat opens its socket on `/ws` or on port 8000 with the key in the URL (`src/web/templates/engine_chat.html:2551-2571`); all `/api` traffic moved behind a buffering proxy with a 30 s limit (`web:116`). The key stayed in the pages.
1. Secret: a passphrase of its own, never a key. Stored as a salted slow hash (`hashlib.scrypt` needs no new package) in a file outside the repository tree, written by a host script that Najia runs; agents do not edit `.env`. The web tier refuses to start when the verifier is missing or the session secret is the compose default (`compose:440`).
2. Session: random server-side id, revocable; cookie with the `__Host-` prefix, `Secure`, `HttpOnly`, `SameSite=Strict` [9]; idle and absolute lifetime.
3. Transport: HTTPS is the only path from another device; plain HTTP works on `localhost` only [9]. The certificate must be one her devices trust, or the rule will be worked around.
4. One origin for pages, `/api` and `/ws`; 5050 and 8000 bound to 127.0.0.1 or unpublished [1]. Binding does not replace the login: containers reach host ports through the runtime's host address, and a page in her own browser can call `localhost`.
5. No key in markup, URL, console or log (`src/web/templates/base.html:542-564`; `engine_chat.html:2494,2553,2586`). The socket is authenticated by the cookie plus an `Origin` check, or by a single-use ticket.
6. Remove `csrf.exempt(api_proxy)` (`web:142`): a same-origin check and a custom header on every non-GET; no writing GET. A body-less POST such as the cron trigger (`src/api/routers/engine_cron.py:338-341`) needs neither today.
7. The proxy adds no authority by path (`web:101-106`): operator authority comes from the owner session only.
8. Traefik: delete `api-auth-inject` and the unauthenticated `api@internal` routers [4]; check the web session for `/api` and `/ws`; drop client `X-Operator-Key`, `X-Aria-*`, `X-Forwarded-*`; remove the unused admin key from its environment (`compose:181`).
9. Host allow-list (`TRUSTED_HOSTS` [11]); login rate limit per source and global with back-off, never a permanent lock; every attempt recorded.
10. Recovery needs host access: a host script resets the verifier and revokes sessions. A compose-level off switch shows a banner and raises an alert.
11. Roll-out: shipped off; Najia sets the passphrase and tests each device; then ports close and keys rotate (C-5) in one window.
12. Nothing is taken from Aria (D-0): her browser tool reads her own pages today (364 `navigate` calls in 30 days). After the login it gets an observer session: GET on routes that do not write, no operator action in the rendered page.

**S-149.** To leave: the 8 content files among 19 tracked paths under `aria_memories/` (`memory/context.json` is rewritten at runtime), the owner profile and identity seed (decision), addresses and host paths in souvenirs (review 4), today's folder. History, by pattern counts today: 0 commits outside `tests/` touch a line shaped like an OpenRouter, `sk-`, GitHub, AWS, Telegram, Moltbook, Google or JWT secret or a private-key block; the only env-like files ever added are `.env.example` and `.env.template`; commits before `09f90ca` (2026-02-06) hold a short static default for the proxy master key in `stacks/brain/docker-compose.yml` and two old gateway files (type: default credential). A scanner run stays required (C-4). Untracking stops future commits only: past versions remain in the public history, in clones and forks; a rewrite changes every commit id cited in the souvenirs and recalls no copy. A merge of an untracking commit deletes unmodified working files and stops on modified ones: do it in the live tree.

**S-210.** `aria-api` keeps one proxy virtual key limited to the catalog's model names [5]: no master key, no provider key; the balance check that reads the provider key in `src/api` goes behind the proxy or is dropped. The master key stays in the proxy container; it is also the Admin UI password [7], so set `DISABLE_ADMIN_UI` [8] and delete the `/litellm-proxy` routers (`tpl:90-97`). Per-agent virtual keys add accounting, not isolation: the engine that would hold them is one process. One key with an agent and session tag is enough; budgets stay in Aria's gateway. Own image without the enterprise package; secret-manager integrations and audit logs are enterprise features [6][7]: do not design on them. `num_retries: 0` and no fallbacks in the proxy [8]. Logs: request and response content is not stored by default, error logs are [7]: keep prompt storage off, set `disable_error_logs`, set retention; the check mode of S-251 asserts it. Database: a role limited to schema `litellm` instead of the owner (`compose:237`); `STORE_MODEL_IN_DB` off (`compose:241`) or a salt key first [7]. A new provider key at cut-over. Hashed lock first: the compose file records a compromised release of this package (`compose:228-229`).

**S-220.** One API dependency resolves three kinds of principal. Agent turn: the engine mints a token per turn (agent, session, turn, expiry) signed with a key that exists only in the API process memory; the client sends it; the API verifies it. Engine and client run in that process, so the key reaches no tool, sandbox, page or file. A plain header is ignored. Operator: the owner session of S-148 passed by the web tier as a signed assertion. Service: one key per caller (scheduler, brain, web, host scripts, tests) with a route list; the shared key becomes read-only, then goes. Also: a session's agent is required and must exist (`src/api/routers/engine_chat.py:44`; an empty id means no capability filter, `aria_engine/chat_engine.py:422-424,694-699`); the identity reaches `execute` (`reg:743-748`); the result cache key includes session and tool (`reg:761-763`). No actor field is read from a body.

**S-221, S-222, S-225, S-226 (revised for D-0 and D-11).** Who may do what follows the S-220 identity and the role in the agent definition. The coordinator defines and revises criteria, orders, creates, splits, merges, assigns, parks and reopens her own tickets; each change is an appended event. A specialist acts only on a ticket whose lease belongs to its own run and cannot revise criteria; its `next` is a suggestion to her; the engine extends the lease, not a tool argument; a report from a reclaimed run or on another worker's ticket is refused and recorded. A criterion carries two marks: "met according to Aria", which she writes, and "verified by a check", which only the server writes. The verification service runs a closed list of check kinds in code with a parameter schema each: no shell, no test run on a model-chosen path, no URL (an in-process probe of listed read-only routes, without the admin key), no SQL text, a time-bounded regular expression, paths through the artifact resolver, bounded time and size. A missing check leaves the criterion unverified; it does not turn the ticket into a proposal. Kept as they are today: leaving a needs-operator block and deciding a proposal belong to the operator; delegation targets exclude isolated agents (`aria_skills/agent_manager/__init__.py:372,438-440`). Rejected register: an entry is created only by an operator decision; an exact re-submission is answered with that decision and its reason, a similar idea is accepted and flagged, one appeal goes to the operator. Events append-only by privilege, which needs a role other than the owner (`compose:498`). Ticket text in a prompt is capped and labelled.

**S-223 and S-193.** One sanitiser, DOMPurify 3.5.1 under Apache-2.0 [16], one shared configuration: no raw HTML, no `style`, links http and https only with `rel="noopener noreferrer"`. No new `innerHTML` with server data (355 assignments in 56 templates, no sanitiser today). Scripts vendored with a version file and `integrity` attributes [10]. A policy with nonces, `object-src 'none'`, `base-uri 'none'`, `frame-ancestors 'none'`, `form-action 'self'` [10], first in report-only mode.

**S-228.** Not inside `aria-api`: the nightly host job, or a keyless container with the workspace read-only and the git directory read-write. Git directory outside the workspace and outside every served path; the API refuses a path segment that starts with `.git`. Each call passes `--git-dir` and `--work-tree`, sets `GIT_CONFIG_GLOBAL=/dev/null`, `GIT_CONFIG_NOSYSTEM=1`, `core.hooksPath=/dev/null`, `core.fsmonitor=false`, uses an argument list and `--` before paths [13]. No remote, no credential helper, no submodule command. Author from the verified identity; trailer from a validated ticket id.

**S-212.** Chromium with its sandbox: non-root user and the seccomp profile that allows user namespaces, not `--no-sandbox`, not `SYS_ADMIN` [3]; `cap_drop: ALL`, read-only root with tmpfs, memory and pid limits. A token is required. New context per request, no downloads, no `file:` scheme, no debugging port. Its own internal network, inbound from `aria-api` only, outbound through a filtering proxy of the `egress_proxy.py` kind. The proxy enforces the policy the skill states today (public web and LAN pages allowed; Docker service names, loopback, link-local and Docker-internal addresses refused, `aria_skills/browser/__init__.py:46-56`), so what she can open stays the same (D-0). The gain is that redirects, sub-resources and requests made by page scripts obey it too: the skill's check sees the first URL only and resolves names in another container than the one that connects. One address needs a decision: under Docker Desktop the host itself is <private-address> (resolved in the container today), inside the allowed LAN range (`:36`), which reaches host-only services; keep the dashboard origin there, the rest on request through the ask-operator channel.

**S-214 and S-213.** The host script sends names and versions only, to fixed hosts, with TLS verified and a size cap. It holds a write-only token for its routes. Advisory fields are typed; links are built from the id; the summary is truncated, escaped on the page and never in a prompt. A failed run cannot read as "no advisories".

**S-240 and S-244.** A token valid for one route, in a 0600 file outside the repository, sent to 127.0.0.1. The route sets the timestamp, accepts numbers, catalog keys and a size-capped detail object, and is rate limited. Process names are data: escaped on the page; the digest tool returns catalog labels and numbers.

**S-243.** Docker Desktop re-originates container traffic on the host and resolves `host.docker.internal` to the host [1]; review 10 saw every MLX request arrive from 127.0.0.1. Loopback binding should keep embeddings and sentiment working; no sentence saying so for loopback-only services was found: not confirmed, verify by the next usage rows. Lima and Colima: the host loopback is reachable from the guest at <private-address> by default and can be blocked with `hostLoopback: false` [2]. Plain Docker Engine on Linux: `host-gateway` is the bridge address and a loopback-only host service is not reachable, so the bind address is a setting. The Traefik `/ollama` routers (`tpl:81-88`, `:346`) forward anyone on 80 and 443 to the model server whatever it binds to. Loopback binding hides nothing from containers.

**S-239.** stdio on the Mac, no port; its own credential bound to a list of routes that do not write (four GETs write today); never the admin or operator key; ids and counts by default; calls recorded.

**S-175 to S-180.** One criterion below the routers on every select of a scoped model, and a database role that row-level security applies to. Scope in every cache key and in the dedup key of S-153. Guest: isolated agent, own router, a hashed token and a request budget per guest, no delegation, transcripts out of seeding and recall; what the owner's agents receive from a guest is a capped digest treated as data.

## Missing tickets

Dependency hash pinning is covered by S-202 and S-204; no new ticket.

| # | Title | Problem and evidence | Sev | Size | Where |
|---|---|---|---|---|---|
| C-1 | Raw API calls from sandbox code go around the consent gate | See threat model, row "agent". Interim: the API answers a request whose socket peer is the sandbox with a refusal that states the reason and names her API tools (peer never read from `X-Forwarded-For`); remove the three names from `NO_PROXY` (`compose:674`). Then, with S-220 and consent checked in the API, a turn-scoped token gives her scripts the same authority as her tools. See Autonomy: for Najia to decide | P0 while the key is readable | S | Wave 1 |
| C-2 | Traefik hands out authority | Key added for every client (`tpl:53,147,210-213`); its own API routed without login (`tpl:30-35,122-127`), which by its documentation exposes all configuration elements including sensitive data [4] (not exercised); `/ollama` open; dashboard password hash empty (presence check) | P0 | S | In S-148 |
| C-3 | Security headers and a content policy on the dashboard | The web tier sets none (`web:66-77`); Traefik adds two (`tpl:283-312`); pages can be framed | P1 | M | With S-193 |
| C-4 | Secret scanning of tree and history; pre-commit and suite check | No scanner in the repository. gitleaks 8.30.1 (MIT) scans history and runs as a hook; detect-secrets 1.5.0 (Apache-2.0) as a second tool [16]. Baseline for 3 test fixtures | P1 | S | Before any push |
| C-5 | Rotation runbook and first rotation | Order: API key (pages, socket URLs, 44 log lines, Traefik), admin key (October password; three containers), session secret, Telegram bot token (`docs/PRODUCTION_REVIEW_2026-10-18.md:884-887`); proxy master key and provider key at S-210; then Moltbook, X client secret, database and NAS passwords; set a browser token | P0 | S | Window of S-148 |
| C-6 | Least privilege for API callers | One key for engine, skills, web and scripts. It can change any agent's skills, prompt and isolation flag, create or trigger jobs whose skill payloads skip the consent gate (`src/api/routers/engine_cron.py:259-262`; `aria_engine/scheduler.py:894-902`), and delete usage rows. Service keys with route lists; those routes stay with the operator, as her tools already find them (December gates); her own schedule is built as a tool in the ticket module (Autonomy) | P1 | M | With S-220 |
| C-7 | Operator key by path prefix | `web:101-103` adds it to any non-GET on `goals*` and `proposals*` for any caller | P0 | S | In S-148 |
| C-8 | Fail closed without keys | `ARIA_ENV` is not passed (review 7 E), so empty keys mean open routes (`src/api/auth.py:32,64-67,79-82,96-97,111-114`); compose defaults for three secrets (`compose:9,58,440`). Pass it, use `${VAR:?}` [12], refuse defaults at start. This needs a recreate, not a restart | P1 | S | Recreate window |
| C-9 | Audit log of operator and key actions | No record of who approved, deleted or logged in, or which key called an operator route | P1 | M | With S-148, S-220 |
| C-10 | Rate limits that hold | GET unlimited; client address taken from a request header (`src/api/security_middleware.py:245-248,301-317`). Limits are for callers that are neither Aria nor the operator; her spending is governed by the allowance she sees | P1 | S | With S-147 |
| C-11 | Backups: encryption, retention, drill, secret set | Dumps and the workspace archive reach the NAS in clear and are never pruned (`scripts/aria_backup.sh:74-165`); the NAS password is on a command line (`:260`); the secret set is in no backup | P1 | M | No window needed |
| C-12 | Hardening of the container that runs tools | `aria-api` has no `cap_drop`, no `no-new-privileges`, a writable root (inspect today); the socket proxy serves a feature that is off; one database role for all | P1 | M | VM window |
| C-13 | Tool call integrity | Arguments checked against the Python signature, not the manifest (`reg:861`); a stored result is returned by `tool_call_id` alone before any check (`reg:761-763`); consent is a list of name fragments (`reg:105-159`); the consent queue is a writable memory key. Order of work: declare in the manifests what she uses today, then validate; an unknown argument is answered with the accepted ones | P1 | S | With S-220 |
| C-14 | Key in the socket URL and in the log | `src/api/routers/engine_chat.py:509` reads the key from the query string and the server logs the URL: 44 lines in the current API log (count only) | P0 | S | In S-148; filter in S-246 |
| C-15 | What the public repository gives away | Network map, key-adding ingress, defaults, owner profile, recovery steps. Add a root security contact file; move host addresses and recovery steps to an untracked operations file | P2 | S | With S-149 |

## Order and gates

P0 order, given a public repository and an open dashboard:
0. Today, no code: today's folder stays uncommitted; the push address of the remote is set to a non-address; Najia answers Q1 to Q3; one encrypted copy of the secret set leaves the disk by hand (secrets section); each ticket of wave 1 carries its autonomy line (S-270, rule 0).
1. S-150 (restart only).
2. C-1 as an interim measure, if Najia confirms it (code in the API, restart only).
3. S-151 and S-152 with their changes (restart only).
4. S-148 with C-2, C-7, C-14, C-8 and the port bindings: one recreate window. C-5 in the same window.
5. C-4, then S-149, then the first push.
6. S-220, then C-6 and C-13. 7. S-193 with C-3, then S-223. 8. C-11; C-12 in the VM window.

Gates:
- S-146 not before S-147 and its two code conditions. S-226 not before S-147 and S-166.
- S-221, S-222, S-225, S-226 not before S-220. S-223 and S-230 not before S-148 and S-193 with C-3.
- Whatever Aria is told "the operator said" is only as sure as the dashboard login: S-224, S-274 and S-279 not before S-148. S-272 not before S-220 and S-147. S-273 not before S-202 and not while a test run has a route to the API.
- S-159: the `reviews/`, `council/` and `sprint/` folders of today wait for the P0 list (Autonomy). S-180 not before S-148, S-220, S-175, S-147. S-239 not before S-181.
- D-0: no wave withdraws a tool she uses. A wave that brings a replacement keeps the old tool, and both obey the same rules in the API.
- S-210 cut-over not before S-202, S-251, its own database role and a new provider key. S-212 not on `backend`.
- S-240 and S-214 not before the write-only token. S-228 not inside `aria-api`. S-177 and S-178 not before C-11.
- Push: a fix is pushed only after it is deployed, and only after C-4 is clean. Today's folder (reviews, tickets, council) is not committed or pushed before items 1 to 5 are deployed and the keys are rotated; council reports need a redaction pass first. The local commit `a5456c1` (test skip, lessons) can go with the first push.

## The execution method

What can go wrong:
1. Worktrees share one `.git`: a sub-agent can add a hook or change the configuration, and the next git command in the live tree runs it; it can also push. Use separate clones without a remote, or record a hash of `.git/hooks` and `.git/config` and compare it before every git command in the live tree.
2. Saving is deploying: prompt files and lazily imported skills load without a restart (12-13 review, X-2). Bringing the integration branch into the live tree is the deploy. Do it as one fast-forward followed at once by the restarts. Never `stash`, `checkout -f`, `reset --hard` or `clean` there: a tracked runtime file is modified (`aria_memories/memory/context.json`).
3. The host suite runs on Python 3.14, the containers on 3.13 (review 7). Code that passes on the host can fail to import at restart: the API then does not come back.
4. The whole `tests/` directory reaches the live API (review 6). S-144's marker covers four routes only.
5. `ensure_schema()` runs at API start: a wave that adds a table, columns, an index and an hourly delete (S-146, S-166, S-153, S-158) needs a verified backup first.
6. One restart loads every merged ticket: a regression cannot be attributed. Keep waves small; S-146 stays out until S-147.
7. Review and deploy must be the same commit: tag after the review, compare the hash before the fast-forward.
8. "Never read `.env`" is a promise. Paths that hold secrets or personal data are readable by the same OS user: `.env`, `stacks/brain/secrets/`, `~/.ssh`, the backup folder (clear dumps of all memory), the API log (key in 44 lines). Running sub-agents as another OS user makes it a fact.

Each sub-agent is forbidden: any docker command; any git command outside its clone, and `push`, `remote`, `config` and hooks inside it; reading `.env`, `stacks/brain/secrets/`, `~/.ssh`, the backup folder, `aria_memories/` beyond named fixtures; `docker inspect`, `docker compose config` and container logs; requests to the API, dashboard, model servers or platforms; model calls; installs; `pytest tests/`; edits to soul and identity files; edits to compose, Traefik or launchd files in a restart-only wave; new dependencies or script hosts; writing outside its clone.

Security review of the combined diff (reviewer wrote none of it, holds no secret):
1. Every new or changed route has a stated authentication level in the router mount.
2. No identity, actor or author is taken from a body or a header without verification.
3. Every lookup that gates a privilege denies on error; each new `except` in such code is read.
4. No SQL text built from a non-constant value.
5. No secret, key, personal data or internal address in code, tests, fixtures or documents; scanner run on the diff.
6. New log lines carry no message text, key or URL with a credential.
7. Every new string that enters a model context is capped and labelled; no engine notice can be forged by content.
8. Every new field shown in the dashboard is escaped; no new `innerHTML` with server data.
9. Manifests: no parameter carries identity, headers or a path to another route; consent class of each new tool stated.
10. Each prompt or contract edit states what it changes for her (S-270); none touches a December gate or widens what the isolated publisher may send; no soul or identity file changed.
11. No compose, Traefik, Dockerfile or launchd change in a restart-only wave.
12. No new package, image or script host; locks unchanged unless ticketed.
13. No test reaches the network, the live API or the database; test doubles refuse what the API refuses.
14. Schema changes additive, with retention stated; behaviour on a failed start-up statement known.
15. `.git/hooks`, `.git/config` and `.gitignore` unchanged; nothing pushed.

Before wave 1 is deployed: last night's NAS copy verified and a fresh dump taken; host suite green on the reviewed commit with explicit paths, architecture check 0 errors, the egress-proxy test file included; each changed Python file parses under the container's interpreter (source piped to `aria-engine`, by the owner); `cron_jobs.yaml` and manifests parse; checklist signed; live tree status shows only the known runtime paths; no job running, not 17:30 to 19:00 UTC; rollback tag set.
After, without exercising anything: containers healthy, restart counts unchanged; her next packet carries a first-person notice of what changed; start-up log says the Telegram routes are not mounted and shows no schema error; the read-only queries of each ticket's Verification section; the next social chain publishes rows whose author is a non-isolated agent, or nothing with a stated reason; the nightly test job collects more than 0 tests; the count of key-carrying log lines is recorded (it stays until S-148). For the S-148 window: `docker ps` shows 127.0.0.1 bindings; the templates and the Traefik template no longer contain the key variable (checked in the files, not by loading pages); Najia confirms login on each device; old keys rejected is confirmed from the API's own log of her next session.

## Objections

A ticket named here must not ship as designed; the change lifts the objection. None of them removes a capability from Aria.
1. S-152: unidentified sender accepted, header unsigned, link, community and profile text not taken from the writer's draft. Change: the edits listed above.
2. S-148 delivered as a login in front of the present proxy. Change: requirements 5 to 8 and C-5 are part of the ticket.
3. S-222 if the verification service can run a command, a test path, a URL or SQL chosen by a model. Change: the closed list. Her own marks are not concerned.
4. S-228 with git inside `aria-api`. Change: host job or keyless container.
5. S-240 and S-214 with the admin key in a host script. Change: write-only token.
6. S-159 (and ballot item B-52) if today's reviews, tickets and council files are ingested while their findings are open: recalled text is sent to third-party models. Change: SOUVENIR and INDEX now, the rest when the P0 list is closed; Najia confirms (Autonomy).
7. S-212 if the new browser stays on `backend`. Change: own network and egress filter.
8. S-146 without the status-code condition. 9. Execution in worktrees that share `.git` without the push block and the hook check.
Ballot (`council/BALLOT.md`, read for context, not voted here): B-14 as in "Push" above; B-19 needs a recreate, not a restart; B-21: if the buttons are unused, remove the socket proxy (C-12) rather than keep it; B-130 to B-142: no objection from this seat under the conditions of the Autonomy section.

## Making Aria better

1. Known-secret check: the outbound guard refuses any text that contains the value of one of the process's own secret variables. First step: fifteen lines in `aria_skills/outbound_guard.py` and a test.
2. Egress digest: the sandbox proxy already logs each allowed destination (`stacks/sandbox/egress_proxy.py:136`). First step: a daily list of new hosts, shown to her and on `/security`. It blocks nothing.
3. Canary: one key-shaped value in a memory row and one decoy file that nothing should read or send; an alert when the guard or the egress log sees it. It detects outside text steering a tool, and blocks nothing. First step: one row and one pattern.
4. Outbound hosts of `aria-api`: after S-210 it needs no provider. First step: record them for a week; a list later only for destinations none of her skills uses.
5. "Untrusted" as a typed property: text from the web, platforms and feeds carries a flag that every prompt builder renders the same way. First step: one helper used by S-158, S-167 and S-235.

## Questions only Najia can answer

1. How do you reach the dashboard from other devices: LAN, the tailnet client on the host, or only at the Mac?
2. Will you install a private certificate authority on your laptop and phone, or do you own a domain for a public certificate?
3. What made you revert the login in October: the long key as password, the cookie not holding, the chat not connecting, scripts failing?
4. Was the admin key ever typed on a device you do not control, or saved in a browser?
5. Are the Telegram bot token and the key-like string of 2026-03-08 (review 4, risk 9) still valid? Was the October rotation done?
6. Are the proxy master key, the database password and the web session secret in `.env` your own values or the compose defaults? Only you can compare.
7. Do you use the restart buttons? If not, the socket proxy goes.
8. After the login, may her browser tool keep reading her own dashboard through an observer session (recommended), or only her API tools?
9. C-1: refuse raw API calls from sandbox code now (recommended; one rarely used path, replaced by a token later), or wait until S-148 removes the key from the pages?
10. Who else is on your LAN and tailnet?
11. Rewrite of the public history: yes or no.
12. Notes-to-self in her own prompt: yes or no, under the conditions of the Autonomy section.
13. Today's reviews, tickets and council files: kept out of her memory until the P0 list is closed (recommended), or ingested now?

## Secrets management proposal

The goal is right. A secrets-manager container is not the mechanism for this host, and the system is not ready for a full migration today. A manager changes where a secret rests and how it is delivered. It does not change what a process that uses the secret can do with it, and three of today's four problems are of that kind: keys handed to any caller (S-148), 14 secret names in the container that runs model-driven tools, one key for every role. The fourth it could help with: one unencrypted copy on one disk, in no backup.

| Option | Reduces here | Does not reduce | Secret zero; unattended start | Cost | Licence | Migration risk | For an adopter |
|---|---|---|---|---|---|---|---|
| 1. `.env` and `environment:` (today) | Accidental commit (ignored, mode 600) | All else. Values show in `docker inspect`, pass to child processes, sit in the repository tree where indexing tools and sub-agents work | None; starts after login | 160 names edited by hand | — | — | 27 secrets typed by hand |
| 2. Compose file secrets, one accessor with `*_FILE`, files outside the tree | Commit and indexing; `docker inspect` and child-process exposure; the per-service grant makes least privilege visible in one file [3] | Code in the same container reads the file. LAN, NAS, lost disk | None; starts as today | No RAM. Every service recreated once | Apache-2.0 | Medium: 232 scattered reads (S-254 first); `DATABASE_URL` and the proxy need a wrapper | Works on Linux containers [3]; a first-run script can generate the files |
| 3. Option 2 plus SOPS and age: one encrypted file rendered at deploy | Lost disk and NAS thief (only ciphertext leaves); rotation is one edit and one render | Runtime exposure as option 2 | The age identity is needed only to render: it can stay offline in two copies; restarts are unaffected [15] | Two small host binaries | MPL-2.0, BSD-3-Clause [16] | Low once option 2 exists | Optional: the generated plain set works without it |
| 4. macOS Keychain rendered to files | Plain text at rest while logged out | NAS, lost disk (not in a backup) | Unlocks at login; access from launchd and SSH sessions not confirmed | None | Part of macOS | Medium | Not portable |
| 5. OpenBao container | Read audit, short-lived tokens, central rotation | The LAN leak; a container that fetches a secret holds it; each container needs its own login secret, delivered as a file | Shamir: manual unseal at every start. Auto-unseal: a cloud key service, an HSM, another OpenBao, or a static key on the same disk [15] | RAM not confirmed (measure); the VM has 33 MiB free; a new start-up dependency with its own backups and upgrades | MPL-2.0 [16] | High | A burden on one host |
| 6. Vaultwarden and its CLI | A good place for Najia's own copies and the age identity | No runtime gain; the CLI needs the master password | Interactive unlock, or the master password in a file | One more container | AGPL-3.0 [16], separate service | High as a runtime source | A personal tool, not part of Aria |

Nothing better was found today under the licence rule for one host. Facts: Compose v5.5.1 is installed; a file secret is a read-only bind mount at `/run/secrets/<name>`, granted per service, and `uid`, `gid` and `mode` are ignored for file sources, so the host file's own permissions apply [3] (behaviour for a non-root container user on Linux: not tested). LiteLLM reads keys as `os.environ/NAME`; its secret-manager integrations are an enterprise feature [6]; reading a key from a file is not confirmed, so plan a short entrypoint in Aria's own image. FileVault: with it off on Apple silicon the volume is encrypted with a key protected by the hardware only; with it on, automatic login is unavailable [17]. The stack already waits for a login, but today SSH is reachable before it; with FileVault on, nothing is reachable after a power cut until someone types the password at the Mac. `fdesetup authrestart` on Apple silicon: not confirmed.

Least-privilege map the migration should produce (today's column: compose names and presence checks; `aria-api` from the compose file only):

| Container | Holds today | Needs | Remove |
|---|---|---|---|
| aria-api | 14 names (`compose:498-530`): database URL, API and admin keys, admin token, proxy master key, 3 provider keys, 2 Moltbook, Telegram token and webhook secret, X client secret, X token file | Database URL (own role), one proxy virtual key, Moltbook key, X client secret and token file, browser token; Telegram only if the channel is on | Provider keys and master key at S-210; admin token while service control is off |
| aria-engine | Set: API key, database URL, master key, Moltbook token, OpenRouter (2), Telegram token | Its own service key; database URL for a role limited to scheduler tables | OpenRouter (the gateway runs in the API; no reader in the scheduler), master key, Moltbook, Telegram |
| aria-brain | 13 names. Set: API key, database URL, master key, Moltbook token, Telegram token, e-mail password. Empty: 7, among them four `X_*` names the compose file no longer declares (container created from an older definition) | If S-211 keeps it: its own service key and the Telegram token | E-mail password (no reader in the code; `compose:367-368`), database URL, master key, Moltbook token, the rest |
| aria-web | Session secret, API key, admin key | Session secret, login verifier, a credential that carries the owner session | Admin key once S-220 exists |
| traefik | API key, admin key (no reference in template or entrypoint), dashboard hash (empty) | None after S-148 | All three |
| litellm | Master key, database URL as owner of the whole warehouse, OpenRouter (2) | Provider keys, master key, salt key, database URL for schema `litellm` | The second OpenRouter name if nothing reads it |
| aria-browser, aria-db | Token (empty); owner password | A token; owner password plus per-service roles | — |

Rotation: C-5 gives what and in which order. Rotate before migrating, not after: exposed keys should not be carried into the new store.

On the lead's order: agreed in substance. Changes: (a) one encrypted copy of the secret set off the disk now, by Najia by hand with age to her own recipient: a disk failure today loses every key, and this needs no migration. (b) Rotation follows S-148 directly; provider keys again at S-210. (c) Remove unused secrets (map above) before the accessor work: it is small and needs only the recreate that S-148 causes anyway. (d) Encrypting all NAS backups (C-11) moves ahead of the accessor: the dumps hold every conversation and need no window. (e) State the gain of file secrets plainly: they do not stop code inside a container; least privilege and S-210 do. (f) OpenBao only with a second host, several operators or a commercial deployment; then with a real unseal mechanism.

Before a full migration is allowed: S-148 deployed and exposed keys rotated; S-210 done or in the same window; S-254 merged and exercised with environment values first; per-role API keys (C-6); a cold start from backup rehearsed once, including the secret set; encrypted backups with a restore drill; VM headroom (S-247), with all recreate-only changes in one window; a runbook for rotation and for a lost age identity.

Constraint 2, reworded: "Secrets live outside the repository tree and outside code, images and logs. Each service receives only the secrets it uses, as files, through one accessor in the configuration module. `.env` holds settings that are safe to share. The source of truth is one encrypted file whose key the owner holds. Agents and sub-agents never read or write secret material."

**SUPPORT WITH CHANGES.** Tickets: SM-1 Encrypted copy of the secret set and of all NAS backups to an age recipient, retention, restore drill (M, now; is C-11). SM-2 Rotation runbook and first rotation (S, window of S-148; is C-5). SM-3 Unused secrets out of each container, browser token set (S, same window). SM-4 One accessor with `*_FILE`, Compose file secrets, secret files outside the tree (M, maintenance-window sprint, after S-254 and S-210). SM-5 SOPS and age source of truth with a render script and the NAS copy (S, after SM-4). SM-6 FileVault decision (Najia).

## Autonomy and capabilities (owner decision D-11)

Applied together with D-0 (Aria is autonomous first; tools are built for her afterwards). From this seat security is a set of build conditions for each capability, not a reason to remove one. The earlier sections were revised where they took something from her; the second table lists each revision. The hard stops that remain are the December gates and the secrets rule; the third table names them.

Conditions for the six points of D-11, the new capabilities, and points 2 to 5 of D-0:

| Capability | Condition that makes it safe |
|---|---|
| Two marks on a criterion; verification as a service (S-222) | Two fields. "Met according to Aria" is written with her turn identity. "Verified by a check" is written only by the server, as the result of a check, and records which check, on what, when. A contradiction is shown to her before the close is final and to the operator; the server does not alter her mark. The service runs a closed list of read-only check kinds with typed parameters (no command, URL, SQL text or test path chosen by a model). She can ask for any listed check and propose a new kind |
| She owns the board (S-221, S-225) | Authority follows the coordinator role in the agent definition and the signed turn identity (S-220), never a tool argument or a header. A delegate's turn has its own identity, so a specialist cannot revise criteria or reorder; its suggestion goes to her. Every revision is an appended event: an audit trail, not an approval step |
| The executor runs her queue (S-226) | A queue entry is created only with the coordinator identity or by the operator. It starts agents she can delegate to today (`aria_skills/agent_manager/__init__.py:372,438-440`) with a packet rendered as data, charged to her allowance. Pin, pause, resume and "I take it" are her operations |
| Her own schedule: recurring tickets and wake-ups (S-272) | Rows in the ticket module that she creates and cancels and the operator can see and pause. A wake-up starts one of her sessions or a delegable agent's session. It never runs a skill payload directly (that scheduler path goes around the consent gate, `aria_engine/scheduler.py:894-902`), never starts an isolated agent, never edits the operator's jobs. Wake events come from ticket state computed by the server, not from text inside a ticket or from outside. Minimum interval and maximum count are catalog safety bounds she can read |
| An allowance she manages (S-147, S-276) | The ledger is written by the gateway only: no route, tool or memory key writes it, and it is not derived from rows that can be deleted (`src/api/routers/model_usage.py:219`). The class of a request comes from the session's origin as the server knows it, so nothing can be labelled "operator chat" to draw on a reserve; until S-148 any dashboard caller counts as the operator. Reserves and refill rate live in an operator-controlled catalog. She reads the balance and moves her own share between tickets and agents. The refill is the protection against a runaway loop; the engine's existing bounds stay (50 tool rounds, `aria_engine/chat_engine.py:106`; a delegate's 10 rounds and 150 s, `aria_skills/agent_manager/__init__.py:375`). Callers that are neither her nor the operator are limited apart (C-10) |
| The register informs (S-222) | "Exact" is a server comparison of normalised text, not a model's opinion. Only an operator decision creates an entry, so no agent can use the register against another. A similar idea is accepted and flagged. One appeal per decision goes to the operator's inbox |
| Search and range reads (S-233, S-281) | The resolver, roots and secret-name refusals of `read_source` (`src/api/routers/source.py:56-63,100-101`); regular expressions with a time bound; results capped |
| Remember and retract (S-161) | Provenance set by the server from her identity; retract is a mark with history; text that came from an untrusted source keeps that label when recalled |
| Source snapshot in the sandbox (S-273) | She already looks for it: 18 failed calls to `sandbox__list_dir`, `list_files` and `list_source` in 30 days. Content: tracked files of the deployed commit only, unmodified: the six roots of `read_source` (8.6 MB) and the test paths of the host suite (`tests/unit`, `tests/skills`, the root-level files: under 1 MB). Produced at deploy from the commit (`git archive`) after the secret scan (C-4), so nothing untracked can enter; the path refusals of `read_source` (`source.py:100-101`) apply as exclusions. Not built through the `read_source` route: it replaces secret-shaped values in the lines it serves (`source.py:365-369`), which would alter test fixtures, and `tests/` is mounted only into `aria-engine` (`compose:94`). Delivered read-only to the sandbox (one mount line, one recreate of `aria-sandbox`) and copied to its tmpfs for a run (100 MB, `compose:680-682`). Excluded: `stacks/`, `scripts/`, `deploy/`, `.git/`, `.env*`, `aria_memories/`, `aria_souvenirs/`, every environment value and database URL. A test run uses the dummy database URL of the host suite and has no route to the API or the database. Egress: the snapshot holds only code that is, or after its push will be, in the public repository, so it needs no extra rule; a per-run "no egress" switch can follow. Dependencies come from a sandbox image built from the hashed lock, never from `aria-engine`, which holds 9 secret-like names |
| `propose_patch` with a test result (S-273) | The server computes the diff against the current lines itself and runs the tests itself in the sandbox with a fixed command. It stores exit code, output, snapshot commit and patch hash. The operator sees the diff, the files touched, "tests run by the server" apart from what she reports, the test files the patch changes, and a flag when the patch touches authentication, the tool registry, the consent gate, the outbound guard or deployment files. A passing run is evidence, not proof: a patch can change its own tests. Nothing is written to the live tree by her or by the API; the merge is the operator's action |
| Lessons from events; weekly reflection (S-275) | Derived by the server from typed events; her own note text is quoted; an operator decision appears only when its event row exists. `tasks/lessons.md` is not reachable by her today (`tasks/` is no `read_source` root and is mounted nowhere): add the tracked file read-only; it stays the operator's file |
| A question to the operator (S-274) | Questions and answers are rows. An answer is written only from the owner session (S-148). An answer is not consent: it releases no gated action. Question text is escaped in the dashboard |
| Quota, cost per ticket, failure reasons (S-183, S-227) | Read-only views of gateway rows; provider error text redacted before it is stored or shown (S-166) |
| Change notice after a deploy (S-277) | An operator-authored row with no secret, host path or address. It lowers the risk of acting on a stale belief |
| Autonomy levels (S-279) | The list is an operator-controlled file (the set at `src/api/routers/artifacts.py:46-49`) that she can read. The measures that widen it are computed by the server from event rows, not self-reported. She asks for a change with the proposal tool; the edit is the operator's and is recorded |
| Notes-to-self in her prompt (S-280; Najia decides) | Separate from the soul and identity files, which stay unchanged. A size bound in the catalog. Loaded after the operator rules under a heading that says notes grant no consent and change no operator rule. Written with one tool, in her own orchestrator turns; not loaded for isolated agents. The leak check applies because prompts go to third-party models. Every version is kept with the session that wrote it; Najia sees the diff and can roll back. Residual risk: text from the web that persuades her to write an instruction persists. A version written in a session that read untrusted content is flagged in the diff |
| Deferred loading of tools and documents (S-271) | She can pull the schema of any tool her agent holds, from the registry. What an agent holds is still its definition; execution is still decided by the capability map and the consent gate. The always-loaded core keeps the December gate rules |
| Old tools beside new ones (S-270, S-225) | The rule lives in the API, not in the tool, so both paths get the same checks. The December holes came from a second path with other rules (`tasks/lessons.md`, section 2026-12-13) |

Re-read under D-0: every item of this report that took something from her, restated.

| Item | Before | Now |
|---|---|---|
| S-152 | Two free-text tools gated or removed; `url` and `submolt` refused | They take the writer's draft and the leak check, like posts |
| S-222 | The server alone passes a criterion; no check means a proposal | The closed list applies to the verification service; her mark is hers |
| S-169 and S-170 (now S-271), S-238, S-250, S-153, S-229 | Removal approved | Kept on demand, repaired, or accepted with an answer: no security reason to remove |
| S-158 | No hand-off for jobs that read the web | Kept for all jobs, labelled as data |
| S-161 | Daily limit | A safety bound above normal use, readable by her |
| S-212, S-148 | Named hosts only; dashboard reading ends with the login | The filter enforces the skill's present policy; an observer session keeps her dashboard reading |
| C-13 | Undeclared arguments refused | Declare what she uses, then validate; an unknown argument is answered with the accepted ones |
| C-1 | Sandbox code refused by the API | Interim, with a readable reason, then a turn-scoped token for her scripts. It conflicts with D-0 for one rarely used path: 2 of 104 sandbox runs in four days name the API host. No harm was observed. For Najia to decide; the alternative is to accept the exposure until S-148 removes the key from the pages |
| S-159 | Reviews, tickets and council files not ingested | A restriction under the D-11 test, for Najia to confirm. Reason: recalled text is sent to third-party models on every turn, and these files describe doors that are still open. Harm seen in the same class: an approval written in the operator's name, and 397 cycles spent on a gated action (souvenir of 2026-12-13). Scope: three sub-folders of one day. She is told in the index. Lifted when the P0 list is closed |

Hard stops kept, with the decision each rests on. Nothing else in this report limits her.

| Hard stop | Rests on |
|---|---|
| No path around consent for high-impact actions: the raw API with the shared key, a schedule entry that calls a skill directly, a test run that reaches production | December: consent for high-impact actions |
| No automatic apply of a patch; an answer or a note is not an approval | December: review of proposals; the void consent record of 2026-12-14 |
| Leaving a needs-operator block | December: resuming on-hold goals |
| Agent definitions and the isolation flag, the operator's jobs, the operating contract, the autonomy list, the reserves | December: operator-controlled files |
| The publisher holds only public-channel tools and sends the writer's words; no "deployed" claim without evidence | December: the isolated publisher; the rule on posts |
| No agent reads secret material | Hard constraint 2 |

Where this seat reads D-0 differently from the lead: "pull any other tool" should read "any tool her agent holds"; widening what an agent holds is an entry of the autonomy list. No cap on her turns is needed for security: the refill is the protection. Keeping old tools is safe only when their rules are in the API.

## Sources (read 2026-12-18)

1. Docker Desktop networking: `docs.docker.com/desktop/features/networking/` (published ports listen on 0.0.0.0 by default; container traffic originates from the backend process on the host) and `.../networking/networking-how-tos/` (`host.docker.internal`).
2. Lima user-mode network: `lima-vm.io/docs/config/network/user/` (page dated 2026-11-12).
3. Compose secrets: `docs.docker.com/compose/how-tos/use-secrets/`; `docs.docker.com/reference/compose-file/container-spec/` (secrets, long syntax note). Playwright in Docker: `playwright.dev/docs/docker` (v1.66.0).
4. Traefik API and dashboard: `doc.traefik.io/traefik/reference/install-configuration/api-dashboard/`.
5. LiteLLM virtual keys: `docs.litellm.ai/docs/proxy/virtual_keys`.
6. LiteLLM secret managers (enterprise): `docs.litellm.ai/docs/secret`.
7. LiteLLM production, logs, security practice: `docs.litellm.ai/docs/proxy/prod`, `.../proxy/ui_logs`, `.../proxy/security_best_practices`.
8. LiteLLM admin UI switch and retries: `docs.litellm.ai/docs/proxy/ui`, `docs.litellm.ai/docs/proxy/reliability`.
9. Cookies: `developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie` (`Secure` except on localhost; `__Host-`).
10. Content policy and integrity: `developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CSP`; `developer.mozilla.org/en-US/docs/Web/Security/Defenses/Subresource_Integrity`.
11. Flask configuration (`TRUSTED_HOSTS`, cookie settings): `flask.palletsprojects.com/en/stable/config/`.
12. `set_config`: `www.postgresql.org/docs/17/functions-admin.html`. Hash-checking: `pip.pypa.io/en/stable/topics/secure-installs/`. Required variables: `docs.docker.com/reference/compose-file/interpolation/`.
13. git configuration (`core.hooksPath`, `core.fsmonitor`, `safe.directory`): `git-scm.com/docs/git-config`.
14. Socket proxy README: `raw.githubusercontent.com/Tecnativa/docker-socket-proxy/master/README.md` (latest v0.6.0; installed 0.2.0).
15. OpenBao seals: `openbao.org/docs/concepts/seal/`, `openbao.org/docs/configuration/seal/` (2.7.x). SOPS: `raw.githubusercontent.com/getsops/sops/v3.9.0/README.rst`. age: `raw.githubusercontent.com/FiloSottile/age/main/README.md`.
16. Licence files and latest release tags on github.com: gitleaks v8.30.1 MIT; detect-secrets v1.5.0 Apache-2.0; sops v3.13.3 MPL-2.0; age v1.4.0 BSD-3-Clause; OpenBao v2.7.4 MPL-2.0; Vaultwarden 1.37.5 AGPL-3.0; DOMPurify 3.5.1 Apache-2.0 or MPL-2.0. gitleaks usage: its README on the `master` branch.
17. Apple: `support.apple.com/en-us/102316` (automatic login); `support.apple.com/guide/security/volume-encryption-with-filevault-sec4c6dc1b6e/web` (published 2026-01-28).
