# Review 8b — Self-hosted trackers and git forges (2026-12-18)

**Verdict.** No external tracker should become the system of record for the agents' tickets: every candidate has to sit behind Aria's API (five-layer rule), so the cost of a work cycle is set by Aria's own endpoints, and no tool that fits comfortably in RAM offers workflow rules, Kanban and a maintained Gantt together under an acceptable licence.
Highest matrix scores: Gitea 28.5.0 (79.2/100; MIT, permissive; 79–148 MiB idle reported) and Redmine 7.0.4 (74.6; GPL-2.0, copyleft, usable as a separate service; 234 MiB idle and 256–512 MiB per process reported), the second only with more RAM. Forgejo (74.0, GPL-3.0-or-later) and Kanboard (73.2, MIT) follow and both stay under about 150 MiB.
Recommended: a hybrid. (a) Extend the existing goals table into a ticket core driven by one catalog file (states, transitions, limits); (b) a plain git repository over a workspace directory with commits made by the API, 0 MiB added; (c) optionally one Gitea container (SQLite, Actions off) as history, diff and review UI with operator-only merge and a one-way mirror of tickets. Every part is open source, free and usable commercially.
Not viable on this machine (official minimum of 2–8 GB, or more than 400 MiB idle reported): Plane, OpenProject, Huly, Taiga, Leantime, GitLab CE, OneDev, NocoDB, Baserow, Kaneo. Rejected on licence (rule A): Vikunja as tracker of record (history and audit need a paid key), Planka, NocoDB, the Redmine Kanban plugin, GitHub Issues/Projects.
A Gantt or timeline view is the one operator requirement that no forge covers. It is better met inside Aria's dashboard with the MIT library Frappe Gantt than with a second service.
Main uncertainty: every RAM figure is a third-party report on a fresh install; nothing was installed or measured here, and behaviour with 1,401 migrated tickets or on a phone is not confirmed.

## Method and limits

- **Date and scope.** All pages were read on 2026-12-18 between 14:20 and 15:30 UTC. Every version, licence, footprint and API statement below carries a source number from `## Sources`. Where a fact could not be read today it is marked "not confirmed".
- **How versions and licences were read.** GitHub REST API for 14 repositories [1]; release feeds (`releases.atom`) for all GitHub projects [2]; Codeberg API for Forgejo [3]; project sites for Redmine, Fossil, Radicle, git.
- **How API claims were checked.** I downloaded the OpenAPI documents and counted paths and operations by script: Gitea tag v28.5.0 [20], gitea.com live [21], Forgejo tag v17.0.4 and branch v18.0 [5][6], Vikunja v1 and v2 on the public demo [28]. Kanboard procedures were counted from the 24 documentation pages [43]. Endpoint paths quoted below are copied from these documents.
- **How MCP tool counts were obtained.** Gitea: tool table in the README [22]. Vikunja: allow-list in the source file `exposure.go` on `main` [34]. Plane, Barynt: number stated in their own README [54][63]. Kaneo's docs list the tools without a total [62].
- **RAM.** No tool was pulled or run. Figures come from official requirement pages and from three third-party measurement sites (SizeMyServer [25], SelfHost Atlas [26], VPSfit [27]) plus two articles [39][48]. They are labelled "reported". SelfHost Atlas does not say in the text I read whether its figure includes the database container.
- **Limits.** (1) The unauthenticated GitHub API quota (60 per hour, 16 already used from this address) ran out at about 14:35 UTC; after that I used release feeds and raw files, so stars and licence fields are missing for some long-list projects. (2) Security advisories were counted only where a list page was readable (Forgejo, Kanboard, Gitea 28.0.0 post); for the others the counts are those the projects state in release notes. (3) Phone usability was not tested for any tool. (4) cgit's site returned HTTP 502.
- **Things done that go beyond the four files named in the brief (all read-only).** I read service names, networks and memory limits in `stacks/brain/docker-compose.yml`, the dump and tar lines of `scripts/aria_backup.sh`, and the size and file count of `aria_memories/` (49 MB, 11,058 files). No `.env` was read. No scratch file was written anywhere; the report is the only file created. After the owner's two rules arrived I also read `LICENSE`, looked for hard-coded states in `src/api/routers/goals.py`, `src/web/templates/sprint_board.html`, `src/api/db/models.py` and the `goals` and `sprint_manager` skills (search only), and checked which container runtime the `docker` command points to.
- **Owner's rules A and B (received 14:41 UTC).** Rule A: the licence of every shortlisted tool and of most long-list tools was re-read today in the project's own licence file [69] and classified; the rest are marked not confirmed. The licence row of the matrix, two Redmine scores, the status of Vikunja and two recommendations (Gantt, GitHub) changed because of it. Rule B: the design names one source for every list, and five findings are recorded under `## Recommendation`.
- **One external action to report.** To look for the Vikunja MCP tool list I signed in to the public demo `try.vikunja.io` with the demo account that the instance itself publishes, made one GET (`/api/v2/mcp/info`) and one MCP call that was refused ("MCP requires an API token"). I created nothing there and took the count from the source code instead.
- **Boundary with the other reviews.** Agent-native trackers (lific, LineAgent, kata, veans, beans) are only listed; review 8c covers them. Aria's current goal and sprint system is described in review 8a, not here; the five findings under `## Recommendation` are limited to hard-coded lists.

## Long list

RAM column: "official" is the project's own requirement; "reported" is a third-party figure for an idle fresh install.
Licence classes (rule A): **P** permissive, fine. **C** copyleft: usable as a separate, unmodified service next to Aria; its code must not be copied into or linked with Aria's code; for AGPL the network clause applies if it is modified and offered over a network. **N** not acceptable: non-OSI terms, or a needed feature is paid.

| Tool | Latest release read today | Licence | Stack and required services | RAM evidence | Decision and reason |
|---|---|---|---|---|---|
| Plane CE | v1.5.2, 2026-12-15 [2] | AGPL-3.0, C; a separate Commercial Edition exists [53][69] | 13 Compose services: web, space, admin, live, api, worker, beat-worker, migrator, PostgreSQL, Valkey, RabbitMQ, S3 store, proxy [53] | official 4 GB minimum [53]; 1,112 MB reported [26] | Drop: RAM; needs cache, queue and object store. Official MCP: 33 tools, source moved to a private repository [54] |
| Vikunja | v2.9.1, 2026-12-18 [2] | AGPL-3.0, C, open-core: three features behind a paid key [30][69] | One Go binary; SQLite, PostgreSQL or MySQL [29] | 45 MB reported [26]; 12–13 MB app container in a user report [39] | Rejected under rule A as tracker of record: history and audit need the paid key [30]. Kept in the tables for comparison |
| Kanboard | 1.2.59, 2026-12-14 [2] | MIT, P [69] | PHP ≥ 8.1; SQLite, PostgreSQL or MySQL [42] | 52 MB reported [26]; about 47 MiB for Nginx + PHP reported [48] | Keep |
| Redmine | 7.0.4, 2026-12-02 [49] | GPL-2.0, C [49][69] | Ruby 3.2–4.0, Rails 8.1; PostgreSQL, MySQL, SQLite [49] | 234 MB reported [26]; 256–512 MB per process reported [52] | Keep, tight on RAM |
| Leantime | v3.18.0, 2026-12-13 [2] | AGPL-3.0, C [69] | PHP 8.2+, MySQL 8 or MariaDB 10.6 only [61] | 529 MB reported [26] | Drop: needs MySQL; RAM |
| Taiga | 6.10.2, 2026-07-02 [2] | MPL-2.0, P [69] | several containers (not re-read today) | 894 MB reported, 2 GB minimum listed [26] | Drop: RAM |
| OpenProject | 18.0.2, 2026-12-10 [2] | GPL-3.0, C [69] | Ruby [1] | official 4,096 MB [55]; 1,613 MB reported [26] | Drop: RAM |
| WeKan | v13.72, 2026-12-18 [2] | MIT, P [61] | Meteor [1]; FerretDB v1 with embedded SQLite by default [61] | 188 MB reported [26] | Drop: Kanban only; above 150 MiB; ten releases between 16 and 18 December [2] |
| Planka | v2.3.1, 2026-11-05 [2] | PLANKA Community License ("fair-code"), N [61] | JavaScript [1], PostgreSQL [26] | 202 MB reported [26] | Rejected under rule A: not an OSI licence; the README table lists phone layout and calendar/timeline under Pro [61] |
| Focalboard | v8.0.0, 2024-06-17 [2] | MIT for compiled builds, AGPL or commercial for source [61] | — | none | Drop: README says "currently not maintained" [61] |
| Huly | s0.7.437, 2026-08-01 [2] | EPL-2.0, weak copyleft [1] | TypeScript [1], several services [26] | 3,699 MB reported, 8 GB minimum listed [26] | Drop: RAM |
| AppFlowy (Cloud) | 0.9.64, 2025-07-04 [2] | AGPL-3.0, C [69] | document workspace server | 483 MB reported [26] | Drop: not a tracker; server feed without release for 17 months |
| AFFiNE | canary builds only in the feed, 2026-12-17 [2] | mixed: parts of the repository under other terms, N [69] | knowledge base | 223 MB reported, 2 GB minimum listed [26] | Drop: not a tracker |
| NocoDB | 2026.12.0, 2026-12-18 [2] | "Sustainable Use License" on the master branch, N [61] | TypeScript [1] | 1,902 MB reported [26] | Rejected under rule A (licence); also RAM |
| Baserow | not confirmed | MIT core, open-core: `premium/` and `enterprise/` under other licences [61] | not re-read | 1,454 MB reported [26] | Drop: RAM |
| Tegon | 0.3.11-alpha, 2025-03-30; repository moved to RedPlanetHQ [2][61] | AGPL-3.0, C [69] | — | — | Drop: no release for 20 months |
| Kaneo (new to this list) | v2.53.0, 2026-12-13 [2] | MIT, P [62] | One app container + PostgreSQL; Redis only for several API instances [62] | docs: "plan for at least 2 GB of memory" [62] | Drop on the stated figure. Has board, list, calendar, Gantt, dependencies, REST API, built-in MCP, Gitea link [62]; worth a measurement if the RAM budget grows |
| Barynt (new, 2026) | v1.1.2, 2026-12-17; v1.0.0 on 2026-10-30 [2] | MIT, P [63] | Next.js 16, PostgreSQL through Prisma; Redis optional [63] | not confirmed | Drop: seven weeks since 1.0; RAM unknown. REST API, signed webhooks, audit log, MCP with 37 tools [63] |
| Kan (kan.bn) | v0.9.0, 2026-12-09 [2] | AGPL-3.0, C [69] | not confirmed | not confirmed | Drop: before 1.0, Kanban only |
| 4ga Boards | 3.3.17, 2026-12-03 [2] | MIT, P [69] | PostgreSQL | not confirmed | Drop: Kanban only, no timeline listed [67] |
| It's a Plan | not confirmed | AGPL-3.0 (third-party page) [64] | not confirmed | not confirmed | Not verified on its own pages. Agents as assignees, REST, MCP, signed webhooks are claimed [64] |
| lific, LineAgent, kata | lific v3.1.1, 2026-12-18 [2] | lific Apache-2.0, LineAgent Apache-2.0, kata MIT; all P [69] | lific: one Rust binary, SQLite, web app + CLI + REST + MCP [64]; LineAgent: SQLite, 19 MCP tools [64]; kata: SQLite or PostgreSQL, TUI and web UI [64] | not confirmed | Left to review 8c (agent-native) |
| Gitea | v28.5.0, 2026-12-17 [2] | MIT, P; a paid Enterprise edition exists, nothing used here needs it [19][24][69] | One Go binary; SQLite, PostgreSQL, MySQL or MSSQL [23] | official "2 CPU cores and 1GB RAM" for small teams [23]; 79–148 MiB reported [25][26][27] | Keep |
| Forgejo | v17.0.4 and v15.0.14 (LTS), 2026-12-17 [3] | GPL-3.0-or-later since v9.0, C [15][69] | One Go binary; SQLite, PostgreSQL or MySQL [9] | 100–142 MiB reported idle, 236 MiB after load [25][26] | Keep |
| Gogs | v0.14.4, 2026-11-12 [2] | MIT, P [69] | Go | 39 MB reported [26] | Drop: documentation index lists webhooks and an API but no project board [68]; dependencies and timeline not confirmed |
| OneDev | 17.2.12, 2026-12-16 [2] | MIT, P [69] | Java | official "2 core 2GB box" [57]; 637 MB reported [26] | Drop: JVM and RAM |
| SourceHut | rolling | not confirmed | One PostgreSQL database per service, a Redis-compatible store, a mail server, several daemons [60] | "any small VPS" for the core services [60] | Drop: needs a key/value store and mail; no board |
| GitLab CE | not read | MIT core, open-core: `ee/` under another licence [69] | Omnibus | official: "at least 8 GB" in the memory-constrained mode [56] | Drop: RAM |
| Fossil | 2.28, 2026-03-11 (2.29 pending) [58] | BSD 2-clause, P [58] | One self-contained executable, content in an SQLite database [58] | not confirmed | Keep as the single-binary reference |
| Radicle | 1.10.3, 2026-09-08 [59] | MIT (file `LICENSE-MIT`; a second licence file not checked), P [69] | Peer-to-peer node and HTTP daemon; issues and patches stored as git objects [59] | not confirmed | Drop: no board; peer-to-peer not needed |
| cgit + gitolite | not confirmed (site returned 502) | GPL-2.0, C [69] | Read-only web viewer plus access control | — | Drop as a tracker; could later sit on top of plain git |
| GitHub Issues/Projects | SaaS | proprietary hosted service, N | — | — | Rejected under rule A and by the brief. What it would offer is noted in `## Recommendation` |

## Shortlist

### Gitea 28.5.0

- **Release and cadence.** v28.5.0 on 2026-12-17. v28.0.0 on 2026-09-30 dropped the "1." prefix; 28.1 to 28.5 followed on 10-07, 10-18, 11-01, 11-15 and 12-17; 1.27.1 to 1.27.3 came in August [2][19].
- **Licence.** MIT (file `LICENSE` at tag v28.5.0) [69]: permissive, commercial use allowed. A paid Gitea Enterprise adds SAML SSO and support; its page still lists audit logs [24], but audit logging is in the open-source release since 28.0.0 (off by default, `[audit] RECORD_OUTPUT = database`, 30 days retention by default) [19]. Nothing used in this report needs the paid edition.
- **Stack and storage.** One Go binary. `DB_TYPE` is one of mysql, postgres, mssql, sqlite3 [23]. Redis is only needed with several Gitea processes [19].
- **RAM.** Official: "2 CPU cores and 1GB RAM is typically sufficient for small teams/projects"; a Raspberry Pi 3 for small workloads [23]. Reported idle: 79 MB [26], 98 MB for Gitea 28 with SQLite on 2026-11-01 [25], 148 MiB plus 45 MiB for PostgreSQL in a hosting guide quoted by [27].
- **API.** 342 paths, 537 operations in the v28.5.0 document [20].
  - Next ticket: `GET /repos/issues/search` with `state`, `labels`, `milestones`, `q`, `since`, `assigned`, `owner`, `limit` [20].
  - Change: `PATCH /repos/{owner}/{repo}/issues/{index}` (fields `assignees`, `state`, `title`, `body`, `due_date`, `milestone`, `projects`) [20].
  - Comments: `GET|POST /repos/{owner}/{repo}/issues/{index}/comments` [20].
  - Relations: `GET|POST|DELETE .../issues/{index}/dependencies` and `.../blocks` [20].
  - History with actor: `GET .../issues/{index}/timeline` with `since`; an entry carries `user`, `type`, `label`, `assignee`, `old_title`/`new_title`, `milestone`, `project_id`, `dependent_issue`, `ref_commit_sha` [20].
  - Board: project endpoints were added in 28.0.0 [19]. Nine repository-level paths, among them `.../projects/{id}/columns` and `POST .../projects/{id}/issues/{issue_id}/move` with `column_id` and `sorting` [20]. A board can therefore be driven fully by API. gitea.com (29.0.0+dev) also lists `.../projects/{id}/workflows`; these are not in 28.5.0 [21].
  - Labels, milestones, deadline, tracked times and stopwatch endpoints exist [20].
- **Server-side rules.** Branch protection has `required_approvals`, `enable_merge_whitelist`, `merge_whitelist_usernames`, `block_admin_merge_override` [20]. I found no issue workflow engine and no required-field rule in the 28.5.0 document. Whether open dependencies block closing was read for Forgejo [12], not re-read for Gitea.
- **Webhooks.** Repository hooks (`/repos/{owner}/{repo}/hooks`) [20]; trigger on push, all events or a custom selection [23]. `ALLOWED_HOST_LIST` restricts the hosts a webhook may call [23].
- **Official MCP server.** gitea-mcp v1.14.0 (2026-12-16), MIT, 48 tools. `-S issue,project` reduces it to 5 tools (`list_issues`, `issue_read`, `issue_write`, `project_read`, `project_write`); `-r` hides write tools [22].
- **Views.** Kanban project boards; milestones with due dates. No Gantt, timeline or calendar found (absence not confirmed). Phone layout not confirmed.
- **Auth.** Token scopes read or write on activitypub, admin, issue, misc, notification, organization, package, repository, user [23]. Since 28.0.0: bot accounts that authenticate with tokens only, cannot sign in interactively and get no notifications; repository-scoped HTTPS deploy tokens [19]. Administrators can act as a user with the `Sudo` header [20].
- **Switches.** `[actions] ENABLED`, `DISABLED_REPO_UNITS`, `DISABLE_SSH`, `START_SSH_SERVER = false` by default, `DISABLE_GIT_HOOKS = true` by default [23]. Self-registration is off by default since 28.0.0 [19].
- **Backup and portability.** `gitea dump` writes a ZIP; the docs ask for the instance to be shut down for a consistent backup [23]. Repositories are plain git.
- **Security, last 12 months.** The 28.0.0 post alone lists 20 CVE identifiers, mostly in Actions approval, migrations and mirrors (SSRF), the built-in SSH server and the container registry [19]. Total for the year not confirmed.
- **Agents.** Bot accounts, an official MCP server and a CLI (`gt`) are maintained by the project [19][22].

### Forgejo 17.0.4 / 15.0.14 LTS

- **Release and cadence.** Quarterly stable releases: v14 in January, v15 (LTS) in April, v16 in July, v17 on 2026-10-15; v18 is due on 2027-01-14. v15 LTS is supported until 2027-07-15. Patch releases every one to three weeks in the last quarter [3][4].
- **Licence and governance.** GPL-3.0-or-later since v9.0, no paid edition [15]; the file `LICENSE` at tag v17.0.4 is the GPL v3 text [69]. Copyleft: fine as a separate unmodified service; its code must not be copied into or linked with Aria. Domains held by the non-profit Codeberg e.V. [16].
- **Stack and storage.** One Go binary; `DB_TYPE` mysql, postgres or sqlite3 [9].
- **RAM.** No official figure (stated by [25]). Reported: 142 MiB idle, 297 MiB peak while pushing a 6,496-commit repository, 236 MiB afterwards (Forgejo 17, SQLite, 2026-11-26) [25]; 100 MB idle [26].
- **API.** 331 paths, 512 operations at tag v17.0.4 [5]. The issue, comment, dependency, blocks, timeline, label, milestone, deadline and time endpoints have the same paths as Gitea [5].
- **Board by API: no.** v17.0.4 has no project endpoint [5]. The v18.0 branch adds project create, read, update, delete, "list issues of the project" and "add an issue to the project default column", but no call to move an issue between columns [6]. In supported releases the board exists in the web UI only [8].
- **Server-side rules.** "Issues might have dependencies on other issues or pull requests preventing them from being closed" [12]; `DEFAULT_ENABLE_DEPENDENCIES = true` [9]. Branch protection with `required_approvals`, `enable_merge_whitelist`, `apply_to_admins` [5].
- **Webhooks.** Admin, organisation, repository and user hooks [5]. v17 added events and changed some headers, so receivers written for older versions may need changes [14].
- **MCP.** No server published by the Forgejo project was found. Community servers: goern/forgejo-mcp, which left Codeberg after Codeberg's policy change of July 2026, and pacyworld/forgejo-mcp with 33 tools [18].
- **Auth.** Same scopes as Gitea, plus tokens limited to "specific repositories" (only `read/write:repository` and `read/write:issue`, no administrative operation) [7]. A bot account type was not found (not confirmed).
- **Switches.** `[actions] ENABLED = false` [10]; `DISABLED_REPO_UNITS` accepts repo.issues, repo.pulls, repo.wiki, repo.projects, repo.packages, repo.actions; `DISABLE_GIT_HOOKS = true` by default [9].
- **Backup.** With SQLite and the default configuration, copying the data folder covers database, repositories and storage; a consistent backup while running is "not trivial" [11].
- **Security, last 12 months.** 17 announcements between 2025-12-30 and 2026-12-14, each followed by patch releases for the supported lines and announced about a week ahead [13].
- **Agents.** Codeberg e.V. members passed two motions critical of LLMs on 2026-07-23 [17]. This concerns hosting on codeberg.org, not the licence of a self-hosted Forgejo. My inference: agent-oriented features (bot accounts, MCP) are less likely to arrive upstream than in Gitea.

### Vikunja 2.9.1

- **Release and cadence.** 2.9.0 and 2.9.1 on 2026-12-18; 2.3.0 in April, 2.4.0 and 2.5.0 in July–August, 2.6.0 on 08-31, 2.7.0 on 10-02, 2.7.1 on 10-20, 2.8.0 on 11-05 [2].
- **Licence and paid parts.** AGPL-3.0 (file `LICENSE` at v2.9.1) [69]: copyleft, with the network clause if modified and offered over a network. Open-core: a Pro licence key unlocks three features: admin panel, time tracking, audit logs. With a key, the API contacts the licence server at start and once a day; without a key no request is made [30]. Prices on the page: 70 € per year for up to 5 users without audit logs; audit logs from 3 € per user per month [30]. Under rule A this rejects Vikunja wherever history or audit is needed.
- **Stack and storage.** API and frontend in one binary or container. MySQL, MariaDB, PostgreSQL and SQLite; CI tests PostgreSQL 18 and the bundled SQLite [29]. PostgreSQL 17 is not named, but a third party ran 2.6.0 with `postgres:17-alpine` [26].
- **RAM.** 45 MB idle reported (v2.6.0, September 2026) [26]; 12–13 MB for the app container in a user's `docker stats` [39].
- **API.** v1: 128 paths, 172 operations. v2 (since 2.4.0): 159 paths, 231 operations, with `PATCH`, `ETag`/`304`, and RFC 9457 errors [28][35]. v1 is to be removed in 4.0, estimated for the second half of 2027 [35].
  - Next ticket in one call: `GET /api/v2/tasks?filter=...&sort_by=priority&per_page=1&expand=comments` [28]. Filter fields include `done`, `priority`, `assignees`, `labels`, `project`, `due_date` [37].
  - Relations: `POST /api/v2/tasks/{task}/relations` with kinds subtask, parenttask, related, blocking, blocked, precedes, follows, duplicates, copiedfrom [28].
  - Board: `POST /tasks/{task}/position`, `/projects/{project}/views/{view}/buckets/{bucket}/tasks` [28].
- **History: missing.** Neither API document has a history or activity endpoint [28]. The request for a per-task revision history is still an open issue [38]. Audit logs are a Pro feature [30].
- **Server-side rules.** Share levels read, read and write, admin per project [28]. No state machine or required fields found.
- **Webhooks.** Per project or per user, HMAC-SHA256 signature, payload contains the `doer`. Delivered once, not retried. By default Vikunja refuses private and loopback addresses, which a receiver on a Docker network would be [33].
- **Official MCP server.** Built in since 2.7.0 at `/api/v2/mcp`, needs an API token [34]. The source lists 31 typed tools plus `find_action` and `do_action`, with 60 further operations reachable through those two [34].
- **Views.** List, Gantt, Table, Kanban; CalDAV [37]. The mobile app "only supports the very basic features" [29].
- **Auth and agents.** API tokens with per-route permissions [35]. Bot users since 2.4.0: no password, `bot-` prefix, owned by a human, token only [31]. The companion CLI `veans` fixes five buckets and the rule "the agent never closes its own tasks"; the rule is in the CLI and its prompt, not enforced by the server [32].
- **Import, export, backup.** Importers for Trello, Todoist, TickTick, Microsoft To Do, WeKan, Planka, Kaneo, CSV [28]. Backup is `pg_dump` plus the files folder [36].
- **Security, last 12 months.** Release notes state 10, 1, 18, 6, 41 and 19 security fixes for 2.4.0 to 2.8.0 [2]; the advisory page shows entries dated 2026-11-05 [40].

### Kanboard 1.2.59

- **Release and cadence.** Ten releases in 2026, 1.2.50 (02-08) to 1.2.59 (12-14) [2]. The README states "maintenance mode": no new major features, mainly one developer [41].
- **Licence.** MIT (file `LICENSE` at v1.2.59) [69]: permissive. The Gantt plugin is MIT too [46].
- **Stack and storage.** PHP ≥ 8.1; SQLite ≥ 3.7, PostgreSQL ≥ 9.4 (recommended), MySQL. The docs say "Do not use SQLite with NFS or Docker" [42].
- **RAM.** 52 MB idle reported (v1.2.54 with `postgres:17`) [26]; about 47 MiB for Nginx and PHP on SQLite reported [48].
- **API.** JSON-RPC 2.0 on one POST endpoint, with batch requests (several procedures in one HTTP request). 160 documented procedures in 24 groups [43].
  - `searchTasks`, `getAllTasks`, `moveTaskPosition`, `closeTask`, `updateTask` [43].
  - `createTaskLink`, `getAllTaskLinks`; `createComment`, `getAllComments`; `setTaskTags` [43].
  - `saveTaskMetadata`, `getTaskMetadata` (key/value per task); `getProjectActivity` [43].
  - Two modes: the application token "accesses all procedures" with "no permissions checked"; the user API checks roles and project permissions [43].
- **Server-side rules.** Custom project roles can forbid closing or opening tasks and allow moves "only between specified columns" [44]. Release 1.2.59 extended enforcement of these restrictions to status changes, bulk changes, moves to another project and duplication [45], so gaps existed until this month. Enforcement inside JSON-RPC is not confirmed.
- **MCP.** None from the project. A third-party plugin "Advanced Model Context Protocol" (v1.2.8, 2026-12-15) exists; tool count not confirmed [46].
- **Views.** Board and list. Gantt is a plugin last updated on 2020-06-19 [46]. The docs say that on a smartphone "the board may not be practical to use" [42].
- **Git.** A "Gitea Webhook" plugin binds Gitea events to automatic actions [46].
- **Security, last 12 months.** Ten advisories dated 2026-01-07 to 2026-12-16 on the first advisory page [47]; 1.2.59 also stopped shipping fixed API and webhook tokens in the SQL dumps [45].

### Redmine 7.0.4

- **Release and cadence.** 7.0.4, 6.1.7 and 6.0.13 on 2026-12-02; 7.0.0 on 2026-06-30 with outgoing webhooks and Rails 8 [49][51]. Three branches are maintained.
- **Licence.** GNU GPL v2 (site statement and `doc/COPYING`) [49][69]: copyleft, fine as a separate unmodified service. No paid edition.
- **Stack and storage.** Ruby 3.2–4.0, Rails 8.1; the table lists PostgreSQL 14, MySQL 8.0–8.4, SQL Server and SQLite 3 [49]. A third party ran `redmine:7.0.3` with `postgres:17` [26].
- **RAM.** No official minimum. 234 MB idle reported [26]; 256–512 MB per application process, with a packaging that caps the container at 600 MB, reported [52].
- **API.** REST in JSON or XML. Issues are "Stable"; Issue Relations and Queries are still labelled "Alpha" [50].
  - `GET /issues.json?assigned_to_id=me&status_id=open&sort=...&limit=1` [50].
  - `GET /issues/{id}.json?include=journals,relations,allowed_statuses,changesets` [50].
  - `PUT /issues/{id}.json` with `status_id`, `assigned_to_id`, `notes` in one call [50].
  - `POST /issues/{id}/relations.json` with `blocks`, `blocked`, `precedes`, `follows` [50].
- **Server-side rules.** Per tracker and role: allowed status transitions and field permissions [51]; the API returns `allowed_statuses` for the caller [50]. This is the only shortlisted tool with a workflow engine.
- **History.** Journals per issue [50]. **Webhooks.** Since 7.0.0, disabled by default [51]. **MCP.** None found (not confirmed).
- **Views.** Gantt and calendar from start and due dates [49]. No Kanban board in the core. The plugin found for 7.0.x is commercial software sold per server (249 USD), so it is rejected under rule A [52]; the Kanban view would stay in Aria's dashboard.
- **Auth.** One API key per user in `X-Redmine-API-Key`; an administrator can act as a user with `X-Redmine-Switch-User` [50].
- **Git.** Repository browser; commit messages such as `refs #1` or `fixes #3` link changesets to issues [51].
- **Security.** 7.0.2 and 6.1.5 were security releases [49]; count for the year not confirmed.

### Fossil 2.28

- **Release and cadence.** 2.28 on 2026-03-11, 2.27 on 2025-09-30, 2.29 pending [58]. **Licence.** BSD 2-clause, permissive [58].
- **Stack.** "A single self-contained, stand-alone executable"; content in an SQLite database; bug tracking, wiki and forum included [58]. RAM not confirmed.
- **Tickets.** Each change is an immutable "ticket change artifact" with a timestamp; the state is the replay of the artifacts [58]. History is therefore built in.
- **API.** A JSON API exists only when compiled with `--enable-json`; its authors describe it as "JSON over HTTP", not REST [58].
- **Limits for this use.** It is its own version-control system with git import and export [58], so the `git` client in the sandbox cannot push to it directly. No Kanban, Gantt or MCP server found (not confirmed).

## Decision matrix

Scores 0–5; total = Σ(weight × score) / 5. The last column is not an external tool: it is my estimate of the existing goals table after the "cheap" extensions listed further down plus plain git, shown as the baseline.

| Criterion (weight) | Gitea | Forgejo | Vikunja | Kanboard | Redmine | Fossil | In-house + git |
|---|---|---|---|---|---|---|---|
| RAM and dependencies (15) | 4 | 4 | 5 | 5 | 2 | 5 | 5 |
| API suitability for agents (20) | 4 | 3 | 3 | 4 | 5 | 2 | 5 |
| Fits the five-layer method (10) | 4 | 4 | 4 | 4 | 4 | 3 | 5 |
| Operator UX (15) | 3 | 3 | 4 | 2 | 2 | 2 | 2 |
| Attribution and audit (10) | 5 | 4 | 2 | 4 | 5 | 5 | 3 |
| Operator-only gates (10) | 4 | 4 | 3 | 4 | 5 | 2 | 5 |
| Git integration (5) | 5 | 5 | 1 | 2 | 3 | 2 | 3 |
| Maintenance and upgrade risk (7) | 3 | 4 | 3 | 3 | 3 | 5 | 3 |
| Licence, rule A (3) | 5 | 4 | 2 | 5 | 4 | 5 | 5 |
| Longevity (5) | 4 | 4 | 3 | 3 | 5 | 5 | 4 |
| **Total / 100** | **79.2** | **74.0** | **66.4**, rejected (rule A) | **73.2** | **74.6** | **66.0** | **81.2** |

One-line justifications:

| Criterion | Justification per candidate |
|---|---|
| RAM | Gitea 79–148 MiB reported [25][26][27]. Forgejo 100–142 MiB idle, 236 after load [25]. Vikunja 12–45 MB [26][39]. Kanboard about 50 MB [26][48]. Redmine 234 MB idle and 256–512 per process, above the comfortable line [26][52]. Fossil one binary, figure not confirmed. In-house adds nothing. |
| API | Gitea: assigned + label search, timeline, dependencies and column moves, but no workflow rules [20]. Forgejo: same without any board call [5][6]. Vikunja: one call with `expand=comments`, no history [28][38]. Kanboard: batch JSON-RPC, metadata, activity, column rules [43][44]. Redmine: transitions, required fields, journals, result and handover in one `PUT` [50][51]. Fossil: optional non-REST JSON [58]. In-house: endpoints shaped exactly for the two calls. |
| Five-layer | All can be called only by Aria's API. Fossil lower because of the compile-time API and non-git protocol. In-house needs no adapter. |
| Operator UX | Gitea, Forgejo: Kanban, filters, no Gantt. Vikunja: Kanban, Gantt, table [37]. Kanboard: board, stale Gantt plugin, weak on phones by its own docs [42][46]. Redmine: Gantt and calendar; no Kanban, and the plugin found is paid [49][52]. In-house: today's page, no Gantt. |
| Audit | Gitea: timeline, bot accounts, audit log [19][20]. Forgejo: timeline; audit log and bot type not confirmed. Vikunja: authors on comments and webhooks only [33][38]. Kanboard: activity stream [43]. Redmine: journals [50]. Fossil: immutable artifacts [58]. In-house: needs the events table. |
| Gates | Redmine: transitions per role, enforced by the server [51]. Gitea, Forgejo: merge whitelist and required approvals for code; for issues a writer can also close [5][20]. Kanboard: column and close restrictions per role, with enforcement fixes this month [44][45]. Vikunja: share levels only [28]. In-house: gates already in the API. |
| Git | Forges host the repositories. Redmine links changesets [51]. Kanboard through a plugin [46]. Vikunja none found. In-house: plain git, no review UI. |
| Maintenance | Forgejo: LTS line with patch-only updates [4]. Gitea: a minor release every 2–4 weeks, 20 CVEs fixed in one release [2][19]. Vikunja: 95 security fixes stated for six releases, v1 API to be removed [2][35]. Kanboard: maintenance mode, ten advisories [41][47]. Redmine: a Rails application with three maintained branches [49]. Fossil: two releases a year [58]. |
| Licence | Permissive (5): Gitea, Kanboard, Fossil; Gitea's paid edition is not needed for anything used here [19]. Copyleft, usable as a separate service (4): Forgejo, Redmine. Vikunja (2): AGPL, and history and audit sit behind a paid key, so it is not acceptable as tracker of record [30]. |
| Longevity | Redmine and Fossil: long release histories and current releases [49][58]. Gitea: vendor-backed, 59,698 stars [1][24]. Forgejo: non-profit, quarterly schedule [4][16]. Vikunja: paid features started in 2.4.0 [2]. Kanboard: maintenance mode [41]. |

**Top two by score: Gitea 28.5.0 (79.2) and Redmine 7.0.4 (74.6).** Redmine's lead over Forgejo (74.0) is 0.6 point, within the noise of such scores, and it exists only because RAM is weighted rather than used as a cut-off; with "under about 150 MiB" as a hard limit the order is Gitea, Forgejo, Kanboard. Vikunja is out as a tracker of record under rule A. No external tool scores above the baseline, because the baseline needs no adapter and already holds the gates; its weak point is the operator UI.

## Integration sketches

### A. Gitea as forge and one-way ticket mirror

- **Containers and RAM.** One container, official image pinned by digest, SQLite in a named volume, `mem_limit` 256m. Expected 80–150 MiB idle (reported, not measured) [25][26][27].
- **Configuration.** `[actions] ENABLED = false`, `DISABLED_REPO_UNITS` for packages and wiki, `DISABLE_SSH = true` (HTTP only), `[audit] RECORD_OUTPUT = database`, webhook `ALLOWED_HOST_LIST` limited to the API [19][23].
- **Networks.** A new internal network joined only by `aria-api` and the forge, plus `frontend` for one Traefik route to the operator's browser. Not on `backend` (the headless browser the agent drives is there) and not on `sandbox-net`. Choosing PostgreSQL instead of SQLite would force either the forge onto `backend` or `aria-db` onto the new network.
- **Accounts.** The operator is the only human and the only administrator. One bot account per entry of Aria's agent registry, created and removed by a sync routine, never typed into configuration. The API holds a single administrator token in `.env` and acts for the calling agent with the `Sudo` header [20]; skills never receive a token, and bots cannot sign in to the web UI [19]. A read-only agent (today the publisher) is expressed by its role in the registry, not by a name in the adapter.
- **Calls wrapped by Aria's API** (the skill sees two to four tools through `api_client`):
  1. Next ticket: `GET /api/v1/repos/issues/search?state=open&assigned=true&labels=<ready label>&limit=1` as the calling agent, then `GET /api/v1/repos/{owner}/{repo}/issues/{index}/comments`. The label and column names come from the forge mapping in the ticket catalog. The API returns a trimmed object (title, acceptance criteria, last result, next step, open dependencies, allowed transitions).
  2. Record and hand over: `POST .../issues/{index}/comments`, `PATCH .../issues/{index}` (`assignees`), `POST .../projects/{id}/issues/{issue_id}/move`. Three upstream calls, one agent call.
  3. Dependency: `POST .../issues/{index}/dependencies`.
  4. Proposed code: `POST /api/v1/repos/{owner}/{repo}/contents/{filepath}` on a branch per agent and ticket, then `POST /api/v1/repos/{owner}/{repo}/pulls`.
  5. History: `GET .../issues/{index}/timeline?since=...`.
  6. Events: a repository webhook to an internal API route, so that the operator's edits in the forge reach Aria's tables.
- **Operator-only gates.**
  - Review of proposed code becomes a merge. Branch protection on the main branch: `enable_merge_whitelist` with the operator only, `required_approvals = 1` [20].
  - Ticket transitions stay validated in Aria's API before any upstream call.
  - The webhook handler accepts "resume" or "done" only when the sender is the operator's account.
  - What is lost: an edit made by the operator in the forge UI skips Aria's validations (for example the deliverable check) unless the handler re-checks and reverts.
- **Migration.** Aria's database stays the system of record. A script through the API mirrors open goals as issues; closed goals stay where they are. The 25 proposals become pull requests or labelled issues. The 3,050 work logs are linked from comments, not imported.
- **Dashboard.** The sprint board page for human tickets is unchanged. The goals Kanban page can stay or become a link to the project board. No Gantt is gained.
- **Backup.** SQLite and repositories live in the volume, so `pg_dumpall` does not cover them. Add `gitea dump` or a volume archive taken while the container is stopped [23].
- **Failure mode.** With the mirror design, a stopped forge delays only the mirror: the API queues the writes in an outbox table and replays them; work cycles continue. If the forge were the system of record, every cycle would fail at its first call for as long as the outage lasts.
- **Forgejo instead.** Same sketch, with three differences: no board call, so the state must be carried by labels [5]; tokens can be limited to one repository [7]; an LTS line with fewer feature changes [4].

### B. Redmine as tracker of record (only with more RAM)

- **Containers and RAM.** One application container; its database in the existing PostgreSQL 17 cluster. Plan 250–500 MiB and a limit near 600m (reported figures) [26][52]. No Kanban plugin: the one found is paid and rejected under rule A [52].
- **Networks.** It must reach `aria-db`, so either it joins `backend` or `aria-db` joins a dedicated network.
- **Accounts.** One user and API key per entry of the agent registry, created by a sync routine through an administrator key (`X-Redmine-Switch-User` lets that key act for an agent [50]); a role "Agent" and a role "Operator". Role and status names come from the ticket catalog.
- **Calls wrapped by Aria's API.**
  1. `GET /issues.json?assigned_to_id=me&status_id=open&sort=priority:desc&limit=1`
  2. `GET /issues/{id}.json?include=journals,relations,allowed_statuses`
  3. `PUT /issues/{id}.json` with `status_id`, `assigned_to_id` and `notes`: result and handover in one upstream call.
  4. `POST /issues/{id}/relations.json` with `relation_type: blocks`.
  5. `POST /issues.json` to create.
  6. Outgoing webhook (7.0) to an internal API route [50][51].
- **Operator-only gates.** In the workflow, the role "Agent" gets no transition into "Done" and none out of "On hold"; only "Operator" has them; required fields are set per status [51]. Redmine enforces this for API calls too, so the gate holds even if an agent key leaked.
- **Migration.** All 1,401 goals can be created through `POST /issues.json`, with custom fields for acceptance criteria and next step. A CSV import path was not confirmed.
- **Dashboard.** Gantt and history come from Redmine; the Kanban page stays in Aria and reads through the API.
- **Backup.** The database is covered by the existing `pg_dumpall`; attachments need the volume.
- **Failure mode.** As the system of record, an outage stops ticket selection. The API would need a cached ready queue and an outbox to keep unattended weeks running, which is a second store again.

## Git without a forge

- **Design.** One repository over a workspace directory (for example `aria_memories/work`). The API makes the commits, after each artifact write or once per work cycle, with `git commit --author="<agent id> <...>" --trailer "Ticket: <id>"`; both options are documented [65]. Git's current release is 2.56.1 (2026-10-26) [65]. Today `git` exists only in the sandbox image, so the API image would need the binary.
- **Where the repository data lives.** Keep the git directory outside the tree the agent may write (`--git-dir` elsewhere, `--work-tree` on the workspace) and let the API refuse any path containing `.git`. Otherwise the agent could write hooks or configuration that git executes.
- **Licence.** git is GPL-2.0 only (`COPYING`) [69]: copyleft. Run it as a separate program from the API (a subprocess) and do not link a git library into Aria's code; no wrapper library is needed for commit, log, diff and bundle.

| Need | Plain git, commits by the API | Forge on top |
|---|---|---|
| History and diffs | Yes, by command or a small API endpoint | Yes, in a web UI |
| Attribution | Author string and trailer set by the API; trustworthy because the API is the only writer | Account per agent, plus audit log (Gitea) [19] |
| Review by the operator | None built in; a branch per proposal and a dashboard page would be needed | Pull requests, inline comments, merge restricted to the operator [20] |
| Issues linked to commits | By trailer only | Native references and timeline entries [20] |
| RAM | 0 | 80–240 MiB reported [25][26] |
| New attack surface | git options in the API | A web application with frequent security releases [13][19] |

- **Storage growth.** The directory is 49 MB in 11,058 files today. Growth depends on how often files are rewritten; `git gc` runs automatically [65]. Exclude generated or binary directories with an ignore file.
- **Backup.** The nightly job archives `aria_memories` with `tar` while the system runs. A git directory inside it could be captured in the middle of a commit. Safer: keep it outside and add `git bundle create` plus `git bundle verify` to the job [65].
- **Risks to close.**
  - Hooks: point `core.hooksPath` at an empty directory owned by root [65].
  - Configuration: keys such as `core.fsmonitor` start programs, and `safe.directory` exists because git refuses repositories owned by another user [65]. Never run git on a configuration file the agent can write.
  - No remote, no credential helper, no token in the repository.
  - A size limit and ignore patterns for secrets-like files.

## What is expensive to rebuild in-house

| Feature of the best external tools | Cost in-house | Note |
|---|---|---|
| State machine, required fields, "who may close" | Cheap | The gates already live in the API |
| Append-only events table with actor | Cheap | One table and one write per change |
| Dependencies and the "ready" query | Cheap | One link table and one SQL query |
| One-call "next ready ticket" and one-call "result + handover" | Cheap | No external tool offers both exactly; each needs an adapter anyway |
| Labels, comments, per-ticket history list | Cheap | |
| Webhook or event feed | Cheap | |
| Git history with author and ticket trailer | Cheap | Previous section |
| Kanban with drag and drop that works on a phone, saved filters, bulk edit | Medium | SortableJS (MIT, 1.15.7 of 2026-02-11) supports touch devices and needs no jQuery [72]; the current page has no JS build step |
| Simple timeline (bars from start and due dates) | Medium | |
| Gantt with dependency arrows and drag to reschedule | Medium with a library, expensive without | Frappe Gantt (MIT, v1.4.1 of 2026-12-17) draws dependency arrows and supports dragging [72]. Among the tools examined, Gantt was confirmed for Vikunja, Redmine and Kaneo [37][49][62] |
| Rich editor with mentions, attachments, image paste | Expensive | |
| Notifications (mail, push, inbox) and live updates | Expensive | |
| Pull-request review with inline diff comments | Expensive | This is what a forge gives |
| Importers, full-text search with ranking, permission UI | Expensive | Mostly not needed for one operator |

## Recommendation

**Hybrid: build the ticket core in-house, add plain git now, add Gitea only as a review and history UI.**

1. **Ticket core in Aria's API** on the existing goals table: state machine, required fields, events table, dependencies, the two agent calls, all read from one catalog file. This is the cheap half of the table above, it is what reduces the eight bookkeeping requests per cycle, and an external tracker would need the same adapter work on top.
2. **Plain git** over a workspace directory with commits by the API. It answers "she needs a git" for history, diffs and attribution at no RAM cost.
3. **Gitea, optional and second.** Add it when the operator wants to review Aria's proposed code as pull requests on the phone or laptop. SQLite, Actions off, bot accounts, merge limited to the operator, tickets mirrored one way. Choose Forgejo 15 LTS instead if fewer upgrades matter more than the board API, bot accounts and the official MCP server.
4. **Gantt and a better board inside the dashboard, when wanted.** A timeline page with Frappe Gantt and drag and drop with SortableJS, both MIT, fed by the ticket API [72]. Both READMEs mention a prebuilt file, so they can be served as local static files without a build step and without calling a third-party host; this was not tested.
5. **Do not expose a tracker's MCP server to the agents.** Gitea adds 48 tools (5 when filtered), Vikunja 33, Plane 33, Barynt 37 [22][34][54][63]; the orchestrator already carries 200 schemas, and MCP access would also bypass `api_client`.
6. **GitHub Issues/Projects: not recommended.** It is a proprietary hosted service (rule A) and the brief excludes it as system of record. For the record, it would offer the human S-tickets table, board and roadmap layouts and "blocked by / blocking" links [66]; ticket text would sit on a third party's servers.

### Licences and single source of truth

**Rule A — open source, free, commercial use possible.** Aria's own licence reserves commercial use to its author [71], so every part must allow it.

| Part of the recommendation | Licence read today | Class | What it means here |
|---|---|---|---|
| Ticket core, dashboard pages, forge adapter | Aria's own code | — | No third-party code is copied in |
| git 2.56.1 | GPL-2.0 only [69] | Copyleft | A separate program called by the API; nothing of it is linked into Aria |
| Gitea 28.5.0 (optional) | MIT [69] | Permissive | Free. Bot accounts, audit log, project API and branch protection are in the MIT release; the paid edition is not needed [19][20] |
| Forgejo 15 LTS (alternative) | GPL-3.0-or-later [15][69] | Copyleft | A separate, unmodified service; its code is never copied into or linked with Aria |
| Frappe Gantt, SortableJS (optional) | MIT, MIT [72] | Permissive | May be shipped with the dashboard; keep their licence notices |
| Docker Engine, Docker Compose | Apache-2.0 [69] | Permissive | What the Compose stack needs |
| Docker Desktop (the runtime on this Mac today) | Docker Subscription Service Agreement [70] | Not acceptable as a recommendation | Free for small businesses (fewer than 250 employees and less than 10 million USD revenue), personal use, education and non-commercial open source; a paid subscription otherwise [70]. Nothing proposed here depends on it. Colima is MIT [69]; not tested with this stack |

- **Rejected under rule A.** Vikunja as tracker of record (history and audit need a paid key) [30]. The Redmine Kanban plugin (commercial, per server) [52]. Planka ("fair-code"), NocoDB ("Sustainable Use"), AFFiNE (mixed terms) [61][69]. Baserow and GitLab CE (open-core; already dropped on RAM) [61][69]. GitHub Issues/Projects (proprietary service). Plane's official MCP server (source no longer public) [54].
- **Copyleft tools that pass when used as separate services.** Forgejo and Redmine (GPL). Gitea, Kanboard and Fossil are permissive and need no such care. For an AGPL tool (Vikunja, Plane, Leantime, Kan) the network clause would apply only if it were modified and offered over a network; none is recommended.
- **Designs borrowed, no code.** "The agent never closes its own ticket" and a fixed short list of stages come from veans and beans [32]. "Allowed transitions returned to the caller" comes from Redmine's `allowed_statuses` [50]. The per-ticket timeline with actor comes from the forges [20]. These are ideas, not code; no source from a GPL or AGPL project goes into Aria.

**Rule B — one source for every list, nothing hard-coded.**

- **One catalog file** in the style of `aria_models/models.yaml` (proposed: `aria_tickets/tickets.yaml`). It holds the states (id, label, colour, board column, terminal flag), the transitions (from, to, actor class `agent` or `operator`, required fields), ticket types, relation kinds, limits (work in progress, open tickets per agent), event retention, outbox retry policy, the forge mapping (state to label and column, repository) and the git settings (workspace path, ignore patterns, size limit). No other module repeats these values.
- **Agents** come only from `aria_mind/AGENTS.md` and the agent state table. The catalog names actor classes, never agents. Forge accounts are derived from the registry by the sync routine; one administrator token in `.env` plus the `Sudo` header avoids a second list of per-agent secrets [20]. Trade-off: that token is powerful and must never leave the API.
- **The API serves the catalog.** `GET /tickets/meta` returns states, columns, colours, types, relation kinds, limits and the agent list; every ticket carries `allowed_transitions` for the caller. The dashboard page builds its columns, colours, filters and counters from these answers; the template contains no state, column or agent name.
- **Skills and prompts.** The `tickets` skill declares its tools in `skill.json` without an `enum` of states; the API validates and answers with the allowed values. Prompt documents take tool and agent names from the registries.
- **Documentation and tests.** The table of states and transitions in the docs is generated from the catalog. An architecture test fails when a state or column literal appears outside the catalog.
- **Modules.** `tickets` (router, ORM model group, `api_client` section, skill with manifest, dashboard page), `workspace_git` and the `forge` adapter are separate, each switched by one configuration flag, each removable without editing the others.

**Findings in the current system (rule B, goal and sprint board).**

- **F1. The five board columns are typed in at least twelve places.** `src/api/routers/goals.py:258-262`; `src/web/templates/sprint_board.html:18-22`, `:125-153`, `:205-207`, `:252`; `aria_skills/goals/__init__.py:239`, `:282`, `:448-459`; `aria_skills/goals/skill.json:22-31`; `aria_skills/sprint_manager/skill.json:35`, `:52`; column default in `src/api/db/models.py:117`.
- **F2. The status-to-column mapping exists three times in one file, with different contents.** `src/api/routers/goals.py:206-211`, `:500`, `:539-543`.
- **F3. The six goal statuses, their colours and labels are typed in the template and again in the router.** `sprint_board.html:374-376`; `goals.py:375`, `:442`.
- **F4. A second vocabulary for the same states.** `aria_skills/sprint_manager/__init__.py:86-88` reports `doing` as `in_progress` and `on_hold` as `blocked`.
- **F5. Runtime outside rule A.** The `docker` command on this Mac points into Docker Desktop and the active context is `desktop-linux`; see the licence table above.

**Conditions under which the answer changes.**

- The Docker VM gets 4 GiB or more: Redmine becomes the stronger tracker of record, because its role-based workflow enforces the gates natively. Measure it first; the Kanban page stays in Aria because the plugin is paid.
- A forge release adds column moves and board rules by API in a supported line (Forgejo 18 or later, Gitea project workflows from the 29 development line [6][21]): the board could then carry the state machine, and the forge could be reconsidered as the record.
- A second human joins: notifications, permissions and a richer UI gain weight, which favours an external tool.
- Review 8c finds an agent-native tracker with a web UI that beats the in-house baseline (lific and LineAgent are Apache-2.0, kata is MIT, so they pass rule A [69]): compare it against the "In-house + git" column, not against the trackers here.
- Aria is commercialised beyond the limits of Docker Desktop's free use: change the container runtime before anything else in this report matters.

## Sources

All accessed 2026-12-18. Dates in brackets are the page or release dates read.

1. GitHub REST API, `https://api.github.com/repos/<owner>/<repo>` for makeplane/plane, go-vikunja/vikunja, kanboard/kanboard, Leantime/leantime, opf/openproject, wekan/wekan, plankanban/planka, mattermost-community/focalboard, hcengineering/platform, nocodb/nocodb, go-gitea/gitea, gogs/gogs, theonedev/onedev.
2. GitHub release feeds, `https://github.com/<owner>/<repo>/releases.atom`, for the repositories in [1] and taigaio/taiga-back, AppFlowy-IO/AppFlowy-Cloud, toeverything/AFFiNE, tegonhq/tegon, usekaneo/kaneo, barynt-dev/barynt-web, kanbn/kan, VoidNullable/lific, RARgames/4gaBoards (release notes read from the same feeds).
3. https://codeberg.org/api/v1/repos/forgejo/forgejo/releases?limit=12 and https://codeberg.org/api/v1/repos/forgejo/forgejo
4. https://forgejo.org/docs/latest/admin/release-schedule/
5. https://codeberg.org/forgejo/forgejo/raw/tag/v17.0.4/templates/swagger/v1_json.tmpl and https://codeberg.org/swagger.v1.json
6. https://codeberg.org/forgejo/forgejo/raw/branch/v18.0/forgejo/templates/swagger/v1_json.tmpl
7. https://forgejo.org/docs/latest/user/authentication/token-scope/
8. https://forgejo.org/docs/latest/user/collaboration/project/
9. https://forgejo.org/docs/latest/admin/config-cheat-sheet/
10. https://forgejo.org/docs/latest/admin/actions/
11. https://forgejo.org/docs/latest/admin/setup/backup/
12. https://forgejo.org/docs/latest/user/issue-tracking-basics/
13. https://codeberg.org/forgejo/security-announcements (issue list through the Codeberg API; #49 of 2025-12-30 to #65 of 2026-12-14)
14. https://forgejo.org/2026-10-release-v17-0/ (2026-10-15)
15. https://githubalternatives.com/forgejo-vs-gitea (2026-11-09) and https://spineye.com/gitea-vs-forgejo/ (2026-12-02), third-party comparisons
16. https://forgejo.org/faq/
17. https://blog.codeberg.org/protecting-our-floss-commons-from-llms.html (2026-07-23)
18. https://codeberg.org/goern/forgejo-mcp and https://codeberg.org/pacyworld/forgejo-mcp (2026-10-22)
19. https://blog.gitea.com/release-of-28.0.0/ (2026-09-30)
20. https://raw.githubusercontent.com/go-gitea/gitea/v28.5.0/templates/swagger/v1-swagger.generated.json
21. https://gitea.com/swagger.v1.json (version 29.0.0+dev)
22. https://gitea.com/gitea/gitea-mcp (README and releases; v1.14.0 of 2026-12-16)
23. https://docs.gitea.com/ , https://docs.gitea.com/administration/config-cheat-sheet , https://docs.gitea.com/administration/backup-and-restore , https://docs.gitea.com/development/api-usage , https://docs.gitea.com/usage/webhooks
24. https://about.gitea.com/pricing
25. https://sizemyserver.io/apps/forgejo/ (2026-11-26) and https://sizemyserver.io/apps/gitea/ (2026-11-01), third-party measurements
26. https://selfhostatlas.com/self-host/<app> for redmine, gitea, forgejo, vikunja, kanboard, plane, planka, wekan, leantime, openproject, gogs, onedev, taiga, nocodb, baserow, huly, appflowy, affine (measured September to November 2026), third-party measurements
27. https://www.vpsfit.com/apps/gitea/ (2026-11-12)
28. https://try.vikunja.io/api/v1/docs.json , https://try.vikunja.io/api/v2/openapi.json , https://try.vikunja.io/api/v1/info (v2.9.1)
29. https://vikunja.io/docs/installing/
30. https://vikunja.io/docs/pro/ and https://vikunja.io/pro/
31. https://vikunja.io/docs/bot-users/
32. https://vikunja.io/docs/veans/
33. https://vikunja.io/docs/webhooks/
34. https://vikunja.io/help/mcp/ and https://raw.githubusercontent.com/go-vikunja/vikunja/main/pkg/modules/mcp/exposure.go (with `catalog.go` in the same directory)
35. https://vikunja.io/docs/api-v2/ and https://vikunja.io/docs/api-documentation/
36. https://vikunja.io/docs/what-to-backup/
37. https://vikunja.io/docs/filters and https://vikunja.io/features/
38. https://github.com/go-vikunja/vikunja/issues/576
39. https://selfhostpicks.com/vikunja-hardware-requirements/ (2026-08-28)
40. https://github.com/go-vikunja/vikunja/security/advisories
41. https://raw.githubusercontent.com/kanboard/kanboard/main/README.md
42. https://docs.kanboard.org/v1/admin/requirements/
43. https://docs.kanboard.org/v1/api/ and its 24 procedure pages
44. https://docs.kanboard.org/v1/user/projects/
45. https://kanboard.org/releases/kanboard/v1.2.59.html (2026-12-13)
46. https://kanboard.org/plugins.html
47. https://github.com/kanboard/kanboard/security/advisories
48. https://computingforgeeks.com/install-kanboard-ubuntu-nginx/ (2026-12-04)
49. https://www.redmine.org/ , https://www.redmine.org/projects/redmine/wiki/Download , https://www.redmine.org/projects/redmine/wiki/RedmineInstall , https://www.redmine.org/projects/redmine/wiki/Features , https://www.redmine.org/news
50. https://www.redmine.org/projects/redmine/wiki/Rest_api , https://www.redmine.org/projects/redmine/wiki/Rest_Issues , https://www.redmine.org/projects/redmine/wiki/Rest_IssueRelations
51. https://www.redmine.org/news/161 (7.0.0), https://www.redmine.org/projects/redmine/wiki/RedmineIssueTrackingSetup , https://www.redmine.org/projects/redmine/wiki/RedmineSettings
52. https://www.macrostack.net/run/redmine , https://www.redmine.org/plugins/redmine-agile-kanban-board (2026-10-24), https://www.redmineflux.com/how-to-set-up-kanban-board-in-redmine/ (2026-06-02)
53. https://developers.plane.so/self-hosting/methods/docker-compose and https://raw.githubusercontent.com/makeplane/plane/master/deployments/cli/community/docker-compose.yml
54. https://raw.githubusercontent.com/makeplane/plane-mcp-server/main/README.md (v0.3.7 of 2026-11-25)
55. https://www.openproject.org/docs/installation-and-operations/system-requirements/
56. https://docs.gitlab.com/install/requirements/
57. https://docs.onedev.io/installation-guide/run-as-docker-container
58. https://fossil-scm.org/home/doc/trunk/www/index.wiki , https://fossil-scm.org/home/doc/trunk/www/changes.wiki , https://fossil-scm.org/home/doc/trunk/www/json-api/intro.md , https://fossil-scm.org/home/doc/trunk/www/bugtheory.wiki , https://fossil-scm.org/home/doc/trunk/www/inout.wiki , https://fossil-scm.org/home/doc/trunk/COPYRIGHT-BSD2.txt
59. https://radicle.xyz/
60. https://man.sr.ht/installation.md
61. README and licence files on raw.githubusercontent.com for mattermost-community/focalboard, tegonhq/tegon (redirects to RedPlanetHQ/tegon), plankanban/planka, nocodb/nocodb (LICENSE.md updated 2026-01-29), baserow/baserow, hcengineering/platform, wekan/wekan, Leantime/leantime
62. https://kaneo.app/docs/core/installation , https://kaneo.app/docs/core/integrations/mcp , https://raw.githubusercontent.com/usekaneo/kaneo/main/README.md
63. https://raw.githubusercontent.com/barynt-dev/barynt-web/main/README.md
64. https://github.com/VoidNullable/lific/ , https://github.com/deepfounder-ai/LineAgent , https://github.com/kenn-io/kata , https://www.everydev.ai/tools/its-a-plan (2026-08-02)
65. https://git-scm.com/ , https://git-scm.com/docs/git-config , https://git-scm.com/docs/git-commit , https://git-scm.com/docs/git-bundle , https://git-scm.com/docs/git-gc
66. https://docs.github.com/en/issues/planning-and-tracking-with-projects/learning-about-projects/about-projects and https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/creating-issue-dependencies
67. Discovery pages, not used for facts without a second source: https://techloghub.com/category/open-source-project-management-software (2026-11-07), https://bugtrack.tech/blog/best-open-source-bug-trackers.html (2026-11-05), https://repoquarry.dev/guides/open-source-kanban-boards (2026-11-14), https://repoquarry.dev/projects/4ga-boards (2026-11-09)
68. https://gogs.io/llms.txt
69. Licence files read today: https://raw.githubusercontent.com/go-gitea/gitea/v28.5.0/LICENSE (MIT); https://codeberg.org/forgejo/forgejo/raw/tag/v17.0.4/LICENSE (GPL v3 text); https://raw.githubusercontent.com/go-vikunja/vikunja/v2.9.1/LICENSE (AGPL v3); https://raw.githubusercontent.com/kanboard/kanboard/v1.2.59/LICENSE (MIT); https://raw.githubusercontent.com/redmine/redmine/master/doc/COPYING (GPL v2); https://raw.githubusercontent.com/git/git/master/COPYING (GPL v2 only); https://raw.githubusercontent.com/moby/moby/master/LICENSE and https://raw.githubusercontent.com/docker/compose/main/LICENSE (Apache-2.0); https://raw.githubusercontent.com/abiosoft/colima/main/LICENSE (MIT); and the `LICENSE` (or `COPYING`, `COPYRIGHT`, `license.txt`) file on the default branch of taigaio/taiga-back (MPL-2.0), AppFlowy-IO/AppFlowy-Cloud, RedPlanetHQ/tegon, kanbn/kan, makeplane/plane, Leantime/leantime (AGPL v3), opf/openproject (GPL v3), toeverything/AFFiNE (mixed), RARgames/4gaBoards, kenn-io/kata, gogs/gogs, theonedev/onedev, radicle-dev/heartwood `LICENSE-MIT` (MIT), deepfounder-ai/LineAgent and VoidNullable/lific (Apache-2.0), zx2c4/cgit (GPL v2), and https://gitlab.com/gitlab-org/gitlab-foss/-/raw/master/LICENSE (MIT with `ee/` under other terms).
70. https://docs.docker.com/subscription-billing/desktop-license/
71. Aria's own licence: `LICENSE` at the root of the repository (sections 1 and 2).
72. https://raw.githubusercontent.com/frappe/gantt/master/license.txt and https://raw.githubusercontent.com/frappe/gantt/master/README.md (MIT; v1.4.1 of 2026-12-17 from the release feed); https://raw.githubusercontent.com/SortableJS/Sortable/master/LICENSE and its README (MIT; 1.15.7 of 2026-02-11 from the release feed).
