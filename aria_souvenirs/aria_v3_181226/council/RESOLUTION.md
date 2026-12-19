# Council resolution — after round 1.5 (2026-12-18)

Written by the lead from the four ballots (`BALLOT-1-aria.md`, `BALLOT-2-cybersecurity.md`,
`BALLOT-3-data-architecture.md`, `BALLOT-4-adopter.md`), counted with the rule in `BALLOT.md`.
Round 2 asks each seat to sign or contest this text. Owner decisions D-0 to D-11 are inputs, not
votes. Class O and class F items are recommendations: nothing in them is executed without Najia.

**Naming.** The data seat's proposed tickets were called D-1 to D-10, which collides with the owner's
decisions D-0 to D-11. From here on the data seat's tickets are **DA-1 to DA-10**; "D-n" always means
a decision of Najia.

## 1. The count

| | Items |
|---|---|
| Voted (sections A to I) | 106: 83 class V, 18 class O, 5 class F |
| Every voting seat chose the lead's default | 94: 78 class V (decided), 16 class O (recommendation to Najia) |
| Agreed on a different option | 0 |
| Split | 3: B-12 (O), B-14 (O), B-35 (V) |
| Objection | 1: B-60 (V), data loss, from the data seat |
| Fewer than three votes | 8: B-03, B-111, B-114 (V); B-11, B-21, B-89, B-106, B-110 (F) |
| Section Z | No proposal rejected. Amendments from the four seats, all answered in section 4 |

The three places where the seats were known to differ are settled without a split:

| Item | Result |
|---|---|
| Z-05, when the allowance ships | **b**, 4 seats and the lead: with the first restarts, as soon as it is implemented and reviewed. The data seat moved from a to b. Conditions in section 5 |
| Z-40 with C-1, API calls from sandbox code that carry a key | All four seats and the lead recommend **refuse now**, with a reason that names her API tools, in the narrow form of section 9. It stays Najia's decision (section 6) |
| B-52 with Z-07, what enters her memory | **a**, in this order: the correction now, through the operator notice; the files only after the ingest can hold a folder back and read past 6,000 characters (S-159) |

## 2. Decided by agreement (class V, 78 items)

Decided as written in `BALLOT.md`, option = the lead's default:
B-01, B-02, B-04 to B-08, B-13, B-15, B-16, B-19, B-20, B-30 to B-34, B-37 to B-48, B-50 to B-58,
B-62 to B-64, B-70, B-71, B-73, B-80 to B-87, B-92 to B-94, B-100 to B-102, B-105, B-112, B-113,
B-115 to B-120, B-130 to B-140.

The seats attached readings and conditions. Those below change what a ticket must do and are part of
the decision. A reading that restricts the item to what D-0 allows wins over a wider one.

**Quota and the work cycle**
- **B-01, B-02.** Reserves and her share are shares of the limit the provider reports, never a typed
  1,000. Her balance is computed from rows and from the provider's own counter, with no stored number
  that can drift. `work_cycle`, her delegations and her own schedule draw on her share; every other job
  of `cron_jobs.yaml` draws on the reserve for jobs Najia asked for. The class of a request comes from
  the session's origin as the server knows it, as one attribute per job in `cron_jobs.yaml`. She is told
  the hour at which unused reserve is released. The numbers are set again after 7 days of per-class rows.
- **B-04.** The job text still says "ONE action" and "one delegation per cycle"
  (`aria_mind/cron_jobs.yaml:44, 91`). It is edited with this decision, or the choice exists on paper only.
- **B-05.** A tool she pulls is callable in the same turn. "Any other" means any tool her agent holds
  today (200 schemas for the orchestrator). Execution is still decided by the capability map and the
  consent gate. The carried set is a projection recomputed from her own calls and her pins.
- **B-06.** `SOUL.md` and `IDENTITY.md` stay loaded whole on every call. The December gate rules and the
  rule that outside text is data stay in the part always loaded. Each part moved is listed to her with
  the call that returns it.
- **B-07.** A trial she is told about (which job, which week), possible only once the usage row records
  the setting used (S-166). Afterwards the setting is hers per job or ticket, inside the catalog.

**Access and secrets**
- **B-13.** Only by `git rm --cached` in the live tree, never by merging an untracking commit: a
  fast-forward to such a commit deletes her working files. The 19 files are counted before and after.
- **B-16.** The first step is the encrypted dump and one restore (C-11, DA-1) and one encrypted copy of
  the secret set; rotation before the migration; generator and accessor are additive.
- **B-19.** The mechanism in the default was wrong: a restart does not load the variable. It needs a
  compose line and a recreate, so it goes in the S-148 window. Before it, three checks: both keys set,
  no compose default in use, and the database URL does not hold the default credentials (with the
  variable set, `aria_engine/config.py:89` stops the engine at start). The adopter's form is adopted for
  the product: closed by default, a development flag opens it (C-8).
- **B-20.** Option b now, after measuring how many free models remain; if the filter removes her primary
  model or leaves fewer than two, the item returns to the council. The part "c with S-175" limits her
  recall of personal rows with no incident observed: it goes to Najia (section 6).

**Work tracking**
- **B-31, B-41.** Two columns, neither overwrites the other: met according to Aria, verified by a check.
  The second is written by the server only. "Close as is" by the operator applies only to a claim that
  a change is live (the December rule). She closes her own tickets on her mark or as "specified, not
  live". A disagreement between the two marks is counted for whoever was right.
- **B-32.** Her order is a rank column, separate from priority.
- **B-33.** Only an operator's decision creates a register entry. "Exact" is equality of a normalised
  hash computed by the server. A changed idea passes and is flagged; a test proves it.
- **B-38.** By the 30-day rule only the hourly-goal tools qualify today (last call 2026-11-04). The task
  tools stay (23 calls). Tables stay until an export and an operator step. A retired name answers with
  its replacement (Z-39).
- **B-39.** As additive structures the ticket module keeps (a sprint table, a nullable parent link on
  goals), not as a second store; otherwise the truthful answer of Z-39.
- **B-40.** Catalog ids only, never a raw provider string. The valid ids come from `models.yaml`.
- **B-42.** One open run per ticket and one per specialist session, which makes cost per ticket
  countable. She switches in one call, edits, orders and parks any ticket while holding one, and queues
  any number for specialists. A refused second claim names the held ticket. No cap on the tickets she
  holds herself.
- **B-43.** Information and a threshold she sets. No automatic return to planning.
- **B-44.** The row is written by the gate with the caller's identity. Until tickets exist, A-5 gives
  today's queue a reader: the gate tells her the action "has been queued for the operator"
  (`aria_engine/tool_registry.py:850`) and nothing reads that queue.
- **B-45.** No automatic apply of code. The outcome is written back on the proposal (done by whom, when).
- **B-47.** "Private" means kept from the publisher, public posts, exports and the repository. A ticket
  assigned to her stays readable by her.

**Memory**
- **B-50.** With Z-10, Z-12 and Z-13. The kept row carries the count of merged copies, she gets a notice
  with the counts, and the export of the removed rows is readable by her. "Verified backup" means
  restored once (DA-1).
- **B-51.** A self-reference `superseded_by`; the old row stays readable; she can contest a mark with
  evidence.
- **B-53.** What is no longer injected stays reachable by a tool that exists first, and the recall log
  (ids, no text) shows what was sent.
- **B-54.** S-144 first (15 of her 194 writes in four days were dropped). The working-memory copies are
  not purged without the export of Z-37.
- **B-55.** Provenance is set by the server (S-220). The limit is a safety bound above her measured use,
  kept in the catalog and readable by her; it is not a small quota.
- **B-56.** Existing template rows are marked, not deleted. She is told the job stopped and that S-275
  follows.
- **B-57.** The ORM stops mapping the columns in an earlier deploy; the drop is a numbered operator step.
- **B-58.** After B-15 has taken the host address out of the file; by chunk (the file has 43,887
  characters and the ingest stores the first 6,000 of a file).
- **B-64.** A personal memory is usable in the owner's own sessions at once and shown in the digest,
  where Najia keeps or removes it. "Held until approved" would be a new gate and is not decided here.

**Privacy**
- **B-70.** A NOT NULL column with a default and a check against the catalog. `secret` means refused or
  redacted at write. The class of a row and the count withheld are shown to her.
- **B-71.** Najia asked for this today ("if I don't want to store some personal stuff"). The session is
  flagged at creation so archival, sentiment and seeding skip it. The page says what remains: logs, that
  night's backup, what the provider received. She is told at the start that the session is not kept and
  keeps the fact and the time only.
- **B-73.** Needs one person key per platform handle (DA-8). The 12-month end removes rows she holds:
  the adopter marks it for Najia (section 6).

**Stack**
- **B-81.** Same tool names, result shapes and reachable pages; the old service stays until her calls
  succeed on the new one (501 browser calls in 30 days). Own network with an egress filter (Z-32).
- **B-82.** Built from the hashed lock (S-202 first). The rehearsal includes the proxy's own schema
  migration on a copy of schema `litellm`.
- **B-84.** Long or destructive steps are operator steps outside start-up: `ensure_schema()` is one
  transaction and cannot build an index concurrently.
- **B-87.** Before the brain container is retired, each thing only it writes is listed and moved or
  ended, and no table loses its only writer. She is told.
- **B-92.** Advisory text is untrusted: typed fields only. The 90 days count from an advisory's
  resolution; an open one is never aged out; a failed run is a row.
- **B-93.** With a declared override layer and a recorded difference before the first overwrite (Z-17).
  Consequence: **S-253 leaves the first wave**; the difference between table and file is recorded and
  shown to Najia first.
- **B-94.** After the five indexes that exist only in init SQL are declared in the ORM (DA-10).

**Local models, monitoring, documents**
- **B-100.** Calibrate on rows scored by the model, with a share held out. The fallback is a catalog
  entry: MLX on this host, another runtime or the lexicon elsewhere, shown in a status.
- **B-101.** Needs the session's origin on the row: a scheduler prompt is stored as `user` today.
- **B-112.** Retired pages never go under `aria_souvenirs/`: the ingest takes every Markdown file there.
- **B-113.** Both files are in her first person. Corrected with a reverse patch, originals readable, the
  change named in the notice.
- **B-115.** Also `MEMORY.md` and the `SKILL.md` files.
- **B-119.** The question must reach her in the prompt head or the packet. Silence is no answer if she
  never saw the question (3 of 3,773 tool calls in four days read the December notice key).

**Tools for Aria**
- **B-130.** The check also names the December gate a ticket touches, if any. The tested mapping
  includes her own trial (Z-18).
- **B-131.** An entry starts a session of hers or of an agent she can delegate to; never a skill payload
  directly, never an isolated agent, never the operator's jobs. Not before S-220 and S-147. A wake-up
  skipped for lack of allowance is a row she can read, with the reason.
- **B-132.** Snapshot = tracked files of the deployed commit. Tests run by the server in the sandbox with
  no route to the API or the database. Nothing applied automatically. S-202 first.
- **B-133.** Checks from a closed list with validated parameters (Z-29). Each result is a new row; it
  never updates her mark. She can ask for any listed check and propose a new kind.
- **B-134.** An answer is written only from the owner session and is not consent. Split by the
  resolution in section 5: the decision note on today's proposals ships in the first wave.
- **B-135.** Each derived row names the events it comes from. Stored in the existing `lessons_learned`.
- **B-136.** When she names a focus instead of an agent, the executor routes as `spawn_focused_agent`
  does today. The transcript is kept while the ticket is open.
- **B-137.** She holds back and moves her own share. The reserves and the counter are out of reach of
  any tool, route or memory key.
- **B-138.** Operator-authored, in a file she cannot edit (A-2), placed where she reads it without a
  call; no secret, path or address. Written from the same change list as the upgrade notes.
- **B-139.** It applies first to L-7.

## 3. Proposed in round 2 (not yet decided)

| Item | Proposal | Why |
|---|---|---|
| B-35 | **Compromise, in the data seat's form.** `status` is not rewritten: her filter `status=completed` returns the same 828 rows as today. Each row keeps her mark and gains a second mark "check not run, before the module" with origin `legacy_goal`. The 110 rows that assert the autumn's beliefs get the pointer of S-155. Applied as a schema step after a restored backup | Aria's seat voted b, security a ("a label, nothing deleted"), data a ("a second mark, not a rewrite"). All three describe the same rows and the same result |
| B-60 | **Objection lifted by its own conditions.** The values of option a are the catalog defaults. No purge runs on this host before: one nightly dump restored and counted (DA-1); `runs` and event rows that keep each session's outcome and cost; a skip for sessions of open tickets and sessions under her hold (Z-44); a notice to her. The first purge on this host is Najia's decision | All four seats accept the values. Three seats mark the purge "conflicts with D-0 in part" |
| B-03, B-111, B-114 | Stand as the lead's default (social chain stays at 17:40 to 18:45 UTC behind its reserve; delegated and scheduled sessions hidden by default with a toggle; `prompts/rpg/*.md` no longer named as system prompts) | One seat voted on each, with the default; the others abstained. All three are small and reversible. A signature in round 2 counts as a vote |

## 4. Section Z — amendments

Every proposal Z-01 to Z-39 and every new ticket stands as written unless changed here. All amendments
below are accepted; where two seats amended the same item both changes apply.

| Item | Accepted change |
|---|---|
| Z-02 | The Python 3.13 run is done by the lead, on the reviewed and tagged commit only, outside job hours, with the environment replaced by the host suite's dummy values (no key, dummy database and API URLs): `tests/conftest.py:22` only sets a default and the container holds the production URL. The permanent fix belongs to U-10 |
| Z-05 | Option b, with the conditions in section 5 |
| Z-06 | Code of fixes already deployed may be pushed once the secret scan is clean, when Najia says so. Today's folder waits for the five security items, the rotation and a redaction pass. Until the first push a git bundle of the local commits is kept beside the fresh dump |
| Z-07 | The ingest route is not called until it takes an include list (S-159): it walks every Markdown file and keeps the first 6,000 characters. From today's folder only `SOUVENIR_181226.md` and `INDEX.md` are eligible; the index names the three held folders, the reason and what lifts the hold; the hold is checked at each wave. The sentence of the souvenir that says how the dashboard is open is replaced by a pointer until S-148 is deployed |
| Z-09 | Replaced by: the allowance reads the provider's limit, and the operator can pause a job in a place an upgrade does not overwrite. A deploy leaves an existing instance as it is: the count of enabled jobs is equal before and after. Whether another instance starts paused goes to Najia (Z-47) |
| Z-10 | Also: no purge, bulk delete, drop or database upgrade (S-154, S-177, S-178, S-209, the window) before one nightly dump has been restored and counted (DA-1) |
| Z-12 | The first-person correction (A-1) goes into the notice in the first wave; it changes no search result |
| Z-17 | An operator's edit in the dashboard is stored as an override that the projection merges. Operator files are read from the instance directory first, the tracked file being the default. Before the first overwrite the differences are recorded and shown to Najia |
| Z-18 | The mapping test includes a trial by her on her current goals; her finding is recorded before any old tool is deferred |
| Z-19 | Her first three cycles after each batch are read against the baseline before the next batch; a new failure class is repaired or rolled back first. Both runtime copies of `HEARTBEAT.md` are overwritten by the deploy step. The note lists the schema statements the restart will run |
| Z-20 | The caller must be a registered agent name. The header reader lives in `src/api/deps.py`. Before the 17:40 UTC chain, proof that the publisher's own publishing call carries an identity. A refusal names the reason and the writer's next step. Header signing moves to S-220 |
| Z-21 | The update route keeps, and the sync writes, the skills of an isolated agent as well as the flag. A session that holds an exclusive skill and has no agent row counts as isolated |
| Z-24 | `POST /model-usage` cannot write the gateway's columns or a kind that counts as a provider request. `DELETE /model-usage/{id}` requires the admin key |
| Z-25 | The notice names the call that returns the rest (S-281), never a parameter the cut tool lacks. The id in the notice is generated by the server. The read by id returns only results and transcripts of sessions she started, capped and labelled as data |
| Z-26 | Also S-147: written as a ticket, with its storage section, before a sub-agent starts |
| Z-27 | When the provider reports no limit, the last known limit stands and she is told. An unknown limit is never zero and never a typed number |
| Z-28 | Every non-GET through the web proxy passes a same-origin check; the socket is accepted on the cookie plus an origin check |
| Z-30 | She can read the history of her own files through a tool |
| Z-31 | Silent only when a source is not configured. A configured source that stops reporting raises an alert |
| Z-33 | The Traefik `/ollama` routers are deleted with S-148 whatever the bind address |
| Z-36 | The index is designed after the scope decision of S-175, or built to be replaced |
| Z-38 | The redo ships in the S-152 package and is started by the scheduler. The writer receives the draft id and the name of the failed check from a closed list, not free text from the publisher. The code gate does not wait for the redo |
| Z-44 | A hold never applies to a private session or to rows under a forget request; holds are listed for the operator |
| A-2 | Written on the host by the operator only; no secret, path or address: its head goes to third-party models in every scheduled prompt |
| C-1 | With Z-40. The two sandbox runs that used the path are read first so that the replacement matches; the turn-scoped token gets a place with S-220 |
| C-8 | Closed by default; a development flag opens it |
| C-9 | One append-only table for operator actions that have no ticket; decisions on tickets stay in the ticket events |
| C-10 | Her own tool calls and the scheduler are outside the limit by construction, shown by a test that sends one cycle's reads. Includes the clean-up of `aria_engine.rate_limit_windows` (35,095 of 35,309 rows are stale) |
| C-11 | One backup ticket with DA-1, DA-2, SM-1 and U-17 as slices. Slice 1: encrypted custom-format dump with globals and a manifest, the secret set as its own item, a git bundle, two recipients, and the first restore. The destination is a setting; local pruning works without the NAS |
| DA-5 | The idempotency key is scoped to caller, session and tool. It replaces the result cache keyed by `tool_call_id` alone (`aria_engine/tool_registry.py:760-763`), which also closes C-13 |
| DA-7 | Joined with the database part of C-12 and moved earlier: the proxy's role at S-210, the API and engine roles in the S-148 recreate window with the password rotation. Roles are created by the schema steps on an empty database too, with generated passwords |
| DA-8 | Operator-only, not before S-148; the export is written outside the repository tree and encrypted when it leaves the host |
| L-1 | From DA-9 on, the baseline is stored as dated rows. Until then it is the programme log |
| L-3 | After S-210 this read goes through the proxy, or is a catalog value the doctor checks; it is no reason to keep a provider key in `aria-api` |
| L-5 | The exclusions name `stacks/brain/.env`, `stacks/brain/secrets/` and the backup folder. A separate OS user for sub-agents is not available in this session: clones without a remote, the forbidden-actions list and the two reviews are the controls |
| L-7 | The first tool built for her under D-0: the batched question of B-139 goes to her before it is designed. The job text offers the packet and the closing write and does not require them. The closing write is one transaction with an idempotency key |
| SM-4, U-16 | One ticket. Accessor and file delivery as code once S-254 exists; her containers in the window. A secret file is mode 0444 inside a 0700 directory |
| U-2 | The doctor prints names and verdicts, never a value, and is run by the operator |
| U-3 | A changed product default is first written as an explicit value for the existing instance. "LAN browsing off" is for new instances only. The disable that survives a restart is the override of Z-17. "Every job disabled on a new instance" is dropped and goes to Najia with Z-47 |
| U-4 | No file under `aria_mind/` is moved or edited. An instance overlay takes precedence when present; this host has none. The hashes of `SOUL.md`, `IDENTITY.md` and the identity part of her assembled prompt are equal before and after |
| U-5 | The mount source becomes a setting. The path inside the container and the stored keys do not change, proved by a dry run that reports 0 inserts |
| U-9 | Workflows hold no secret, do not use `pull_request_target`, pin actions by commit and run with a read-only token |
| U-17, U-18 | Fold into C-11, C-5 and the last step of B-16 b |

## 5. Disagreements between seats, and how each is settled

| Subject | Seats | Settlement |
|---|---|---|
| Allowance: when, and on what count | Data against the others | Ships with the first restarts. The provider's own counter (`free_model_daily_requests` of `GET /api/v1/key`: `used`, `limit`, `remaining` per UTC day; documented, read by the lead on 2026-12-18) is the record of the day's total. No refusal rests on the gateway's count alone |
| Stored ledger or computed balance | Security against data | Computed. The security seat's concern is met by Z-24 and by the provider's counter |
| The operator channel and the list of what she may do, "not before S-148" | Security against Aria's seat | Split. In the first wave: the decision note with dates on today's proposals (A-3) and the correction of `HEARTBEAT.md:229-239`, which calls a consent-gated action "act, then log" (A-7). The channel for free questions, answers from the owner session and the list with measured conditions wait for S-148 |
| S-152: does the code gate wait for the redo | Security against Aria's seat and data | It does not wait, because both ship in one package. S-152 enforces a December rule that is already in an operator-controlled file (`aria_mind/AGENTS.md:181-186`, checked by the lead), with harm observed on 12-14 and 12-15: it is not a new veto |
| "Tickets mirror goals" or one store | Data against Aria's seat and the lead | One store. From the migration step her goal routes and tools read and write ticket rows under the same names and shapes; the old table is renamed and kept read-only for a stated time. Nothing she calls is withdrawn |
| "No timer on what she authored" against the clean-up rule | Aria's seat against data | For stores she authors, the stated clean-up is a size bound, a question to her at the bound and an archive she can read |
| Cycle logs as events | Aria's seat against data | Not copied. One index row per file (path, goal id, time, hash) |
| Row-level security for scopes | Security against data | Only after DA-7, written into S-180. Scope columns stay on session rows (Z-15) |
| Removals to save tokens (S-225, S-229, S-238, S-169, S-170) | Adopter against Aria's seat | Withdrawn by the adopter: deferred loading (S-271) gives the saving and withdraws nothing |
| Moving her soul and identity files into a template | Adopter against Aria's seat | Withdrawn by the adopter (U-4 as amended) |
| Personal by origin, and work instructions given in chat | Aria's seat against the lead and data | B-65 is Najia's. The council's condition on any choice: the notice file (A-2) exists first, and Najia can reclass a row |
| The socket proxy | Security and adopter against the lead | Recommendation to Najia changes: detach it in the S-148 recreate unless she uses the dashboard's restart buttons (B-21). In the product it becomes an optional profile |

## 6. For Najia (class O and F, and the parts the seats marked "conflicts with D-0")

Nothing here is executed without her word. "R" is the council's recommendation.

| Needed for | Item | R |
|---|---|---|
| First deploy | One encrypted copy of the secret set, off the disk, made by her; no agent reads that file (security seat's condition for the first wave) | Do it before the first deploy |
| Now | Z-40: refuse a request from sandbox code that carries the API's key headers or the key query parameter, with a reason that names her API tools; every other request is answered as today. Measured in round 2: 70 sandbox runs in four days, 4 called the API, none carried a key, all four were answered 404, so the refusal takes nothing she does today | Refuse now, unanimous |
| Allowance | Z-50: may she draw ahead on her own share for the rest of a day; confirm which jobs are charged to her share | Yes; her share = `work_cycle`, her delegations, her own schedule |
| S-148 window | B-10 login design; Z-41 how she reaches the dashboard and why the October login was reverted; Z-42 whether keys are her own values and whether any was typed on a device she does not control; B-18 rotation; B-19 fail closed; B-21 socket proxy; Z-43 observer session for her browser tool; B-11 which ports must be reachable from other machines | Option a throughout; rotation in the same window; observer session yes |
| Publication | B-12 what may be public (three seats: code and curated souvenirs from one include list; adopter: code only, souvenirs from a second repository); B-14 and Z-06 the first push | b; push deployed fixes only, after a clean scan |
| Privacy | B-59 excerpts of her conversations kept and classed personal; B-65 personal by origin; B-20 part c, personal classes never leave the machine; Z-53 preferences she states; B-73 records of public readers end after 12 months; Z-44 her holds and their size; B-60 the first purge on this host | a on each; holds yes with a size bound |
| Operations | B-17 FileVault (cost: after a power cut nothing runs until the password is typed at the Mac); B-61 pruning the NAS copies, after the first proven restore; Z-45 who holds the backup key; Z-46 whether the API may refuse to start on a failed schema step; B-88 Colima at the rehearsed rebuild; B-90 one maintenance window, her date; B-103 Docker VM to 3 GiB; B-89 a second machine for restore drills; B-106 the 512 MiB limit of the API container | a on each. Until Z-46 is answered the API keeps starting and reports the failure visibly |
| Telling her | B-49 daily digest by e-mail beside the badge; B-104 e-mail as the alert channel | b; a |
| Aria | B-141 the written list of what she may do without asking; B-142 notes-to-self as versioned rows, built after S-148 and S-220; Z-49 how soon a proposal is looked at, and which parked goals are a final no; Z-51 "the board is never empty" beside "do not re-create a parked subject"; Z-52 what `HEARTBEAT.md` is for once it is not read every cycle; B-36 one review of the 73 parked goals and 26 proposals | a; a |
| Product | Z-47 whether adoption by others is a goal, whether another instance starts with the work cycle running and may carry the same name and identity files; B-72 guests, later; B-91 platform terms recorded now | — |
| Facts | B-110 which phone and browser, which pages | Assumed: Safari on iPhone, both themes, memory and chat |

## 7. The first wave, as resolved

**Method.** Sub-agents work in separate clones without a remote (Z-01), one ticket per agent, tickets of
one package in sequence in the same clone. The hash of the live `.git/hooks` and `.git/config` is
recorded now and compared before the fast-forward. Integration, the host suite with explicit paths, the
architecture check, a defect review and a security review of the combined diff by agents that wrote
none of it, the 3.13 run of Z-02, then a tag; the deployed commit is the tagged one.

**Content, in four batches.** Three cycles of hers are read between batches (Z-19).

| Batch | Tickets | Restart |
|---|---|---|
| 1, no schema change | S-282 lock timeout and visible failure in `ensure_schema()` · S-144 with A-11 (no write answers "ok" when nothing was stored; the same defect in the goal routes) · S-145 · S-150 · S-151 with Z-21 · S-152 with Z-20 and Z-38 · S-167 first part (delegation returns the answer) with S-281; the cap ships switched off · S-216 · S-236 · S-250 · S-277 with A-1 and A-2 (the notice file and the correction) · A-7 correction of `HEARTBEAT.md` | `aria-api`, `aria-engine` |
| 2, additive schema | S-166 with Z-24 · S-153 (no unique index) · S-158 with Z-23, Z-37 and A-13 · S-181a · A-3 | `aria-api`, `aria-engine` |
| 3, the allowance | S-146 with Z-22 · S-147 with Z-27 and the line of S-276 in her prompt | `aria-api`, `aria-engine` |
| 4, pages and documents | S-182, S-183, S-185, S-187 · S-194, S-195 widened, S-196, U-13, the README status sentence (Z-08), L-6 | `aria-web` |

Out of the first wave after the vote: S-253 (the difference goes to Najia first), S-251 and S-252 (with
S-210, so the allowance diff carries no other gateway change), the cap of S-167 (switched on only after
S-281 has returned a whole result to her), every purge except the expired working-memory rows of S-158,
which are exported first.

**Conditions, from the four ballots.** Each is checked and recorded in the programme log.

1. *Before any edit to the live tree.* Last night's NAS files pass `gzip -t` and end with the
   dump-complete line. A fresh local dump in custom format that `pg_restore --list` reads, a git bundle
   of the local commits and an archive of `aria_memories/` and today's folder, all outside the working
   tree. `git worktree list` shows one entry. The encrypted copy of the secret set (section 6).
2. *Tickets.* S-147 exists as a file with its storage section. S-153 and S-167 are in the form after
   rule 0. Every ticket of the wave carries "what this changes for Aria".
3. *The combined diff* touches no compose file, Traefik template, Dockerfile, launchd file, lock file,
   soul or identity file. Every added column is nullable or has a server default; nothing is dropped,
   renamed or rewritten, so the code at the rollback tag still inserts into every table. Every new table
   or column is created on an empty database by `ensure_schema()` alone. No name is added to
   `.env.example` unless a compose `environment:` block passes it. No new path for which the web proxy
   sends the admin key, no new `innerHTML` with server data. No typed daily limit and no typed host name
   in new code.
4. *Prompts.* Every string the wave puts into a prompt (hand-off rows, delegate answers, the truncation
   notice, the allowance line, the notice file) is written by the server or labelled as data; a test
   shows that content cannot produce the notice marker.
5. *Allowance.* Shares of the reported limit, tested at 50 and at 1,000. A refusal for lack of allowance
   is confirmed by the provider's counter. An error falls back to today's behaviour and never refuses
   the operator's chat. One catalog value switches enforcement off (the catalog is re-read within five
   minutes, no restart). The line "left today, used by this cycle, next refill" is in the prompt of her
   first cycle. The gateway's count is compared with the usage rows each day of the first week. S-146 is
   in no restart without S-147.
6. *Tests.* Explicit paths only; nothing opens `localhost:8000`; apart from the read-only verification
   queries, no test, sub-agent or check connects to the production database.
7. *Deploy.* Outside 17:30 to 19:00 UTC, no job running, `aria-api` before `aria-engine`, rollback tag
   set. Afterwards: restart counts unchanged, the start-up log states how many schema statements ran and
   that none failed, the data seat's ten queries, the Telegram routes reported as not mounted, the
   isolated agents in `agent_state` equal to those of `AGENTS.md`, the notice present in the stored
   prompt of her first cycle, 0 semantic rows from today's `reviews/`, `council/` and `sprint/`.
8. *Nothing is pushed.*

## 8. Round 2

Each seat answers in at most 25 lines: SIGN, or CONTEST with the item and the smallest change. A
contested item returns to Najia with both positions. Three questions are put to named seats:

1. **Security seat.** Condition 1 ends with a step only Najia can do. If she is not at the keyboard,
   does the first batch wait, or does that clause move to the S-148 window, given that the wave touches
   no secret and no compose file?
2. **Data seat.** The expired working-memory rows of S-158 (about 206) are deleted in batch 2 after an
   export, before any restore drill exists. Is the export enough for this one purge?
3. **Aria's seat.** The cap of S-167 ships switched off, and is switched on by a catalog value after
   S-281 has returned a whole result to her. Is "used by her once, successfully" the right test, or
   should the switch be hers?

## 9. Round 2 — signed (2026-12-18, 17:49 to 18:10 UTC)

All four seats signed with reservations (`SIGNOFF-1-aria.md`, `SIGNOFF-2-cybersecurity.md`,
`SIGNOFF-3-data-architecture.md`, `SIGNOFF-4-adopter.md`). No seat contests a decision. The lead accepts
every change below; where this section and an earlier one differ, this section wins.

**Section 3 is decided.** B-35, B-60, B-03, B-111 and B-114 are accepted by all four seats, with these
readings: for B-35 the test is "the count of completed goals is equal before and after the step" (it
moves every day; 831 at 17:50 UTC), the second mark means that no check existed then and is no finding
against the work, and the rule that selects the 110 rows is instance data applied as an operator step.
For B-60 the notice reaches her seven days before a purge, with its date, the number of sessions and the
way to place a hold, and says that purged rows stay in older backup sets until those expire. For B-111
the list states how many sessions it hides.

**Corrections to earlier sections**

| Item | Correction | From |
|---|---|---|
| B-40 with S-236 | "Any id of `models.yaml`" was too wide: one catalog entry is of the paid tier, and the gateway's spend cap filters only fallbacks, not a model named in the call. S-236 accepts the ids that support tool calling and are not of the paid tier, derived from the catalog (today `trinity` and `trinity_backup`); any other id is refused with the reason and the valid ids. Whether she may name the paid model is Najia's decision | Aria's seat |
| Question 3, the cap of S-167 | The setting is a list of tool names, empty at deploy: nothing is cut. Seven days after batch 1 she is shown the count of oversized results by tool and names the tools to cap; the operator sets what she named and she can take a tool off again; no answer means no cap. The path from a cut result to the whole one is proved by a test before batch 1. A cap against her answer goes to Najia with the observed harm | Aria's seat |
| Z-40 with C-1 | The fact in sections 1 and 6 was wrong. Measured by the security seat: 70 sandbox runs in four days; 4 call the API host, all on 12-18 in one delegated session; none carries the API's key header; all four were answered 404. So the refusal applies only to a request from the sandbox that carries the API's key headers or the key query parameter, whatever the value: that is the whole path around the consent gate, and 0 of 70 runs would have met it. Any other request is answered as today. The recommendation "now" stands; the decision is Najia's | Security |
| Question 1, the encrypted copy of the secret set | The first batch does not wait for it: the wave reads no secret, changes no compose file and recreates no container. It is Najia's first action at the keyboard and a hard gate before the first step that recreates a container, edits `.env` or rotates a key. Until then, for each batch: container ids and creation times equal before and after; size, mode and modification time of `stacks/brain/.env` equal before and after | Security |
| Question 2, the purge of S-158 | The export is enough for this one purge and this table only: each line is the full row, the delete takes only the ids just written, and without a file nothing is deleted. No other purge borrows this exception | Data |
| DA-7 | Roles are created by the database bootstrap that runs as the cluster owner (the init script on an empty database, one operator step on this host). `ensure_schema()` never creates or alters a role. S-148 never waits for the roles | Data, security |
| DA-5 | It carries the result-cache part of C-13 only; the other three parts stay open under C-13 | Data |
| B-120 | As a template without home path, user name or NAS address, beside a systemd timer (U-7) | Adopter |
| B-81, B-82 | The replacement images build on amd64 and arm64, checked in U-9 | Adopter |

**Added to the conditions of the first wave (section 7)**

1. *Backups.* The custom-format dump is taken again within two hours before the fast-forward of each
   batch. Dump, bundle and archive lie in one local folder of mode 700 that no sync client covers and
   are not copied off this disk in clear.
2. *Live tree.* The tagged commit adds no path the live tree ignores:
   `git diff --name-only --diff-filter=A HEAD <tag> | git check-ignore --stdin` prints nothing. The
   fast-forward is `git merge --ff-only --no-overwrite-ignore <tag>`; a rollback is
   `git reset --keep <tag>`. `clean`, `stash`, `checkout -f` and `reset --hard` are never run there.
3. *Clones.* `git remote -v` prints nothing in each clone. The lead runs no git command inside a
   sub-agent's clone and takes its branch with `git fetch <path>` from the lead's own clone. A sub-agent
   reads its ticket from a copy the lead provides, not from the live tree. The combined diff adds no
   file under `aria_souvenirs/` and no sentence that describes a weakness still open on this host. No
   compose command, direct or through `make`, is ever run from a clone: the compose file has no project
   name, so it would address the production stack. A Makefile edit is checked with `make -n` only.
4. *Schema.* No constraint is added to an existing table; a rule such as "a note is required when
   rejecting" is enforced in the route. No `pg_dump` is running at a restart that carries schema
   statements. One API process during the wave; the purge of S-158 takes an advisory lock.
5. *Allowance.* The off switch, the shares and the reserves are read with `load_catalog()` at each
   decision (the gateway keeps its own copy of the catalog, loaded once). A third test beside 50 and
   1,000: no key, a placeholder key or an answer without the counter gives "unknown" and refuses
   nothing. Each refusal is a usage row that holds the provider's counter as read. "Room" is the cost of
   one average cycle computed from her rows; unused allowance carries over until the UTC reset. Classes
   and reserves are named by role; no person's name in code, catalog keys or schema names. The edit of
   the `work_cycle` job text for B-04 ships in batch 3 with the allowance.
6. *Isolation and publishing.* The tool names held by the isolated publisher are equal before and after
   each batch. After the first social chain that follows batch 1, every row published since the restart
   has an author that is a registered agent other than the sender, or nothing was published and the
   report gives the reason.
7. *Notice.* Every change to a manifest or a job text has one line in the batch's notice, with the old
   and the new sentence; each job-text edit keeps a reverse patch. The notice file is instance material:
   not tracked, not writable by her, and with the file absent a scheduled prompt equals one built without
   the feature. After batch 1 the three copies of `HEARTBEAT.md` have one hash.
8. *After a batch.* The three cycles read are cycles that completed a model call. The data seat's ten
   queries are run by batch: 3 and 8 after batch 1; 1, 2, 4, 5, 6, 9 and 10 after batch 2; 3 after
   batch 3. Baselines at 17:50 UTC: 0 failed schema steps at the last start, 17 enabled jobs, 1 isolated
   agent, 0 invalid indexes, 0 semantic rows from today's folder.
9. *The 3.13 run* starts from an empty environment plus the dummy values, prints the path of an imported
   module (it lies in the copy), and the copy is deleted afterwards.
10. *Documents.* The bare `pytest tests/` is in no make target and no document. `DEPLOYMENT.md` names no
    host address, account or key path. In both first-run scripts a typed key replaces the placeholder;
    the adopter's check that the example key line be empty is withdrawn.

**Status.** The council's validation is complete. Execution of the first wave starts when its tickets
are written; class O and F items wait for Najia (section 6, with the correction of Z-40 above).
