# Council ballot — round 1.5 (2026-12-18)

Every open question that the reviews, the board and the tickets addressed to Najia, deduplicated, with
the options and the lead's proposed default. Najia's instruction (15:49 UTC): where the council reaches
agreement on a question she has not already answered, the agreement stands as the decision.

## Rules

- **Classes.** `D` decided by Najia today: listed for reference, not voted. `V` vote: agreement binds.
  `O` owner: the council records a recommendation; execution waits for Najia, because the item is
  irreversible, can lock her out, needs a secret, money or a legal acceptance, or is about what of her
  own life is private or public. `F` fact only Najia knows: seats state the assumption the work uses
  until she answers.
- **Voting.** Each seat answers every item with an option letter, `ABSTAIN` (outside the seat's
  competence) or `OBJECT` with the change that would lift the objection, and at most one line of reason.
- **Agreement.** An item is decided when at least three seats vote and all voting seats choose the same
  option. A security objection (cybersecurity seat) or a data-loss objection (data seat) blocks the item
  until it is answered. An objection from Aria's seat on an item that changes her daily loop must be
  answered in the resolution with what is done about it; it cannot remove an operator-only gate.
  Split items come back in round 2 with a compromise from the lead; items still split go to Najia.
- **Inputs that are not voted:** the six hard constraints, and Najia's statements of today (class `D`).

## D — Decided by Najia on 2026-12-18 (reference)

| # | Decision |
|---|---|
| D-0 | **Aria is autonomous and stays autonomous. This comes first. Tools are built for her afterwards, in service of that.** A tool is something she may use, not something that drives her |
| D-11 | Sprint 12 gives Aria more options and more capability. Nothing she can do today is removed unless replaced by something that does at least as much. A restriction needs an observed harm, proportion, a reason she can read and a path to earn it back. The December gates stay; no new veto is added |
| D-1 | Everything is open source and free, under licences that allow commercial use |
| D-2 | Modular, one source of truth, nothing hardcoded: code, UI, documents, skills |
| D-3 | Every store states its retention and clean-up (rows, graph entities, vectors, files) |
| D-4 | Every model call goes through the LiteLLM proxy, the mandatory gateway for logging and routing |
| D-5 | Small local work stays local on Metal: embeddings and sentiment. The local model server is kept |
| D-6 | This server is the whole harness; reasoning runs on the free OpenRouter tier today; providers are pluggable through the proxy |
| D-7 | The tool protocol is Aria's own (manifests, registry, `api_client`); it is not replaced by MCP |
| D-8 | Proper ticketing for Aria's work is the most important item; attribution and hand-off to sub-agents |
| D-9 | An automated advisory watch for her stack, in her layers, with a clean-up rule |
| D-10 | The council's agreement binds where she has not spoken; then the programme is executed by sub-agents, in production |

## A — Quota and the work cycle

| # | Cl | Question | Options | Lead's default |
|---|---|---|---|---|
| B-01 | V | How her work is paced inside 1,000 requests a day | a) an allowance refilled through the day, shown to her in every cycle and hers to spend; a cycle starts when it has room (minimum interval 15 min); no iteration cap added on her turns; b) a fixed 30 min clock with iteration caps; c) as today (the quota ends around 14:00 UTC and nothing runs until the next day) | a |
| B-02 | V | The two protected reserves | a) Najia's chat 100, the jobs Najia asked for 200 (social chain 50, other scheduled jobs 150); the remaining 700 are Aria's allowance; unused reserves flow to her late in the UTC day; b) other numbers (give them); c) no reserves | a |
| B-03 | V | Time of the social chain | a) stays 17:40–18:45 UTC behind its reserve; b) moves to just after the 00:00 UTC reset | a |
| B-04 | V | Delegation | a) her choice for each step: do it herself, delegate and wait as today, or queue it for the executor and continue; b) always delegate; c) never | a |
| B-05 | V | 200 tool schemas on every call (69 used in three days) | a) deferred loading: she carries the tools she has used recently and can pull any other on demand; nothing is removed from her; b) a fixed smaller profile per job; c) all 200 always | a |
| B-06 | V | Mind files on every call | a) the rules always; the reference parts reachable on demand by tool; identity files untouched; with a reverse patch; b) everything always | a |
| B-07 | V | Reasoning setting for scheduled work | a) provider default as today; b) reduced on one job for a week, then decide on data; c) off | b |
| B-08 | V | Model timeout once the gateway reads the catalog | a) write today's effective 120 s into the catalog (no behaviour change), test 180 s for scheduled work later; b) 300 s as the catalog says today | a |

## B — Access, exposure, secrets

| # | Cl | Question | Options | Lead's default |
|---|---|---|---|---|
| B-10 | O | Dashboard login (S-148) | a) passphrase with a long-lived cookie, HTTPS only, port 5050 bound to localhost, shipped inactive until Najia sets the passphrase; b) no login, reachable only on localhost or through her VPN; c) the October design | a |
| B-11 | F | Which published ports must be reachable from other machines: 8000, 5050, 8081 | — | Assume none; only 443 through Traefik |
| B-12 | O | What may be public in the repository | a) code only; b) code and curated souvenirs; c) as today | b; no history rewrite without her word |
| B-13 | V | Untrack the 19 files under `aria_memories/` locally (they stay on disk) | a) yes; b) no | a |
| B-14 | O | Push anything to the public remote before the dashboard is closed | a) nothing; b) code only, today's folder held; c) everything | b |
| B-15 | V | LAN addresses and key paths leave tracked documents | a) yes; b) no | a |
| B-16 | V | Najia's proposal: secrets out of `.env` | a) a password-manager container now, full migration; b) the lead's order: close the leaks, one accessor with file secrets, SOPS and age, encrypted NAS backups, rotation, OpenBao only as an optional provider later; migration in a maintenance window after a rehearsed cold start; c) other (say which) | b |
| B-17 | O | FileVault on the host | a) on; b) off | Recommend a |
| B-18 | O | Rotation of keys that were printed in pages (needs Najia to edit `.env`) | a) right after S-148; b) later | a |
| B-19 | V | `ARIA_ENV=production` so that authentication fails closed | a) set at the next restart after a check of both keys; b) after a rehearsal | a |
| B-20 | V | Recalled memories in prompts sent to free third-party models | a) as today; b) only with the provider's no-training filter, after measuring how many free models remain; c) personal classes never leave the machine | b now, c with S-175 |
| B-21 | F | Are the restart buttons of the dashboard used (they are the only reason for the socket proxy) | — | Assume not used; keep the proxy until asked |

## C — Work tracking

| # | Cl | Question | Options | Lead's default |
|---|---|---|---|---|
| B-30 | V | Build the ticket module in-house as designed in the synthesis, no tracker product | a) yes; b) adopt a product | a |
| B-31 | V | Who closes a ticket | a) Aria closes her tickets; a check, when one exists, reports to her before the close is final; both marks are recorded (met according to Aria, verified by a check); only a claim that a change is live needs the check or the operator; b) the server decides when a ticket may close | a |
| B-32 | V | Who orders the work | a) Aria, in every cycle and in her planning; the executor only runs assignments she queued; b) a dispatcher by priority and age | a |
| B-33 | V | The register of rejected ideas | a) it informs: an exact re-submission returns the earlier decision and its reason; a similar idea is accepted and shown to the operator as similar; she may appeal once with new evidence; b) it blocks re-creation | a |
| B-34 | V | Najia's own sprint tickets | a) linked from the board first, same board later; b) same board now; c) stay as files | a |
| B-35 | V | The 828 completed goals carry no evidence | a) relabel "closed, legacy"; b) leave as done | a |
| B-36 | O | The 73 parked goals and 26 waiting proposals | a) Najia reviews them once in the new Inbox with bulk actions; b) close everything older than a date | a |
| B-37 | V | The Python heartbeat loop also edits goals | a) stop it; b) share the claim | a |
| B-38 | V | `hourly_goals` and the task queue (0 and 34 dead rows; her usage to be confirmed from telemetry) | a) retire their tools and page only if she has not used them for 30 days, tables kept; b) keep | a |
| B-39 | V | Three registered tools call routes that do not exist (`add_subtask`, `complete_subtask`, `sprint_create`) | a) make them work; b) withdraw them until the ticket module provides the same; c) leave them failing | a where it is small, otherwise an answer that says what to use instead |
| B-40 | V | The `model` argument of delegation (fails 22 of 22) | a) repair it: any id of `models.yaml` is accepted, an unknown id is answered with the valid ones; b) remove it | a |
| B-41 | V | "Close as is" with unverified criteria | a) operator only, with a reason; b) never | a |
| B-42 | V | Work in progress | a) one running ticket per agent, enforced; b) no limit | a |
| B-43 | V | Cost of a ticket | a) she sees the requests spent on each ticket and gets a notice at a threshold she can set; b) a ticket returns to planning automatically after 40 requests | a |
| B-44 | V | Where consent requests live | a) as tickets waiting in the operator's inbox; b) the memory key as today | a |
| B-45 | V | Who executes an approved proposal | a) the developer session for code; an agent only for categories with a registered tool that does it; b) always the developer session | a |
| B-46 | V | A forge for pull-request review | a) not now; b) Gitea now | a |
| B-47 | V | Personal tickets | a) a visibility flag, default private for tickets Najia creates; b) everything not technical is private by default | a |
| B-48 | V | An operator's decision on a proposal carries a note | a) required on reject, optional on approve; b) optional | a |
| B-49 | O | How Najia is told that something needs her | a) dashboard badge only; b) plus a daily digest by e-mail; c) plus an immediate message for high-impact approvals | b |

## D — Memory

| # | Cl | Question | Options | Lead's default |
|---|---|---|---|---|
| B-50 | V | The 26.7k exact-duplicate semantic rows | a) delete once, after the evaluation set exists, with a verified backup and an export of the removed ids and contents; b) keep, hide at read time | a |
| B-51 | V | Memories that assert rejected or false things | a) mark as superseded with a pointer to the correction, keep; b) delete | a |
| B-52 | V | The correction for Aria | a) ingest the December and today's souvenirs and add one short first-person correction at high importance; b) only a short correction; c) only the souvenirs | a |
| B-53 | V | Recall for scheduled and delegated work | a) query built from the ticket or goal, no archive recall; none for isolated agents; b) no recall at all for scheduled work; c) as today | a |
| B-54 | V | Home of the control keys until tickets replace them | a) key-value memory, named in the contract; b) working memory | a |
| B-55 | V | Aria stores and retracts memories herself | a) yes, with provenance, a daily limit, retract marks and never deletes; b) no | a |
| B-56 | V | Consolidation that writes template rows and tier files | a) stop until designed; b) repair with model calls now | a |
| B-57 | V | The unused 1536-dimension chat embedding columns (0 of 1,892 live rows filled) and their four empty indexes | a) drop; b) align to 768 and keep; c) leave | a |
| B-58 | V | `tasks/lessons.md` searchable by Aria | a) yes, indexed like a souvenir; b) no | a |
| B-59 | O | Excerpts of Najia's conversations in semantic memory (1,488 rows) | a) keep, classed personal, never recalled for public-facing agents; b) remove | a |
| B-60 | V | Retention of transcripts and telemetry in the live database (NAS copies untouched) | a) cron and delegated transcripts 30 days, interactive kept, telemetry 12 months, sentiment rows 90 days; b) keep everything | a |
| B-61 | O | Existing NAS copies | a) keep 30 daily and 12 monthly, prune the rest; b) keep all | a |
| B-62 | V | The three unmarked consent keys | a) mark VOID like the other two; b) leave | a |
| B-63 | V | Tier files with no reader, and 872 patch files in her workspace | a) she is asked first, through a ticket she can answer; one archive, nothing deleted; the brain stops writing tiers; b) leave | a |
| B-64 | V | "What did she learn this week" | a) a digest; approval only for memories classed personal; b) approve each fact | a |
| B-65 | O | Which memories are personal by default | a) rows from Najia's interactive chats; b) anything naming a person; c) only items she marks | a |

## E — Privacy and other people

| # | Cl | Question | Options | Lead's default |
|---|---|---|---|---|
| B-70 | V | Sensitivity classes | a) public, internal, personal, secret; b) fewer | a |
| B-71 | V | Private session, first version | a) hard delete at the end; b) wait for a table excluded from backups | a |
| B-72 | O | Who else may talk to Aria | a) nobody; b) guests through a restricted agent with a small memory, one Aria; c) household members with full private memory | b, later |
| B-73 | V | Records of public readers | a) handle and topic for 12 months, deleted on request; b) indefinitely; c) none | a |

## F — Stack, licences, runtime

| # | Cl | Question | Options | Lead's default |
|---|---|---|---|---|
| B-80 | V | Licence allow-list | a) permissive only; b) permissive, plus LGPL and MPL for unmodified libraries | b |
| B-81 | V | The browser image (SSPL or commercial) | a) replace by Aria's own Chromium service; b) keep | a |
| B-82 | V | The proxy image contains an unused proprietary package | a) Aria's own image from the MIT wheel, if the rehearsal shows it starts; b) official image | a |
| B-83 | V | GraphQL (reachable advisory, no caller) | a) remove; b) patch and keep | a |
| B-84 | V | Schema steps | a) numbered steps with a version table inside `ensure_schema()`; b) Alembic | a |
| B-85 | V | Python | a) images to 3.14 at the first rehearsed rebuild; b) host tests to 3.13 | a |
| B-86 | V | Unused profiles: Prometheus, Grafana, Jaeger, pgAdmin, tor | a) delete; b) keep | a |
| B-87 | V | The brain container | a) stop its duplicate duties now, retire it at the next window; b) repair and keep | a |
| B-88 | O | Container runtime | a) stay on Docker Desktop now, move to Colima at the rehearsed rebuild; b) stay | a |
| B-89 | F | Is there a second machine for rehearsals | — | Assume none; rehearse in a stop window |
| B-90 | O | Maintenance windows (VM memory, Postgres, proxy, host updates) | a) one window after a verified backup, date chosen by Najia; b) several | a |
| B-91 | O | Platform terms if Aria becomes commercial | a) record now, decide per platform before any offer; b) act now | a |
| B-92 | V | Advisory watch | a) 90 days retention, operator-only status, weekly triage by `devops` later; b) other | a |
| B-93 | V | When the dashboard edits a model or an agent | a) the file is the source and the table a projection that is always overwritten; b) the table wins | a |
| B-94 | V | Init SQL files | a) reduce to schemas and extensions; b) keep as they are | a |

## G — Local models, RAM, observability

| # | Cl | Question | Options | Lead's default |
|---|---|---|---|---|
| B-100 | V | Local sentiment (stays local, D-5) | a) the 4B model always loaded as today; b) the embedding classifier, repaired and calibrated against stored labels, with the smallest adequate MLX model as fallback | b |
| B-101 | V | Which messages get a sentiment score (indication: 22 of 3,641 scored rows of the last week come from interactive sessions; most rows cannot be attributed) | a) every stored message as today; b) only messages written by a person | b |
| B-102 | V | Embeddings runtime | a) stay as served today (Metal through Ollama) until a parity test proves another runtime gives the same vectors; b) move to MLX and re-embed | a |
| B-103 | O | Docker VM to 3 GiB with 2 GiB swap | a) in the window, after the sentiment model is right-sized; b) not | a |
| B-104 | O | Push channel for alerts | a) e-mail; b) ntfy; c) dashboard only | a |
| B-105 | V | Monitoring | a) a one-minute host collector, one table with retention, one page, one digest tool; b) Prometheus and Grafana again | a |
| B-106 | F | Is the 512 MiB limit of the API container intended (the compose default is 1g) | — | Assume intended until the VM grows |

## H — UX and documents

| # | Cl | Question | Options | Lead's default |
|---|---|---|---|---|
| B-110 | F | Which phone and browser; is the light theme in daily use; which pages are used often | — | Assume Safari on iPhone, both themes, memory and chat pages |
| B-111 | V | Delegated and scheduled sessions in the chat list | a) hidden by default with a toggle; b) shown | a |
| B-112 | V | Retired documents | a) `docs/archive/`, not ingested into memory; b) the souvenir folder | a |
| B-113 | V | `ORCHESTRATION.md` and `AWAKENING.md` (required at boot, loaded nowhere, stale) | a) reduce to a few correct lines; b) drop from the boot check; c) leave | a |
| B-114 | V | `prompts/rpg/*.md` (declared as system prompts, read by nothing) | a) stop naming them; b) wire them in | a |
| B-115 | V | `HEARTBEAT.md` under the drift test | a) yes; b) no | a |
| B-116 | V | Makefile compose targets | a) repair them with the real compose file and make `up` refuse while a stack is already running; b) remove them | a |
| B-117 | V | "Ask Aria" in the sprint prompt | a) read her state first; at most one batched question per session; b) as today | a |
| B-118 | V | A read-only MCP facade for outside assistants | a) not now; b) build | a |
| B-119 | V | Stale workspace directories | a) archived only after she is asked and does not object, nothing deleted; b) no | a |
| B-120 | V | The daily-backup launchd file tracked in the repository | a) yes; b) no | a |

## I — Tools for Aria (decision D-0)

| # | Cl | Question | Options | Lead's default |
|---|---|---|---|---|
| B-130 | V | Autonomy check on every ticket: it states what it changes for her; no tool is withdrawn before a tested mapping exists and her usage has moved | a) yes, as a gate; b) no | a |
| B-131 | V | Her own schedule: recurring tickets and wake-ups she creates, honoured within her allowance, without touching the operator's `cron_jobs.yaml` | a) yes; b) no | a |
| B-132 | V | Patches she can test: a read-only snapshot of the source in the sandbox, `propose_patch` carrying the test result, merge by the operator | a) yes; b) no | a |
| B-133 | V | Verification as a service: a check she calls, or that runs at close and reports before the close is final | a) yes; b) no | a |
| B-134 | V | A channel to the operator for questions that are not proposals, with answers, reasons and expected timing in her next packet | a) yes; b) no | a |
| B-135 | V | Lessons that accumulate from ticket events without a model call, plus one weekly reflection (her own request) | a) yes; b) no | a |
| B-136 | V | Queued delegation: she assigns a ticket to a specialist and continues; the result comes back to her as an event with the answer and file paths; the full transcript stays readable on demand | a) yes; b) no | a |
| B-137 | V | Her allowance is visible and adjustable by her: she may hold requests back for a larger task | a) yes; b) visible only | a |
| B-138 | V | A first-person change notice after every deploy, which she can answer | a) yes; b) no | a |
| B-139 | V | Before a tool is built for her she is asked what she needs (one batched question), and after it ships her usage decides whether it stays | a) yes; b) no | a |
| B-140 | V | Reading the rest: range reads on files and source, and the full result on demand, exist before any cap on tool results applies | a) yes, as a gate for S-167; b) no | a |
| B-141 | O | A written list of what she may do without asking, with measured conditions under which Najia widens it | a) yes; b) no | a |
| B-142 | O | A bounded page of notes-to-self that she writes and that is loaded into her own prompt, separate from the immutable soul and identity files | a) yes; b) no; c) later | For Najia |

## Z — Proposals from round 1

From the four seat reports and the lead's file. For section Z a seat lists only the items it would
`AMEND` or `REJECT` (with one line); an item nobody amends or rejects is accepted.

### Z1 — Method and gates

| # | Cl | Proposal | From | Lead's view |
|---|---|---|---|---|
| Z-01 | V | Sub-agents work in separate clones without a remote, not in worktrees that share `.git`; a hash of the live tree's `.git/hooks` and `.git/config` is recorded and compared before each git command there | Security | Accept |
| Z-02 | V | Before the live tree changes, the integration tree's unit tests also run under the containers' Python 3.13 (a copy inside `aria-engine`), not only on the host's 3.14 | Security, lead | Accept |
| Z-03 | V | Before wave 1: last night's NAS copy verified and a fresh local dump taken | Security, data | Accept |
| Z-04 | V | `ensure_schema()` gets a lock timeout and a visible failure before any restart that carries DDL | Data | Accept, in wave 1 |
| Z-05 | V | Order of the first restarts | Data, lead | a) no-DDL tickets first, DDL tickets after Z-04, the allowance (S-146 with S-147) only after S-166 has run for some days; b) the same two batches today and the allowance as soon as it is implemented and reviewed, tuned afterwards on S-166's data; c) one batch. Lead: b |
| Z-06 | O | Nothing is pushed before a secret scan is clean, the first five items of the security order are deployed and the keys rotated; today's folder gets a redaction pass before any commit | Security, adopter | Accept |
| Z-07 | V | Today's `reviews/`, `council/` and `sprint/` folders stay out of Aria's memory until the open findings are closed; the souvenir, the index and a short first-person correction may be ingested | Security | Accept |
| Z-08 | V | No invitation to users while a default install is an open dashboard: the README states today's status in one sentence; no new operator feature is announced | Adopter | Accept |
| Z-09 | V | Nothing that adds scheduled requests ships before new instances start with autonomy off and the budget is read from the provider | Adopter | Accept |
| Z-10 | V | Numbered schema steps (S-207) before the ticket module, the duplicate removal, the unique index, the scope columns and every drop | Data | Accept |
| Z-11 | V | Caller identity (S-220) before the ticket module, scope columns, the recall log and cost per ticket | Data, security | Accept |
| Z-12 | V | The retrieval evaluation set (S-165) before anything that changes what search returns | Data | Accept |
| Z-13 | V | The pgvector upgrade (S-209) before the duplicate delete, or the index is rebuilt around the delete | Data | Accept |
| Z-14 | V | One `runs` table for tickets, scheduled jobs and delegations, instead of a ticket-only run table | Data | Accept |
| Z-15 | V | Scope columns on session rows, not on message tables | Data | Accept |
| Z-16 | V | The proxy ticket names which usage table is the record and sets retention for the proxy's 289 MB spend log | Data | Accept |
| Z-17 | V | Catalog pattern: one file per module for what the operator writes; tables for what the system produces; tables with history for what Aria authors; projections always overwritten from the file; one registry route listing every catalog | Data | Accept |
| Z-18 | V | The ticket skill does not replace her tools before the capability mapping is tested and every row marked "less" is closed; the executor does not ship before she can queue, pin, pause and take a ticket herself and the operator channel is live; retiring or deferring a tool has no date: 30 days without a call, or her word | Aria's seat | Accept |
| Z-19 | V | A deploy note for every wave: the production checkout changes only inside the deploy window; `aria-api` restarts before `aria-engine`; job texts arrive at those restarts; both runtime copies of `HEARTBEAT.md` are replaced by hand when the source changes; a first-person notice to her | Aria's seat | Accept |

### Z2 — Changes to tickets

| # | Cl | Proposal | From | Lead's view |
|---|---|---|---|---|
| Z-20 | V | S-152 before merge: an unidentified caller is refused; the web proxy strips the agent header from outside requests; link and community fields come from the draft; profile and community text are covered. Authorship is bound to the engine's signed identity when S-220 exists | Security | Accept |
| Z-21 | V | S-151: the context-compression summary is a fifth channel and is covered; the agent update route keeps the `isolated` flag; the sync does not skip that flag on rows marked app-managed | Security, data | Accept |
| Z-22 | V | S-146: quota detected by status code and marker; a restored deadline is bounded; a way to clear it | Security | Accept |
| Z-23 | V | S-158: job output placed into prompts is labelled as data; the clean-up never shrinks her newest checkpoint | Security, data | Accept |
| Z-24 | V | S-166: every writer sets a kind; provider error text is stored without keys; a failed column step is visible | Data, security | Accept |
| Z-25 | V | S-167: the truncation notice cannot be forged by content; range reads and a tool to read a delegate's transcript exist first | Security, data | Accept |
| Z-26 | V | The S-153 and S-167 ticket files are rewritten to the form after rule 0 before anyone executes them | Security | Accept |
| Z-27 | V | The allowance uses shares of the limit the provider reports, not a typed 1,000 | Adopter, lead | Accept |
| Z-28 | V | S-148 is more than a login: the ingress stops adding the key, the operator key is not added by path prefix, the key leaves the socket URL and the log, the API fails closed, rotation in the same window; compose defaults and a generated passphrase | Security, adopter | Accept |
| Z-29 | V | The verification service runs checks from a closed list with validated parameters; a model never supplies a command, URL, SQL or test path. Her own mark is not concerned | Security | Accept |
| Z-30 | V | Workspace git runs in a host job or a keyless container, not inside `aria-api` | Security | Accept |
| Z-31 | V | Host scripts (collector, advisory watch) hold a write-only token, not the admin key; the collector is optional; rules stay silent when a source is absent; a systemd variant | Security, adopter | Accept |
| Z-32 | V | The replacement browser service sits on its own network with an egress filter | Security | Accept |
| Z-33 | V | Binding host services to loopback (S-243) waits until reachability from containers is confirmed, and is written per platform | Security, adopter | Accept |
| Z-34 | V | The ticket module and the evaluation set ship synthetic fixtures; the migration is a no-op on an empty database | Adopter | Accept |
| Z-35 | V | Archive size: store prompt parts, or do not archive the static parts (the whole-prompt hash removes 6 of 437 copies) | Data | Accept |
| Z-36 | V | The unique index after S-153 becomes a written ticket, after schema steps and the duplicate removal | Data | Accept |
| Z-37 | V | S-158: the rows it removes are exported where she can read them; a checkpoint keeps its values; a job's hand-off is fetched by key | Aria's seat | Accept |
| Z-38 | V | S-152: `draft_id` is required in the manifests; when the publisher refuses a draft the writer may redo it the same day; the publisher's fallback question is removed only with that redo | Aria's seat | Accept |
| Z-39 | V | A call with an unknown or retired argument is answered gracefully: a read tool ignores it and says so; a write tool refuses before any effect and lists what it accepts; a retired name answers with its replacement | Aria's seat | Accept, general rule |

### Z3 — New tickets proposed by the seats

Accepted onto the board unless a seat amends or rejects. Full text in each seat's report.

| From | Items |
|---|---|
| Security | C-2, C-7, C-8, C-14 (inside S-148); C-3 security headers and content policy; C-4 secret scanning of tree and history; C-5 rotation runbook and first rotation; C-6 least privilege for API callers; C-9 audit log of operator and key actions; C-10 rate limits that hold; C-11 backups: encryption, retention, drill, secret set; C-12 hardening of the container that runs tools; C-13 tool call integrity; C-15 security contact file and an untracked operations file; SM-1 to SM-6 secrets (accessor, file secrets, encrypted source, rotation) |
| Data | D-1 restore drill as a scheduled check; D-2 one dump in custom format with a manifest; D-3 data dictionary generated; D-4 `runs` table; D-5 idempotent repeats of a call; D-6 delete policy per store; D-7 database roles per service; D-8 export of everything held about a person; D-9 data-health row and retrieval canary; D-10 constraints that exist only in init SQL |
| Adopter | U-1 one quick start that exists; U-2 a doctor command and an environment generator; U-3 safe defaults for a first run, including jobs off until enabled and a disable that survives a restart; U-4 neutral default identity and an untracked instance directory; U-5 empty curated memory for a new instance; U-6 optional local models with a visible degraded mode; U-7 portable host services; U-8 one version and upgrade notes; U-9 continuous integration on the public repository; U-10 tests cannot reach a live instance by accident; U-11 guided first conversation; U-12 uninstall and export; U-13 repair `first-run`; U-14 resources, cost and data-flow statement; U-15 to U-18 settings and secrets split, one accessor, generated secrets |
| Lead | L-1 baseline before and after; L-2 deploy calendar; L-3 quota read from the provider; L-4 sentiment only for messages a person wrote; L-5 development sessions off the home folder; L-6 "what this changes for Aria" in the ticket template; L-7 start-of-cycle packet and one-call closing write on today's goals; L-8 decided ballot items written into their tickets |
| Aria's seat | A-1 interim correction of the autumn's false beliefs, in the notice channel; A-2 an operator notice file she cannot edit, its head added to every scheduled prompt; A-3 decision note, dates and outcome on today's proposals table, and a lean list; A-5 a reader for the consent queue; A-6 the reason a job failed, shown to her; A-7 a current page of what she may do without asking (today `HEARTBEAT.md` calls scheduling changes act-then-log while they are consent-gated); A-10 graceful calls (Z-39); A-11 no write tool answers ok from process memory when the API call failed (four skills); A-13 a checkpoint that keeps its values. Ideas: her monthly say on the tools she has; a weekly list of what she could not do; adoption shown by evidence; measures about herself that she chooses; read-only timing of her own system |

### Z4 — For Najia (not voted; collected from the seats)

| # | Cl | Question | From |
|---|---|---|---|
| Z-40 | O | Raw API calls from sandbox code go around the consent gate, because the key is readable from the pages. Refuse them now with a reason that names her API tools (one rarely used path, replaced by a turn-scoped token later), or wait until S-148 removes the key from the pages | Security |
| Z-41 | F | How you reach the dashboard from other devices; whether you would install a private certificate authority or own a domain; what made you revert the login in October; who else is on your LAN and tailnet | Security |
| Z-42 | F | Whether the admin key was ever typed on a device you do not control; whether the Telegram token and the key-like string of 2026-03-08 are still valid; whether the proxy master key, database password and session secret are your own values or the compose defaults | Security |
| Z-43 | O | After the login, may her browser tool keep reading her own dashboard through an observer session, or only her API tools | Security |
| Z-44 | O | May Aria place a hold on sessions and memories she wants kept beyond the retention windows, and up to what size | Data |
| Z-45 | O | Who holds the private key of the backups, where the offline copy is, whether a second holder is wanted; what happens to the unencrypted dumps already on the NAS | Data |
| Z-46 | O | Is it acceptable that the API does not start when a required schema step fails, instead of starting with a partial schema | Data |
| Z-47 | O | Is adoption by others a goal, and for whom; which parts are product and which are your own instance | Adopter |
| Z-48 | O | Do S-152 (the publisher sends only a writer's draft) and the scope policy of S-175 (personal rows withheld from scheduled sessions) stand beside the December gates under rule 0 | Data |
| Z-49 | O | How soon a proposal or a question will be looked at, and whether that may be told to her; which of the 73 parked goals are a final no and which are "not now" | Aria's seat |
| Z-50 | O | May she draw ahead on her own allowance for the rest of a day; which of the 17 enabled jobs are charged to her allowance, which to the reserves | Aria's seat |
| Z-51 | O | "The board is never empty" with mandatory brainstorm and experiment in the job texts, beside "do not re-create a parked subject": under rule 0, is creating work in a review her decision | Aria's seat |
| Z-52 | O | Once the job texts no longer require reading it every cycle, what is `HEARTBEAT.md` for | Aria's seat |
| Z-53 | O | May she remember what you state as a preference across sessions, and under which class | Aria's seat |
