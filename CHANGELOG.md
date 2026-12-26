# Changelog

All notable changes to Aria Blue will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

---

## [Unreleased]

### Added
- The Allowance page says in one coloured line whether her cycles run, wait, or find no model, and draws who used the requests of today and which model
  was asked in each hour, with the ones that were not answered. `GET /engine/allowance/hours` gives the hours.
- `routing.pause_after`, `pause_minutes` and `pause_max_minutes` in `aria_models/models.yaml` and on the Models page.

### Fixed
- A model server at home that was switched off was asked at every work cycle, all day. The circuit breaker forgot after 30 seconds, and all models shared
  it, so a dead server at home also held back the cloud. Each model has its own now, the pauses grow, and one request asks whether the model is back.
- While no model can take the work, a cycle is skipped. It was started and counted as failed. `GET /engine/allowance` names the paused models.
- An answer in the chat goes on when its page is closed, reloaded or loses the connection, and is there at the next look. It was thrown away, which hit
  slow models at home most. The Stop button still ends it.
- A model at home read the whole prompt again at every work cycle, minutes each time: what was recalled for the turn stood behind the operator notice, in
  the part that should stay the same. It now stands before the question, as the clock does.
- A job that ran out of time was counted as failed and worked on unseen, beside its own second try. Its turn is stopped now (`ends_with_caller`).

---

## [4.12.0] — 2026-12-25 — Her drawings

### Added
- Soul & Identity shows SVG drawings, on a white ground, beside the PNG, JPEG, GIF and WebP it could show. Under a document opened from *All files* stand the
  pictures of its folder, so the result of a ticket comes with what she drew for it. A drawing runs no script, also when its address is opened.
- The menus of the header have an icon.
- `sandbox__save_file`: Aria copies a file of her sandbox into her files, text or picture, up to 1.4 MB, without reading it and writing it again. A large
  drawing costs no tokens. `POST /artifacts` takes `encoding: base64` for it; the limit is `artifacts.encoded_max_bytes` in `workspace.yaml`.

### Changed
- Soul & Identity and Settings are links of the header itself. The menu that held the two is gone.
- Path Explorer and *Find Skill for Task* use the search by meaning Aria uses. They show how near each skill is as it was measured, and the tool it was
  measured on. The numbers before were 100, 90, 80 by the place in the list. `GET /knowledge-graph/skill-for-task` gives `score`, `tool` and `matched_by`.

---

## [4.11.0] — 2026-12-25 — Light at home

### Added
- Each request tells the model whether it is read at home or in the cloud (*Who reads this*, under *Current Context*). The gateway writes it, so it is
  right when another model steps in. A chat model with `tier: local` counts as at home.
- `deferred__find_tool` finds a tool by meaning, in everyday words and any language, from the descriptions in the skills. Until their vectors are
  made, in the background after a start, and when the embedding model is silent, it compares by words as before.
- `deferred__put_away`: with the light tool list on, Aria can shorten her list, or that of an agent of her team, after much exploring. A tool called
  again is back the day after.
- The tools the engine answers itself have a guide: `skill_guide__read` with `deferred`, and a section of `docs/reference/tools.md`. A test asks for it.
- `ARIA_ALWAYS_LOADED_TOOLS`: the core the light tool list always carries, as skills or single tools. On the Settings page.

### Fixed
- `TOOLS.md` and `ORCHESTRATION.md` told Aria never to use a local model for reasoning, also where one answers for her.
- The nightly test run inside `aria-engine` finds the reference pages: one test failed there because `docs/reference` was not mounted. Recreate `aria-engine`.
- The Settings page opens through Traefik too (ports 80 and 443). Traefik sent its requests to the API without the owner's key, and the API refused
  them. Settings, goals, proposals, directions and the service controls now go through the web server, which adds that key. Restart `traefik`.

### Changed
- The light tool list looks at 7 whole days instead of 30 and starts at 50 calls instead of 300, so the other agents get it too. It changes once a
  day, and a model server at home keeps what it has read.
- The light tool list is on for models at home (`ARIA_DEFERRED_LOADING=home`, the default). A cloud model is paid by the call, so it still gets every
  tool. `always` gives both the short list, `off` none; `true` and `false` still work.
- Security is a line of its own in the Operations menu. It was a tab behind Settings.
- The Sentiment page shows neutral messages from the start. "Hide neutral" was ticked, so a day with only neutral messages looked empty.

---

## [4.10.0] — 2026-12-25 — Tidied up

### Changed
- Work she hands on gets 20 rounds and 300 seconds per round, long work 30 rounds and 900 seconds: `orchestration` in `aria_engine/tickets/tickets.yaml`.
  It was 10 rounds and 150 seconds for both, and a third of the work was cut. A new task in a session that exists gets the limits of that task.
- `HEARTBEAT.md` says each thing once. "Exactly one action" beside "your choice" is gone; every rule about truth and evidence stayed.
- The guide she reads in `aria_memories/` follows the shipped one, or the one of the instance, at every start. The old copy stays beside it as
  `HEARTBEAT.md.before.bak`. It used to be written once and never again.
- The jobs `maintenance_cycle` and `memory_bridge` call their skill directly, without a model.
- Finished work of an agent and roundtables go to the archive by the hour, as other sessions do: `retention.sessions` in `aria_models/workspace.yaml`.
- With deferred loading on, the tools she does not carry are listed by name, and an agent that has made fewer than `ARIA_DEFERRED_MIN_CALLS` calls carries
  all of them. The window is 30 days instead of 7. It is still off by default.

### Added
- A Settings page: ports, memory, processors, time limits, switches, memory search and backup, each with its default. A change is kept in the database;
  `python3 scripts/aria_settings.py apply` writes it for Docker and starts only the services concerned. The defaults stand in `aria_models/settings.yaml`,
  so `.env` needs to hold little more than the keys. Keys and passwords are never on the page.
- A run that was cut says by what: time or rounds.
- A new installation gives Aria the lab and the persona tools its text promises.
- Settings that were in `.env.example` and reached no container now reach `aria-api`: `ARIA_DEFERRED_*`, `ARIA_MAX_SKILLS_PER_AGENT`,
  `ARIA_ALWAYS_LOADED_WORDS`, `MLX_ENABLED`, `EMBED_*`, `RECALL_*`, `DATA_HEALTH_*`, `RETRIEVAL_EVAL_SET`, `API_MEMORY_GUARD`, `PRIVATE_SESSION_IDLE_HOURS`.

### Fixed
- The job `session_cleanup` put chats of the owner into the archive after one day, not after 30. It is off; where it is still on, it waits 30 days.

### Documents
- Every document of the root folder and the pages they lead to were read against the code: old version numbers, a wrong count of model setups, an old time
  limit and the advice to edit ports in `.env` are corrected. A test keeps version numbers out of the README and the architecture page.

### Removed
- `ARIA_EMAIL` and `ARIA_EMAIL_PASSWORD`. Nothing read them, and the password was handed to a container.

---

## [4.9.1] — 2026-12-25 — Who steps in, and when, is a setting

### Added
- `routing.stand_in_when` in `aria_models/models.yaml` and on the Models page: the reasons for which another model steps in (`quota`, `key`, `timeout`,
  `error`). With a slow machine at home, *Only when no request is left or the key is refused* keeps the work in the cloud as long as it can.
- `routing.timeout` and `routing.retries` have an effect, and are on the Models page. They stood in the file and nothing read them; 90 seconds were
  written in the code.

### Fixed
- A cloud model that was too slow is asked again before another one steps in. With a model at home behind it, it was not: one slow answer cost up to
  half an hour.

---

## [4.9.0] — 2026-12-25 — Some work stays at home

### Added
- An agent can be set to *Only a model at home* (Agents page, "When its model does not answer"). No cloud model is asked in its sessions, also not
  when its own model is down, and what it hands on stays at home too. Its history is kept as usual.
- When Aria hands such an agent work while a cloud model answers for her, she is told that it is done, not what was said. The owner reads it in the
  session. Memories written there have the new class `home`, which no cloud turn receives.

### Removed
- Jobs at home no longer wait for each other in Aria. How many requests run at once is decided by the model server alone.

---

## [4.8.1] — 2026-12-25

### Fixed
- Work she hands on got four minutes also when a slow machine at home had to step in for the cloud. It gets the time that machine needs, as her jobs do.

---

## [4.8.0] — 2026-12-25 — Nothing fails unseen

### Added
- The home page says in one line at its top when a provider refuses its key (since when, and what to do), when there was no backup for days, and when the
  backup did not reach the NAS. It says nothing when all is well. System health always shows both.
- `scripts/aria_backup.sh` leaves `instance/backup_report.json` at the end of each run, also of a failed one: last success and last failure of the local
  copy and of the NAS copy, with one short reason. `GET /health/degraded` turns it into states; a copy is old after 36 hours
  (`retention.backups.old_after_hours` in `aria_models/workspace.yaml`).
- Aria's `health__check_system` and `health__get_full_status` say the same two things, and her morning letter may use them.

### Fixed
- Jobs that a machine at home answers run one after the other. They waited there for each other until their time was over, and none got through.
- `aria-api` was told to read the instance directory but did not have it mounted: the checklist of the home page never saw the report of the doctor.

---

## [4.7.0] — 2026-12-25 — She sees

### Added
- Aria can look at a picture (`vision__look_at`): a screenshot, a chart, a photo sent in the chat. Her own model looks when it sees, else the first that does;
  from a model at home nothing goes to the cloud. The installer asks whether Strata or a server of yours reads pictures (`STRATA_VISION`, `OWN_MODEL_VISION`).
- Aria can make a picture (`images__make`, `images__list`), an optional part that is off and not seen without a model that draws. The installer offers one
  for the processor (stable-diffusion.cpp with FLUX.2 klein 4B, both under licences for commercial use); any server with `/v1/images/generations` can be
  added on the Models page. 20 a day (`ARIA_IMAGES_PER_DAY`), kept 90 days. How, how fast and for which machine: `docs/operations/pictures.md`.

### Changed
- An agent may hold 32 skills instead of 30, so that the two new ones push out nothing.

### Fixed
- The box *Vision* on the Models page had no effect: a picture was refused all the same. It decides now.
- With `STRATA_VISION=on` the chat still refused pictures, because the catalog did not know. It follows the setting.
- A model at home read her whole prompt again in every session, because the clock stands at the end of the instructions. What changes now stands before the
  question: the server keeps the rest, and a next cycle starts in seconds instead of minutes.
- White mode: the chosen page number, the labels of the memory explorer and the amber figures of the diagram can be read.
- A model at home that needed more than ten minutes never answered: the library and LiteLLM each gave up after ten minutes and started again, twice, and what
  was given up kept the machine busy. It is asked once, with the time set in `LLM_LOCAL_TIMEOUT_SECONDS`.

---

## [4.6.0] — 2026-12-25 — Hands in the browser

### Added
- Aria can walk through a web site with her own hands: open a page that stays open, click, type, choose, scroll, go back, take a screenshot
  (`browser__open_tab`, `browser__act`, `browser__look`, `browser__close_tab`). Each chat gets a fresh private browser without logins, which closes
  after some minutes without a call. Every request of a page is checked against the same address rules as before; screenshots are kept 14 days.

### Fixed
- A job was cut off at its own time limit when a slow machine at home had to step in: it gets the time that machine needs to read the prompt.
- A model you added on your own machine thought before every answer, for minutes on a slow one. Untick *Reasoning* on the Models page and it answers at once.

---

## [4.5.0] — 2026-12-25 — Your computer, your models

### Added
- An installer, `install.ps1` and `install.sh`: it looks at the computer, says which models fit, asks what you want on a page in the browser (or in
  the terminal), writes the settings file and starts her. It needs only Docker, also on Windows. Run it again to choose anew; secrets, ports and data
  stay, and the containers of a choice you dropped are stopped.
- A model server you already run, here or on another machine (`own-server`, `openrouter-own-server`): the installer finds its models and tests that one
  uses tools.
- Setups in `aria_models/models.yaml` (`ARIA_MODEL_SETUP`): a Mac, any computer, an NVIDIA card, or the cloud with the card behind it. Without one
  nothing changes.
- Qwen4 on your own NVIDIA card through Strata, as an optional container: she thinks without a key and without a daily limit.
- The Models page decides: main model, who steps in, mood; test a model; add your own server. A change works at once, in every process, and stays.
- Modules (`aria_models/modules.yaml`, page *Modules*): role play, public channels and market data can be off. A new installation starts without the first two.
- The allowance of model requests stands with the models now; the jobs that failed have a page of their own under the schedule.
- One Agents page without tabs: a tag says which agents are loaded, each card shows what the agent did and leads to its sessions and its prompt.
- An agent you add on the Agents page can say what it is good for: then Aria hands it such work at once. Before, only you could talk to it.
- The copy of your settings in a backup can be encrypted with a public key, so that the account that stores it cannot read it.
- An agent can wait for its own model: with *Wait: no other model speaks for it* on the Agents page nobody steps in for it. Meant for one that speaks in public.
- "Reset" for one agent, model or job, and "Reload from YAML" for jobs. What was edited in the app is marked and is no longer overwritten at a start.

### Removed
- The agent `aria-local`. Nobody handed it work and no job used it; every agent can run on a local model now. An installation that has it keeps it until
  you press *Delete* on the Agents page.

### Fixed
- White mode: labels, tables, charts and the graphs in chats, roundtables and knowledge used the pale colours of the dark theme and could not be read. Charts and
  graphs are adapted when they are drawn, also those of old conversations, and change at once with the theme.
- When the free requests of the day were used up, a model outside that quota was not asked in that turn, and her own cycles were skipped although it could answer.
- A free model of the same provider account, added in the app, did not count against the free requests of the day.
- A model on a slow machine of your own was given up after 90 seconds, before it had read the prompt. It now has ten minutes (`LLM_LOCAL_TIMEOUT_SECONDS`).
- A temperature of 0 was sent as 0.7: gateway, agent pool, agent form.
- A chat, a job or a delegation used the main model and a temperature of 0.7, whatever the Agents page said of that agent. Now its model, temperature and
  length of answer count; what you choose in one chat still goes first. Work handed to an agent on a slow machine of your own was cut off after four
  minutes; it gets the time that machine needs to read the prompt.
- An expired key was not noticed: her cycles started every 15 minutes, all failed, and the failures also locked out the models that work. Nothing is sent on a
  key the provider refuses, the reason is shown, another model answers when there is one, and a new key is noticed by itself.
- A draft could be offered to the publisher every day although its text was out already: the platform answered with the post that was recorded before, and that could
  not be saved. The draft is put away under *unposted*.
- `scripts/deploy_production.sh` deleted what Aria had written on the other machine: it now leaves `aria_memories/`, the vault and `instance/` alone.
- When the model of one agent could not be reached, that agent failed although the main model was there. The main model steps in, except where that would send
  the work of a machine at home to the cloud.
- A model server of your own was given a made-up price, which also counted towards the daily spending limit.
- Role play could not save a campaign: the folder it wrote to is not there in the container.
- The mood of a message was read as neutral when the model's answer was long, and nearly always in French and German.
- Asked for the health of LiteLLM, she had every model answer once, also paid ones.
- "Loaded now" had a second form, which gave an agent the first model of the list when you saved it; the next start took its changes back. The list, and the
  agents to choose in a chat, stayed as they were at the start of the API.
- Asked which model answers, she named the main model, also in a chat that runs on another one.
- Without a Mac, her memory did not find a French note from an English question: the embedding model knew only English. It is Qwen3 Embedding now, and a long
  text gets the time a processor needs; it was given up after 2.5 seconds and stayed without a vector.
- Tokens, answer time and errors of an agent were always 0, and what it said in a roundtable or a swarm was not counted.
- The history of a job was always empty. It shows the runs, with the error of a failed one.
- The chat offered the model that only makes vectors, models without their key, and agents that are off.
- Agent form: the model was blank, because the row says `litellm/<id>` and the list `<id>`. Job form: the agents were a list of names that no longer exist, and
  the text of a job was missing, so that saving it could not work.
- A model added in the app was deleted at the next start, a job edited there was overwritten, and an edited model changed nothing that runs.
- New installations: Aria lacked the skills `brainstorm` and `knowledge_graph`; the browser answered 401, because the API had no token for it, and was reported unhealthy;
  the first start gave up while LiteLLM made its tables; `first-run.ps1` did not run in Windows PowerShell 5.1; the model download of Ollama did not read a list with Windows line ends.
- A roundtable without a named synthesizer never had a synthesis: it asked the agent `main`, which is not there.
- Swarm: only a clear vote counts. Answers without one, timeouts and errors counted as agreement and could end a swarm in the first round.
- Scores of agents: a failed model call counted as a success; an unknown cost as a perfect one; the first result after a restart replaced the whole history.
- The context of an agent in the pool grew without end; two spawns at once could pass the ceiling; short keywords were found inside other words ("ci" in "social").

---

## [4.4.0] — 2026-12-23 — A copilot for your copilot

### Added
- Aria as a copilot of your copilot: work given to her through MCP has a session number. She does it in her own way, also with her agents in
  the background, and whoever asked gets her last word when nothing goes on any more (`follow_aria`). `session` asks or adds something in the
  same chat. A dropped connection or a restart no longer loses her work.
- `ARIA_EDITOR_KEY`: a key that opens only this door. A new settings file gets one; without it the door is as open as the dashboard.
- The editor guide says how an assistant such as Copilot or Claude Code asks Aria by itself, as its sub-agent, with one rule in its instructions.

- The architecture diagram shows the ways in, each with one box and its real count: the chat page, your editor (MCP and chat model), Telegram
  and the schedule. The trace of a chat begins with the way it came in and shows the model that thought.

### Fixed
- An answer that took longer than two minutes was cut off by the proxy, so longer jobs in her lab never came back. The limit is now 30 minutes.
- A script written in her lab had no more room and time than a chat answer, so a longer one came back empty or not at all. A lab job now has
  8,192 tokens for an answer, and a model call gets more time when it may answer longer.
- When her free requests of the day are used up, she says that and when they come back, not only that the model could not be reached.
- The trace of a chat listed a tool twice, once with the name of its skill, and counted each call twice.

---

## [4.3.1] — 2026-12-23 — You choose what she remembers from your editor

### Added
- `build_in_lab`: the agent of your editor hands Aria a task; she writes the code, runs it with tests in her sandbox and answers with it. The
  server adds from its own record whether anything was run and how the last run ended. `run_in_lab` runs code there without a model.

### Changed
- An editor shows two models: with `aria` the chat is kept like one of the chat page, so she can learn from it and you can go on with it there;
  with `aria-private` it is erased after the answer. Questions through the toolbox are kept too, unless `private` is set. The setting `ARIA_EDITOR_REMEMBER` of
  4.3.0 is gone.

---

## [4.3.0] — 2026-12-23 — Aria in your code editor

In short: plug your own Aria into VS Code, Continue or any program that speaks the OpenAI chat format or MCP; she can start her publisher
herself, and posts on Moltbook and X go out again.

### Added
- Aria as a chat model for editors: `/editor/v1/models` and `/editor/v1/chat/completions`, streamed or not. She answers with her own memory and
  tools; a chat from an editor is private and erased after the answer.
- Aria as an MCP server: `/editor/mcp` with `ask_aria`, `search_memory` (without personal memories), `find_tickets`, `read_ticket` and
  `create_ticket`.
- Both are off until `ARIA_EDITOR_ACCESS=true`; `ARIA_EDITOR_REMEMBER=true` keeps the chats. The guide, also for building a full agent mode:
  [docs/operations/editor.md](docs/operations/editor.md).
- `schedule__run_job` (`POST /engine/team/jobs/{id}/run`): Aria starts a job that is not core now, at most once an hour. This is how she has the
  isolated publisher post without waiting for its time.
- `scripts/x_authorize.py` serves a small PowerShell script, so X can be connected from a browser on a Windows PC with one pasted line.

### Fixed
- A post stayed hidden on Moltbook when the model ended its turn with an empty answer before it answered the verification question. The turn
  that is asked once more is now told to take an open next step first.
- Such a hidden post could never go out again, because Moltbook answers the same text with the old copy and no new question. The `moltbook`
  skill now deletes its own never-visible copy and sends the post once more.

---

## [4.2.0] — 2026-12-23 — Open source, and hers to shape

In short: Aria is open source and a newcomer can install her in a few steps; she shapes her own team and schedule by vote, finds who
fits a task, and searches the web; slow answers no longer lose their connection.

### Added
- Aria is open source under the Apache License 2.0 (decision 11), with NOTICE and the licence texts of bundled libraries.
- A new install guide, SECURITY, CODE_OF_CONDUCT, AGENTS.md for coding assistants, llms.txt, and forms for issues and pull requests.
- A safer first start: the settings file is private, CORS works, Traefik uses port 8088, and one OpenRouter key is enough.
- `GET /knowledge-graph/who-can` and the tool `agent_manager__who_can`: persona, agent and skills for a task by meaning (the local embedding
  model; by words when it is not available), with how such work ended in the last 14 days and the lessons of those skills.
- Aria can add personas and agents to her team after a roundtable voted for it (`/engine/team`, `agent_manager__create_persona`, `create_agent`,
  `retire_team_member`). The server counts the votes, refuses near-duplicates by meaning, and gives a new agent no skill no delegate holds.
- Aria can add jobs after a vote, pause any job that is not core and delete her own (`/engine/team/jobs`, `schedule__create_job`, `switch_job`,
  `delete_job`). Core jobs are marked `core: true` in `aria_mind/cron_jobs.yaml`.
- `api_client__find_endpoint` and `api_client__call_endpoint` open the functions of the API that had no tool. `aria_models/api_access.yaml` says
  what is open, what she proposes to the owner, and what stays closed and why.
- `browser__search`: web search over open interfaces (Wikipedia, GDELT news, Crossref, Hacker News), without a key.
- A short system message with the team on each turn of an agent that can hand work on (`aria_engine/team.py`).
- The skill graph holds the agents, with `works_in` and `holds`; `good_for` in `aria_mind/AGENTS.md` says what each is asked for.

### Fixed
- An answer that takes longer than 40 seconds no longer loses its connection ("Connection lost while streaming"): the web server gave up
  because its ping went unread while she was thinking.
- A new chat in the browser belongs to Aria. With the filter on "All Agents" it opened for an agent "main" that does not exist, without
  her team and most of her skills.
- A new installation has its personas at the first start.
- A new installation can start a chat: the column `chat_sessions.active_turns` was missing on an empty database.
- A job switched off on the page stays off after a restart. Until now the file switched it on again.
- The page of the allowance shows cycles skipped in a row as one line, so that a real failure is seen.
- A delegated task runs in the persona its `focus` names. Until now it always ran in the standing persona of the agent.
- The guides of Aria no longer tell her to wait for each delegation, and `ORCHESTRATION.md` is readable again (broken characters).

---

## [4.1.0] — 2026-12-23 — She leads her agents, and you can see how she works

In short: agents work side by side and wake her when they are done; three diagrams show her architecture, memory and
identity; goals, tickets, results and directions have pages of their own; news is checked before the morning letter.

### Added
- `effort: long` for a background delegation: rounds that each fit the limits of a delegated turn, in one session, up to 40 rounds or 6 hours (`long_rounds`, `long_hours`), with a note after each. It survives a restart, starts only with room in the allowance and leaves one place free for short work.
- `message_background_delegation`: a word to an agent at work, read at its next round, and the answer to its question. A question wakes the one who asked, like a result.
- The page of a ticket shows the work agents do for it: rounds, last note, question and a stop button, as the chat page does.
- Background delegations run at once, three by default, in turn between the chats (`delegation.parallel`); a slow one holds up no other.
- The result of work handed on comes back once, as data, to the session that asked. A quiet chat is woken for it by a turn that begins with a server notice, on Telegram with one message; a job's work goes to the next work cycle; a goal or ticket the task names gets the event `delegation_result`. Bounds: `chain_max`, `quiet_hours`, `settle_seconds`.
- `list_background_delegations` shows all work an agent handed on, from any of its sessions and inside the memory classes, with steps, last note and what is below it. `cancel_background_delegation` and a button on the chat page stop work with everything below it.
- One rule for how far work is handed on (delegation, spawn, ticket queue, schedule): two steps, never back, never to an isolated agent, counted from stored records (`max_depth`, `per_task`).
- Column `aria_data.ticket_queue.work_state` (JSONB, default `{}`), added at the next start of the API.
- An idea can be followed: `brainstorm__follow_idea` (`POST /creative/ideas/{idea_id}/outcome`) says that it was chosen, dropped, or became a ticket, a post or a file that exists. It is an activity row, no new table, and works for old ideas. `GET /creative/ideas` reads them by period.
- Soul & Identity begins with what a person reads: letters and souvenirs, what she likes, who she is, how she works, then all files with a search by name. Title, first sentence and date come from the document, newest first; unread is marked, and each document has an address of its own. `reading` in `aria_models/workspace.yaml` declares the groups by patterns, so a new letter appears by itself (`GET /admin/files/reading`). Letters moved there from the results page; each page links to the other.
- `GET /admin/files/image/{root}/{path}`: the pictures of a document.
- Job `social_review` (daily, 19:15 UTC, agent `memory`): what the day's posts and reader digests taught, people and subjects in the knowledge graph, and a note that `social_brief` reads.
- Semantic memory holds what was really published and the digests of what readers said, in the category `social`. A digest is marked as readers' words.
- Social > Never posted: texts that were written but never published. No list of posts, brief or review shows them, and none can become a draft.
- The owner's Telegram chat is not archived within 72 hours of its last message; the clean-up jobs took it after 12.
- The check of outgoing text sees a private address at the end of a sentence.
- Job `morning_letter` (07:30 in Zurich): Aria writes to the owner on Telegram: up to three checked news items, her
  yesterday and one question. Sent once a day, not when it is more than three hours late, and stored in the Telegram chat.
- Job `world_check` (06:50 in Zurich): another agent opens each address of the news digest and writes what the page
  supports. A link it does not support does not go out in the letter.
- `deliver_to: owner_telegram`: a job's answer is sent to the owner's chat.
- A job's schedule may name a time zone: `CRON_TZ=Europe/Zurich 0 30 7 * * *`. Without one it is UTC, as before.
- `/summary`, `/compact` and `/help` in every chat, Telegram included.
- Operations > How she works > How memory works: her memory as boxes and lines from the sources to who uses it, with the counts of a period, the state of the jobs and how long each store keeps its rows (`GET /memory-flow`).
- How memory works follows the rules of the architecture diagram: Hide idle, "N idle", Trace and Clear, a refresh every 30 seconds. Kinds, jobs and stores follow the data: a new one appears under its own name. It stands on Home too, read when it comes near the screen and folded on a phone.
- Operations > How she works > Soul and identity: how her files, her guidance and what the server adds become a session, which agent gets what, what comes back, and the hard rules she cannot change apart from the guidance she may leave (`GET /identity-flow`). Sizes, last changes, sessions, turns and refusals; no text of a file. Also on Home, after How memory works.
- Directions: a short list all of Aria's sessions read at every turn. One sentence of what the owner wants, noted from his chat or added on the page Memory > Directions, crosses to her scheduled and delegated sessions; her own intentions are kept apart. The chats stay private. New table `aria_data.directions`.
- Page Results (`/results`, Work menu) and `GET /results`: one document for each finished ticket, letters, and news with its source, newest first, with one sentence each. Read and unread are kept in the browser.
- One folder per ticket: `api_client__write_artifact` takes `ticket_id` and writes to `tickets/<ticket_id>-<short-title>/`; `result.md` is the one file to read. Work cycle, delegates and the ticket queue use it. New category `letters`.
- `api_client__archive_artifact` moves a working file to `archive/<year-month>/` without consent; the old path still reads it, `undo` brings it back, and it is removed after 90 days.
- Machine files of `aria_memories/` clean themselves: `retention.files` of the workspace catalog, run hourly by the API; `cleanup_commands.py workspace-files` shows the next pass.
- `scripts/tidy_workspace.py` brings an older `aria_memories/` into the short set of folders: dry run by default, with a manifest that undoes it.
- `tickets__list_tickets` answers one short line per ticket with `total` and `by_state`; a list with every description had filled a whole turn. `full: true` gives every field.
- Tickets and goals are one list: a change of a ticket is written on its goal or proposal in the same transaction, and a new ticket is a goal too. Private tickets are not in the goal list. Criteria of a ticket stand in the goal's text, where the work cycle ticks them.
- The analysis of a ticket: scope by MoSCoW (its "must" items are the criteria), risks, opportunities, references and, for larger work, SWOT. `tickets__analyse_ticket` and `POST /tickets/{id}/analysis` write it; the ticket page shows it. A help, not a gate. The job `ticket_analysis` (daily, analyst) fills it in for at most three tickets nobody has begun.
- A larger ticket can be split into at most five steps in the call that analyses it. Each is a sub-ticket and a goal; the ticket's progress is counted from them, it goes to review when all are done, and its page shows each step with its state, who works on it, the last result and its files. `tickets__list_tickets({"to_do": true})` suggests the next work.
- Semantic memory holds what the analysis of a ticket says (risks, opportunities, references, and what was learned once it is closed) as a snippet of its own that links to the ticket's; steps link to the ticket they belong to.
- The Tickets page shows the executor's queue, the last results and Aria's own schedule.
- Jobs `world_watch` (daily: AI, local models, Switzerland, the world) and `notes_tidy` (weekly: one folder of the notes).
- The sandbox has a workspace that stays (`/workspace`), data and web libraries, and `pip install` through the filtered route.
- The RPG page reads the party, the sessions and what was said; its graph stops at the story.
- Background delegation: an agent hands a task on and continues; the chat page shows the task as a card.
- Memory v2: semantic memory as short linked snippets (`scripts/memory_v2.py`). The rows they replace are deleted; test chats, work papers and near-copies are not kept.
- Knowledge graph counted from the records every three hours, and a memory graph of recorded links instead of shared categories.
- Sentiment sync v2: a queue instead of a comparison of texts (`SENTIMENT_ENGINE_SYNC_V2`).
- `catch_up: true` runs a job once after a start when its time was missed.
- The backup holds `.env` and the login tokens in `private_config.tar.gz`, not encrypted. An export leaves that file out.
- Read-only source/ticket preview into the editable chat draft, without automatic sending.
- Session-owned text/image/PDF attachments, bounded local parsing and OCR integration, explicit provider-bound Send, history/export metadata and private/orphan/final-session cleanup.
- Optional independently authenticated external peers, explicit task-context grants, ordered replay/cancellation and distinct chat attribution; no new supervisor or mandatory handoff.

### Fixed
- The README begins with what Aria is and three pictures; the details moved to ARCHITECTURE.md. It no longer says that the pages
  load scripts from public CDNs: they ask no other host. The diagrams write "every 6 h" where a raw schedule stood.
- An answer that was empty is asked for again in the form the task wants. The first morning letter had become a report on the
  job, because the question asked "what you found and what is missing".
- A turn that ends without an answer (empty text, or a tool call printed as text, also cut off) is asked once more, also after its budget is used, and is then recorded as not done with the plain reason: turn, job, delegation and ticket run. A printed call is never run.
- A model that did not answer is said in those words instead of "interrupted". A provider that refuses the tool schemas (`structural_tag grammar is over 65536 bytes`) is asked again through the router.
- The chat page shows no raw call as the answer of delegated work: it says that there is none and why, with the sub-session and "Ask again". The block of delegated work stands at the turn that started it, with one line at the top while it is out of view. Long titles in the session list end before the buttons.
- Creative Pulse says only what is known. Its success rate counted saved rows, so a failed call was a success; "ideas=n/a" was never filled; a tool used months ago could read "none yet". It now shows the ideas and what became of them, "not said" where nobody said it, when each creative tool was last used and which agents hold it.
- The tools of brainstorm, experiment, fact-check and community offer the arguments their code takes. Before, `quick_check` and `compare_sources` failed on every call made as described, and a verdict, a hypothesis or a conclusion could not be given.
- Soul & Identity uses the whole window, and its text wraps: no line is cut off at the right. On a phone it shows one thing at a time: a list, the document, back.
- The file browser no longer lists or opens a link that leads out of its folder.
- A long chat no longer forgets its older part: before messages leave the request they are folded into a summary of that chat. Until now they were dropped without a word, and the "conversation summary" near the token limit was made from the activity log and never reached the model.
- The user message of the running turn is never dropped. A turn with large tool results could lose its task and answer with a greeting. The tool results are shortened first, and one result takes at most an eighth of what the model takes; the stored result stays whole.
- `memory_compression__compress_session` says what it reads: the activity log, not a conversation.
- Direct access to a memory checks the reader's class.
- Preserve attachment-session HTTP refusals and their response details.
- Keep the chat's explicit agent filter independent of the selected conversation; discard obsolete navigation responses.
- Use the available chat viewport on desktop and phone, with softer shared light surfaces and contrast checks on sampled text.
- Discover newly running conversations and refresh their stored transcript on completion without replacing active streams or unchanged expanded activity.
- Preserve cumulative reasoning and ordered activity boundaries for newly stored non-streamed chat turns.
- Resolve manifest dependency edges after all skill graph nodes exist.
- Preserve recorded local participants and participant-specific tool results; retain real swarm measurements through cache loss and archival, with honest unknowns for legacy records.

- A message written in the chat while a turn runs is no longer lost: it waits under the conversation, can be edited or removed, survives a reload and is sent once when the turn ends. A refused message keeps its reason and a Retry.
- The chat shows a running turn at work, also one started elsewhere: elapsed time, tool calls as they are stored, and the agents it handed work to with their sub-sessions. A streamed answer is drawn block by block and followed to its end.
- A turn that fails, is cancelled or loses its process is closed with a message that says so, and the chat takes the next message. A busy session answers 409.
- Ending a private chat deletes the work it handed on. Its helpers are private; it cannot start a roundtable or a swarm or write into a kept session.
- Numbers in the weekday field of a job follow cron (0 and 7 are Sunday), an interval counts from the last run, and "Run now" runs a disabled job.
- Job changes made on a page reach the engine within 30 seconds.
- Sentiment history, cache analytics and pattern detection leave out what the reader may not see.
- A model that does not answer within 90 seconds is asked once more.
- `browser__snapshot` answers in seconds, with the headlines and the text, and calls a refusal a failure.
- A sandbox file that was not written is a failure. Until now the tool answered success.
- A roundtable is refused while its topic still holds a placeholder.
- Pillow is 13.0.0 in the API image: 12.3.0, which reads the pictures sent in the chat, has critical security holes. The daily advisory scan is on.
- A page that is opened while the API restarts says so and fills in by itself; it no longer shows 0 and a parse error.
- Social > Telegram shows the conversation with Aria. The listener remembers its chat after a restart and refuses the bot's own number as the owner's.
- The roundtable page counts discussions only. A scheduled run that got none is shown as that, with the reason.
- The request filter no longer takes "; she" for a shell command, and leaves the text of tickets and roundtable topics alone.
- A refused tool names the specialist that has it; a background task for an agent without the named tool is refused before it starts.
- A goal or ticket is found by `goal-<id>` with the long id too.
- A tool call that answers with a failure is logged as one. The pipeline `social_engagement`, which called a method that does not exist and had no editor, is removed.
- The menu: Timeline is with the graphs, Activities and Thoughts are under Browse. The Queue manager page is gone.
- Lessons say whether a fix is known. The effectiveness percentage is gone: nothing ever measured it.
- Telegram without `TELEGRAM_CHAT_ID` reads no messages.
- Activities about commits and comments are no longer copied into the social posts. A social post with an unknown platform (`auto`, `internal`) is refused with the list of the known ones.
- Adding a knowledge graph entity whose name and type exist updates it. Until now each call made another copy.

### Removed
- Eleven old pictures in `images/`: posters made by an AI and dashboard pages of February that no longer look like this.
- Settings that nothing read: the X cookie login, SMTP, NUC and Tor proxy names.

### Changed
- `world_watch` runs at 06:15 in Zurich instead of 07:30 UTC, and after a start when its time was missed. Each day it adds
  AI policy, security or sustainability, in turn.
- `notes_tidy` archives instead of asking for a delete that the consent gate always refused. `maintenance_cycle` logs an activity and writes no file.
- The file a goal update names as `deliverable_path` is kept as an event of its ticket.
- The knowledge graph query log is kept for 90 days.
- A turn started by an external peer has no tools and no slash commands.
- Entity and traversal caches default to 24 hours, with scoped keys, source-age metadata, refresh race guards and immediate local invalidation. Other processes can remain stale until expiry or explicit refresh.

### Known limits
- Archive search by meaning is held: the endpoint answers 503. Archive search by text works.

---

## [4.0.1] — 2026-12-20 — Security hardening

### Security
- API and admin authentication now fail closed whenever keys are missing.
- Dashboard HTML and JavaScript no longer expose the API key; chat WebSockets use short-lived session-bound tokens.
- Turn-signature replay is blocked with a nonce and a one-use signature cache.
- Browser automation denies private LAN addresses unless an explicit `ARIA_BROWSER_LAN_CIDRS` allowlist is configured.
- API, dashboard, Traefik and optional monitoring/admin ports bind to loopback by default.
- Application ports may be bound to one operator LAN address; monitoring/admin ports remain loopback-only.
- Grafana and pgAdmin require non-empty passwords instead of fallback credentials.

---

## [4.0.0] — 2026-12-20 — Production rebuild and portable model routing

### Added
- Linux systemd Ollama host-unit rendering.
- A Docker-native Ollama fallback profile and portable host-model guidance.
- A verified 768-dimension Nomic embedding route through LiteLLM.
- Modular third-party notice pages split by Python packages, images, models, front-end libraries and licence policy.

### Changed
- The model catalog remains the source of truth for Nomic embeddings, Qwen2.5 sentiment fallback and MLX Qwen3.5 sentiment.
- Retention, provider balances, flow, model routing and operator wording use configuration rather than copy-specific assumptions.
- The live instance was rebuilt from a fresh `main` clone and its data restored only after a successful scratch rehearsal.
- The README no longer repeats a product version; `aria_engine/version.py` remains the one version source.

### Verified
- Fresh-clone scratch stack: health, catalog, provider balances, architecture flow and three chat cycles passed.
- Live rebuilt stack: API, web, database, LiteLLM, engine, brain and Traefik healthy.
- Three live chat cycles and memory embedding warmup passed.
- Architecture compliance: 0 errors.
- MLX Qwen3.5 sentiment route returned `200`.
- Nomic embedding route returned 768 dimensions.

### Deferred
- OAuth and public website exposure remain inactive.
- Security hardening and public exposure are intentionally not enabled for this local operator setup.

---

## 2026-12-19 — Tickets, memory scopes, the allowance, one dashboard

**Theme:** Work becomes tickets, memory says whose it is and whether it still holds, the daily requests are shared out, the guards leave a record, and the dashboard is put in order. Installed in several deploys on 18 and 19 December. What each change means for Aria, in her tool vocabulary: [aria_mind/CHANGES.md](aria_mind/CHANGES.md). What an upgrade needs: [UPGRADING.md](UPGRADING.md).

### Added
- **Tickets.** One catalog (`aria_engine/tickets/tickets.yaml`) for states, kinds, checks and limits; ticket tables, and routes under `/tickets`. A goal or a proposal she writes is a ticket in the same transaction; experiments and fact-check claims are ticket kinds. A ticket carries criteria with two marks (hers, and the server's from a check), links, runs, events and its cost in provider requests and tokens. Sprints with dates and capacity, and sub-tickets, can be stored.
- **A `tickets` skill of 19 tools** beside her goal, sprint and hourly tools, which all stay.
- **An executor with a queue.** It runs the tickets she queues, and nothing else: the specialist gets the whole ticket, the result comes back as one event on the ticket.
- **Her own schedule.** She puts a recurrence (every day, every week) or one time on a ticket; the executor queues it when due, charged to her own share.
- **Memory validity.** A semantic memory can be marked as superseded and the mark can be contested; the memory stays readable and recall sends the correction in its place.
- **Recall policy and recall log.** Recall follows a policy by session type and agent; a log keeps what was put into a turn, by ids, for 30 days. A chat answer shows what recall put into its turn.
- **Memory scopes.** Memories and sessions carry `owner_id`, `sensitivity` and `provenance`; one filter decides what a reader gets, and an answer counts what was withheld.
- **A private session.** Not archived, not scored, not used for seeding; its messages are deleted when it ends.
- **Memory pages.** A browse by class, source and time, a review queue and a health view, all read only. A daily row of data health with a retrieval canary.
- **Her workspace.** One index of her files with a mark keep or scratch, one search over her files and the source she may read, and a receipt for every write (bytes, lines, hash).
- **The allowance.** The engine reads the provider's daily limit of free-model requests and shares it out (`allowance:` in `aria_models/models.yaml`): reserves for the operator's chat and the operator's jobs, the rest hers. She reads it with `api_client__get_allowance` and in one server-written line of each work cycle, and moves requests inside her own share (hold, advance). A page shows the allowance and why a job failed or was skipped.
- **The live architecture.** `GET /flow` answers the architecture as nodes and edges with the counts of a period, `GET /flow/node/{id}` the inside of one node; the page `/architecture` draws them.
- **A trace through the layers.** `GET /flow/trace?from=<id>` follows a job, an agent, a skill, a tool, a route, a table, a store group or one conversation through every layer in both directions. A step is `measured` (stored rows, with a count) or `declared` (read from the code by `src/api/declared_map.py`, no count): no request from a skill to the API is stored. The page has a filter, lights the path, tells reads from writes, marks the guards, and `/architecture?trace=<id>` opens with a trace lit; an open conversation of the chat links to its own. The diagram's layers, boxes, kinds of line and store groups are read from the catalog, and every ORM table is in one group.
- **Requests are measured.** The API records each request in `aria_engine.request_log` (route template, status, duration, caller kind, skill and tool, tables the ORM read and wrote; no content, address or key; 14 days). `GET /flow/measured` reads it, and the diagram and its trace show a tool → route → table step as measured wherever rows exist. The diagram also hides what did not move by default, lights an item's relations when it is pressed, and draws both triggers through the chat engine, the guards at the API's entrance with their refusals, her model gateway, the providers and models, and five endpoints outside (the web, the code sandbox, X, Moltbook, Telegram). Home's three questions carry colours, its External Services block is gone, and System Health names an optional service that is not installed once instead of as DOWN.
- **Every model call goes through the LiteLLM service.** The model gateway (`aria_engine/llm_gateway.py`) keeps its guards and now sends a request to the LiteLLM service when the catalog entry of the model says `routeSkill: litellm` (every entry does); the service routes it to the provider. Before, the gateway called the provider itself and only embeddings and the sentiment scorer used the service. The service returns the name that was asked for, so `model_usage.response_model` is left empty for calls that pass it.
- **Pattern findings in their own store** (`aria_data.pattern_findings`), and a Patterns page that ranks what recurs.
- **Lessons** counted from stored failures without a model call; one call that returns what a review job or the social brief reads.
- **Generated reference pages** (`docs/reference/`: routes, tools, jobs, models, tables) with a test that fails when one is out of date; the map of every document (`docs/index.md`); `docs/operations/`; `docs/decisions/`; `UPGRADING.md`.
- **Operator commands**: a doctor for the settings file, a generator for it, an export and an uninstall (`docs/OPERATOR_COMMANDS.md`). A new instance shows a set-up checklist and empty states.

### Changed
- **`/tickets` is the one work page**: the activity chart first, views by kind, proposals decided there.
- **Home** opens with headline figures beside the ticket activity chart, and the live architecture under them.
- **One Agents page** (the manager, the pool and its performance as tabs) and **one Models page** with three tabs; the old addresses lead to them.
- **The menu** shows families; a page of a family shows its sibling pages as a strip of tabs. Every old address is two clicks away at most.
- **The Operations Hub and the Services page are folded in**: `/operations` leads to Home, `/services` to the architecture page.
- **Pattern detection** reads tickets, job runs, tool calls and memories, and no longer writes its findings into semantic memory.
- **The cache pages** show counters by process; **Performance** shows each run of her review jobs with the tickets of its period.
- **Work cycle.** For each step she chooses to do it herself or to delegate it. There is no fixed count of tool calls; the allowance is the measure. Her cycles spread over the 24 hours, and a cycle without room is skipped, not failed.
- **Public posts** are sent from a stored draft only (`draft_id`), by another agent than the one that wrote it.
- **Delegation** returns the delegate's answer; its transcript is read with a tool of its own, also in later sessions.
- **Sentiment** is scored only for messages a person writes in an interactive session.
- **One source for each fact.** The engine's limits are one group; shared variables have one reader (`aria_engine/env.py`); a skill has one manifest; her workspace's categories and limits are in `aria_models/workspace.yaml`; the version is written once (`aria_engine/version.py`).

### Fixed
- Twelve tools answered ok although nothing was stored. A failed write now names what was not stored, why, and what to do next.
- `performance__log_review` failed on every call; `unified_search__memory_search` always returned no result; `schedule__list_jobs` was always empty; a semantic search with a rare category returned nothing.
- The skill list differed after each restart; a roundtable's session and turns were deleted about an hour after it ended.
- Seven dashboard pages showed figures that were invented or read from the wrong field; they show what the API gives, or "not available".

### Security
- Every request of a turn is signed with the identity of its agent.
- Schema changes are numbered steps; each runs once and leaves a row in `aria_engine.schema_steps`.
- A refusal of a guard (consent gate, signed identity, allowance, memory scope, private session, a path outside `aria_memories/`) is stored as one security event; the Security page opens with one line for each guard.
- One generated inventory of every package, image, model and front-end library, checked against a licence list (`THIRD_PARTY_NOTICES.md`). A job that looks the inventory up in a public advisory database ships disabled.
- The dashboard sends security headers and a content policy with every page, sanitises Markdown, and forwards a write only when it comes from one of its own pages.
- A key in a query string never reaches a log line.

### Cleaned up, exported first
- Exact copies in semantic memory were merged: 37,671 rows became 12,479.
- The copies of activity records in the table of tool calls, made since September, were removed; skill statistics count tool calls only.
- The tracing module and engine metrics that nothing wrote are gone, as are six unread `skill.yaml` files and the menu entry for a Moltbook page that never came.

### Built, not active until a maintenance window
- Deferred loading of tools and reference sections (`ARIA_DEFERRED_LOADING`).
- Reading goals and proposals from ticket rows (`GOALS_READ_FROM_TICKETS`).
- A history of the files of her workspace: it needs the git program in the API image.
- Front-end libraries served by the dashboard itself instead of public CDNs.

---

## 2026-12-13 — Sprint 11 (aria_v3_131226)

**Theme:** Recovery (NAS backups), then everything two months of unattended running exposed. Details, evidence and tickets: `aria_souvenirs/aria_v3_131226/`.

### Fixed
- **NAS backups had stopped on 2026-09-26** while the job reported success. Local snapshot (03:15) and NAS delivery (04:00) are now separate launchd agents; delivery is SHA-256 verified and failure exits non-zero; local runs rotate after 7 days only once verified on the NAS. `aria_memories/` is included.
- **About two-thirds of scheduled runs failed at the model call:** tool calls were sent without `"type": "function"`, which strict providers reject. The gateway now adds it to every outbound tool call.
- **Semantic search always returned zero results** (`memories` vs `results` response key) in `unified_search` and `cognition.py`; archive search called a route that does not exist.
- **Persona (focus) switching never took effect:** unauthenticated skill client, non-existent default agent, overlay never loaded into any prompt, agent routes 404 after an API restart.
- Tool call/result pairing in replayed history (duplicates, pairs split by eviction, ids reused across turns).
- `input_guard` crash on detection; `conversation_summary` result not serializable; `schedule.create_job` reporting rejected jobs as created.
- Prompt file cache refreshed only the first file; goal prose rejected by the request body scanner; agent pool visible half-loaded during reload.
- Tool calls cut off mid-JSON were replayed and rejected on every later turn; chat layout on phones (wasted margins, clipped model selector).

### Security
- Consent can no longer be supplied in tool arguments.
- API client refuses dot segments in paths (a goal id could reach other routers).
- Artifact routes are contained to `aria_memories`; `memory/HEARTBEAT.md` is not writable through the artifact API.
- Sandbox removed from the backend network; Docker socket proxy on a network shared with the API only; browser skill refuses internal addresses.
- Only the dashboard (admin key added by the web proxy) can take a goal off hold.
- Sandbox internet goes through `sandbox-egress`, a proxy that connects to public addresses only; the browser may open the dashboard and LAN but not container addresses.
- TLS 1.3 minimum; Traefik 3.1.7 → 3.8.2; browserless 2.42.0 → 2.66.0; running third-party images pinned by digest.

### Added
- Read-only source access for Aria: `api_client__list_source`, `api_client__read_source` (`/source/tree`, `/source/file`).
- Proposal tools registered again (`propose_improvement`, `get_proposals`, `get_proposal`); they had not been callable since the move to manifest-declared tools. Reviewing a proposal is operator-only.
- Per-iteration activity boundaries in chat messages; thinking panels and tool cards render separately and in order.
- Guardrail labels in skill telemetry (`ConsentRequired`, `CapabilityDenied`, `FailureCapExceeded`, `DelegationBlocked`, `UnclassifiedToolError`) and `guardrail_blocks` in `/skills/stats`.
- Optional `deliverable_path` check on goal updates; sprint board auto-refresh.

### Changed
- Work-cycle contract: progress is counted against acceptance criteria, operator-blocked goals are parked and never re-created, explicit goal selection, no unverified "deployed" claims in public posts.
- `TOOLS.md`, `SKILLS.md`, `AGENTS.md` and 28 `SKILL.md` files name only registered tools, in callable form; a test enforces it.
- Public channels: a `publisher` agent declared `isolated` in `AGENTS.md` holds exactly `moltbook`, `social` and `x`; those two skills are exclusive to isolated agents. `creator` writes drafts and answers, `publisher` checks, sends and reports what readers said. The main agent neither writes nor posts.
- Moltbook: the verification question is answered by the agent instead of a parser, a post is reported as published only once Moltbook confirms, and `POST /social` stores a `moltbook` or `x` row only with the platform's id.
- New `x` skill (official API v2, OAuth 2.0) with a monthly budget enforced in code (`X_MONTHLY_BUDGET_USD`, default 5). Inactive until `X_CLIENT_ID`/`X_CLIENT_SECRET` are set and the account is connected with `scripts/x_authorize.py`.
- Agent models in `AGENTS.md` and prompt documents name only ids present in `models.yaml`; a test enforces it.
- Scheduled jobs run as the agent that owns the work (`devops`, `memory`, `creator`, `publisher`); `aria` keeps orchestration. A test fails if a job names a tool that does not exist or that its agent does not hold.
- `agent_manager__spawn_focused_agent` runs the task as a declared agent (`devops`, `analyst`, `creator`, `memory`) with a bounded tool loop; new `agent_manager__start_roundtable` and `security_scan__scan_directory`.
- Social loop led by the orchestrator: `social_brief` (aria) decides topic, answers and X plan and records readers in the knowledge graph; the writer drafts every text; the publisher sends. Dashboard social page shows the X budget.
- Local models are used for embeddings and sentiment only; the `ollama` skill default resolves through `models.yaml`; `OLLAMA_MODEL` is no longer read.

---

## 2026-09-25 — Sprint 8/9/10 wrap-up (aria_v3_250926)

**Theme:** Full-day production recovery + hardening pass, closed out with a live UI/UX audit, model-routing resilience fix, and a curated-memory (souvenirs) semantic search feature.

### Fixed
- Live chat streaming displayed a raw `{"message": "...", "user_name": "..."} ` JSON envelope from free-tier models under heavy tool-calling context; the existing unwrap fix only covered the non-streaming `complete()` path. Wired into `streaming.py`'s post-loop accumulator (persisted + live self-corrected via a new `corrected_content` field), and backfilled the one historical message still affected.
- Desktop nav (~10 items + status badge) overflowed past the viewport at common widths (e.g. 1648px), clipping the "All Systems Online" badge off-screen; widened the header's container and raised the collapse-to-hamburger breakpoint from 1100px to 1650px.
- `/agents` (Agent Pool) page was completely non-functional — silently-dropped Jinja blocks (`{% block head %}`/`{% block scripts %}` don't exist in `base.html`) meant its entire CSS and JS never rendered; page was permanently stuck on "Loading agents...". Same bug found and fixed in `heartbeat.html` and `sprint_board.html` (missing page header/action buttons).
- 12 CSS classes referenced across templates (`.section-card`, `.hero-compact`, `.btn-sm`, `.table-sm`, `.badge-secondary`, `.card-body`/`.card-footer`, `.stats-row`/`.stat-content`, `.subtitle`, and the site-wide footer's `.footer-*` classes) were never defined anywhere — added centrally to `components.css`.
- **Model-routing resilience:** `LLMGateway.complete()`/`stream()`'s fallback chain only advanced to the next candidate for "retriable" (timeout/network) errors; an auth failure, exhausted credits, or unresolvable model name aborted the whole request even with untried fallbacks (trinity/trinity_backup) available. Now falls through on any error.
- 6 of 11 agents in `AGENTS.md` referenced model IDs that no longer exist in `models.yaml` (`trinity-free`, `qwen3-mlx`, `qwen3-coder-free` — stale names from a prior schema version); corrected to real catalog IDs.
- **NAS backup silently broken for over a month:** a single stale SMB mount point (from 2026-08-09, never cleaned up after a failed `umount`) blocked every subsequent daily NAS push with a cryptic "Operation not permitted" error, while local Postgres backups kept succeeding every night — masking the problem. `aria_backup.sh` now clears stale `/tmp/aria_nas_backup.*` mounts before attempting a new one, and logs unmount failures instead of silently swallowing them.

- **Kernel skill health audit (`goals`, `sandbox`, `knowledge_graph`):** live invocation data showed `goals` and `sandbox` failing ~45–67% of calls overnight, not "historical blips" — root-caused and fixed all three:
  - `goals`: `create_goal` returns a human-friendly `goal_id` like `"goal-b97927e0"` (a `"goal-"` prefix + the first 8 hex chars of the UUID). Agents were calling `get_goal`/`update_goal` with just the bare 8-char hex prefix (no `"goal-"` prefix), which the API's exact-match lookup always 404'd on; the skill's local-cache fallback for `get_goal` also couldn't rescue it because it only did a dict-key lookup, never checking the cached goal's actual `id`/`goal_id` fields (unlike `update_goal`, which already did this correctly). Fixed both: `GET /goals/{goal_id}` now falls back to a prefix match on bare hex IDs, and `get_goal`'s local-cache fallback now searches by `id`/`goal_id` field, not just key.
  - `sandbox`: `run_code` conflated "the sandbox tool worked" with "the code I ran had a zero exit code" — a normal, expected outcome while iterating/debugging was being recorded as a *tool* failure, inflating health-dashboard error rates and tripping the per-tool circuit breaker (`MAX_PER_TOOL_FAILURES = 3` in `chat_engine.py`) after just 3 ordinary failed debugging attempts, actively blocking further sandbox use for the rest of the turn. `run_code`/`read_file`/`write_file`/`run_tests` now report `success=True` whenever the sandbox itself responded, while still surfacing `exit_code`/`stderr` in the result for the agent to act on.
  - `knowledge_graph`: agents were calling a hallucinated `get_entities` (plural) tool that was never registered — only `get_entity` (singular) and `query` existed, so every such call hard-failed with "Unknown tool". Added `get_entities` as a real, manifest-registered alias for `query()`'s list-entities mode, and clarified `query`'s tool-schema description/parameters to document that omitting `entity_name` lists/filters entities instead of traversing.

### Added
- **Curated memory search:** `aria_souvenirs/` (Aria's curated "keep this" archive — dated session snapshots + standalone reflective/creative pieces) is now embedded into the pgvector semantic-memory index (`aria_engine/memory_file_ingest.py`, `POST /api/memories/ingest-souvenirs`), making it searchable via `/memory-search` and pulled into chat context recall. Deliberately does NOT touch `aria_memories/` (Aria's raw working notes/logs/drafts, managed by her own memory-compression skills) — that boundary matters for preserving her own curation choices. Importance weighting: standalone identity/creative pieces are treated as evergreen (0.65); dated engineering-session snapshots decay gently with age (0.995/day, floor 0.2) so old sessions fade into the background instead of competing equally with recent work.
- `tests/unit/test_llm_gateway_fallback.py` and `tests/unit/test_llm_gateway_envelope.py` — first-ever coverage for the fallback-chain and envelope-unwrap logic (previously 0%).

### Changed
- `llm` skill's `focus_affinity` corrected from non-standard values to `["orchestrator"]`, matching other cross-cutting L2 utility skills.

---

## 2026-02-27 — Sprint (aria_v3_270226)

**Theme:** Session/artifact integrity guardrails, self-healing resilience, infrastructure hardening, memory accessibility.

### Added
- **S-45 (E20):** Self-Healing Phase 2–5 — `api_client` retry migration (112 endpoint methods now use `_request_with_retry`), `LLMSkill` with `LLM_FALLBACK_CHAIN` and per-model circuit breakers, `HealthDegradationLevel` enum with degradation detection + job suspension logic, chaos tests (`tests/test_self_healing.py`) covering backoff, circuit breaker, LLM fallback, and activity resilience.
- **S-44 (E20):** `aria_memories/HEARTBEAT.md` — read-accessible operational guide for cron jobs; `cron_jobs.yaml` and `DEPLOYMENT.md` updated to prefer artifact path.
- **S-40 (E19):** `api_client.read_artifact_by_path()` helper for nested path resolution; `MEMORY.md` docs updated; regression tests added.
- **S-41 (E19):** `schedule.create_job()` now accepts `type` kwarg as alias for `action` — backward compatible.

### Fixed
- **S-39 (E19):** JSON artifacts validated before write (HTTP 400 on invalid JSON); `get_session_stats()` uses canonical `/sessions/stats` endpoint; work_cycle log enforces strict JSON schema; goal ordering fixed to `priority DESC`.
- **S-42 (E19):** `create_heartbeat` accepts `details` as `dict | str | list | None` — normalizes to `dict` before DB insert; eliminates 422 errors.
- **S-47 (P0):** LiteLLM schema isolation — removed `,public` from `search_path` in 4 locations; `ensure_schema()` creates `litellm` schema; eliminates cross-schema Prisma table leakage.
- **S-48 (P0):** LiteLLM port hardcoded as `:18793` in `index.html` and `services.html` — now uses `{{ litellm_port }}` from Flask context; `docker-compose.yml` injects `LITELLM_PORT` env var.
- **S-49 (P0):** `make up` now auto-bootstraps `stacks/brain/.env` via `check-env` prerequisite; `first-run.sh --auto` flag skips interactive prompts on fresh clone.
- **S-50 (E20):** Upgraded `aria-browser` from frozen `browserless/chrome:latest` (2-year-old SHA) to `ghcr.io/browserless/chromium:v2.42.0`; removed deprecated env vars.
- **S-51 (P0):** pgvector Python package added to `pyproject.toml`; pg16→pg17 + pgvector 0.8.0→0.8.2 upgrade; HNSW indexes for `semantic_memories` and `session_messages`; Alembic migration `s52_pg17_pgvector_hnsw_upgrade.py`.
- **S-03 (Audit / Breaking):** `session_manager` skill — removed file-based helper functions (`_flatten_sessions`, `_is_cron_or_subagent_session`, `_epoch_ms_to_iso`) during DB migration; `tests/skills/test_session_manager.py` fully rewritten with 16 DB-backed tests using `AsyncMock` on the API client (tests were previously broken and could not be collected by pytest).

### Changed
- **S-43 (E20):** Identity manifest `identity_aria_v1.md` updated to v1.1 with sprint learnings (pre-existing at sprint start).

---

## [3.0.0] — 2026-02-21 (Multi-Agent v3 — Roundtable, Swarm & Artifacts)

**Theme:** Multi-agent orchestration, file-based memory artifacts, per-agent mind configuration, production hardening.  
**Philosophy:** "Aria as a CEO: delegates, discusses, synthesizes, remembers."

### Added — New Capabilities

#### Multi-Agent Roundtable & Swarm
- **Roundtable discussions**: structured multi-agent debates with rounds + AI synthesis
- **Swarm decisions**: iterative convergence protocol with consensus scoring
- REST API endpoints: `POST /engine/roundtable`, `POST /engine/roundtable/async`, `POST /engine/swarm`
- WebSocket streaming for real-time roundtable progress
- Session persistence in `aria_engine.chat_sessions` with proper UUID session IDs
- Slash commands `/roundtable` and `/swarm` in chat interface

#### Artifact File API
- New `artifacts.py` router: full CRUD for file artifacts in `aria_memories/`
- Endpoints: `POST /artifacts` (write), `GET /artifacts/{category}/{filename}` (read), `GET /artifacts` (list), `DELETE /artifacts/{category}/{filename}` (delete)
- Path traversal protection, category whitelist (20 categories)
- `api_client` skill extended with `write_artifact`, `read_artifact`, `list_artifacts`, `delete_artifact` tools
- Writable bind-mount on aria-api container for `aria_memories/`

#### Per-Agent Mind Files
- `mind_files` field on `AgentConfig` — each agent loads only relevant `aria_mind/*.md` files
- Default file sets per role: orchestrator gets all 8 files, sub-agents get 3-5
- Persisted in `agent_state.metadata_json` via `agents_sync.py`
- `prompts.py` dynamically assembles system prompts from agent's `mind_files` list

### Fixed
- **UUID session IDs**: Roundtable and Swarm now use proper UUIDs (was `roundtable-{hex}` / `swarm-{hex}`)
- **Agent Pool initialization**: `load_agents()` now called at startup with LLM gateway injection
- **Agent enablement**: All agents enabled on fresh deploy (was defaulting to disabled)

### Changed
- `aria_memories` volume mount changed from `:ro` to writable for artifact API
- `api_client` skill: added to `aria`, `memory`, and `aria_talk` agent skill lists
- Version bumped to 3.0.0 across pyproject.toml, deployment docs, and health endpoints
- Python badge updated to 3.13+ (was 3.10+)
- Documentation references updated from "local-first Apple Silicon" to multi-model routing

---

> **Version jump note:** v1.3.0 → v3.0.0 was intentional. The multi-agent architecture
> (roundtable, swarm, artifact API, agent pheromone scoring) was a ground-up redesign
> that warranted a major version bump. There is no v2.x release.

## [1.3.0] — 2026-02-20 (Schema Architecture & Swiss-Clock Audit)

**Theme:** Zero raw SQL, dual-schema ORM, comprehensive endpoint audit, 100% test coverage.  
**Philosophy:** "Every chain from DB to API to UI verified — Swiss-clock precision."

### Added — New Capabilities

#### Dual-Schema Architecture
- **ONE database** (`aria_warehouse`), **TWO schemas**: `aria_data` (26 domain tables), `aria_engine` (11 infrastructure tables)
- All 37 ORM models annotated with explicit `__table_args__ = {"schema": ...}`
- All 10 ForeignKey strings updated with schema-qualified prefixes
- `session.py` bootstraps both schemas on startup (`CREATE SCHEMA IF NOT EXISTS`)
- Migration SQL script: `scripts/migrate_schemas.sql`

#### Zero Raw SQL
- Converted all 46 raw SQL statements to SQLAlchemy ORM across 9 engine files
- Files converted: `session_manager.py` (17→0), `scheduler.py` (8→0), `cross_session.py` (7→0), `heartbeat.py` (4→0), `agent_pool.py` (3→0), `routing.py` (3→0), `auto_session.py` (2→0), `chat_engine.py` (1→0), `session_protection.py` (1→0)
- Only `SELECT 1` health probes and LiteLLM Prisma queries remain (acceptable)

#### Agent & Model CRUD System (v1.2 routers)
- `agents_crud.py` — Full agent lifecycle: create, read, update, disable, enable, delete, sync-from-MD
- `models_crud.py` — Full model lifecycle: create, read, update, delete, sync-from-YAML, `/models/available`
- Engine proxy routers: `engine_chat.py`, `engine_cron.py`, `engine_agents.py`, `engine_sessions.py`

#### 62 New Tests (462 total, 0 failures)
- `test_agents_crud.py` — 14 tests: full CRUD lifecycle + filters + sync
- `test_models_crud.py` — 13 tests: full CRUD + filters + sync + models/available
- `test_engine_chat.py` — 2 new tests: GET messages + 404 nonexistent session
- `test_engine_internals.py` — 33 unit tests: routing scoring (16), auto_session titles (6), session_protection (11)

#### Aria's Soul & Identity
- `PromptAssembler` wired into `create_session()` — assembles SOUL.md + IDENTITY.md + TOOLS.md
- Aria's personality, boundaries, and values loaded into every engine session

### Fixed — Bug Fixes

- **`session.py` health check** — queried `public` schema but tables are in `aria_data`/`aria_engine` → always "degraded". Fixed to query both named schemas.
- **`catalog.py` stub skills** — 6 manifest-only skills (brainstorm, community, database, experiment, fact_check, model_switcher) shown as "active". Fixed to check for `__init__.py` and mark as "planned".
- **`scheduler.py` duration_ms crash** — `get_job_history()` accessed nonexistent `ActivityLog.duration_ms` column → extract from JSONB `details` dict.
- **`scheduler.py` APScheduler serialization** — `add_job()` and `update_job()` passed bound method `self._execute_job` which APScheduler 4.x can't serialize → use `_scheduler_dispatch` module-level trampoline.

### Changed — Documentation Updates

- **ARCHITECTURE.md** — Database Isolation section: 3-schema layout with table counts
- **API.md** — Added 6 new endpoint rows + updated ORM section (37 models, two schemas)
- **STRUCTURE.md** — Added `aria_engine/` directory (26 files), updated routers (17→28), tests (462), models (37), DB schema notes
- **CHANGELOG.md** — This entry
- **MODELS.md** — Schema annotations per model documented

### Identified — Technical Debt

- 3 orphan models defined but unused: `AgentPerformance`, `EngineConfigEntry`, `EngineAgentTool`
- 4 engine modules built but not wired into production: `routing.py`, `auto_session.py`, `session_protection.py`, `cross_session.py`
- 6 skills are manifest-only stubs (planned, not implemented)

---

## [1.2.0] — 2026-02-XX (Cognitive Upgrade — "Make Her Better")

**Theme:** Deep cognitive improvements to make Aria more autonomous, self-aware, and capable.  
**Philosophy:** "She's not just a processor — she's a growing, learning entity."

### Added — New Capabilities

#### Metacognitive Self-Improvement Engine (`aria_mind/metacognition.py`)
- **NEW MODULE** — Aria now tracks her own growth over time
- Task success/failure pattern recognition by category
- Learning velocity measurement (is she getting faster? more accurate?)
- Failure pattern detection with adaptive strategy suggestions
- Strength identification (what is she best at?)
- Growth milestones with 13 achievement types (First Success → Grandmaster)
- Natural language self-assessment generation
- Persistent state survival across restarts via JSON checkpointing

#### LLM-Powered Genuine Reflection (`aria_mind/cognition.py`)
- `reflect()` now routes through LLM for genuine self-reflection
- Creates real internal journal entries, not just string concatenation
- Falls back to structured reflection when LLM is unavailable
- Includes metacognitive summary in reflection context

#### Intelligent Goal Decomposition (`aria_mind/cognition.py`)
- `plan()` now uses LLM + explore/work/validate cycle
- Skill-aware planning (considers available tools)
- Agent-aware planning (considers available agents)
- Falls back to intelligent heuristic when LLM unavailable
- New `assess_task_complexity()` for metacognitive task evaluation

#### Memory Consolidation Engine (`aria_mind/memory.py`)
- `consolidate()` — transforms short-term memories into long-term knowledge
- LLM-powered summarization of memory categories
- Pattern recognition across memory entries
- Automatic file artifact creation for human visibility
- `flag_important()` — mark critical memories for review
- `checkpoint_short_term()` / `restore_short_term()` — survive restarts
- `get_patterns()` — analyze cognitive patterns for self-awareness

#### Self-Healing Heartbeat (`aria_mind/heartbeat.py`)
- **Subsystem self-healing** — auto-reconnects failed memory, soul, cognition
- **5-minute goal work cycle** — match GOALS.md specification
- **30-minute reflection triggers** — automatic periodic self-reflection
- **60-minute consolidation triggers** — automatic memory consolidation
- Emergency self-heal after 5 consecutive failures
- Detailed subsystem health tracking

#### Pheromone Performance Tracking (`aria_agents/scoring.py`)
- **NEW CLASS: `PerformanceTracker`** — records agent performance over time
- Speed, success rate, and cost normalized scoring
- Session survival via JSON persistence to aria_memories/knowledge/
- Agent leaderboard with detailed stats per agent
- Module-level singleton `get_performance_tracker()`
- Auto-save every 10 invocations

### Changed — Enhanced Existing Systems

#### Agent Coordinator (`aria_agents/coordinator.py`)
- `process()` now uses pheromone-based agent selection
- Every agent call is timed and recorded for performance tracking
- Auto-detects roundtable needs and synthesizes multi-agent perspectives
- `get_status()` includes performance leaderboard

#### Cognition Processing (`aria_mind/cognition.py`)
- **Retry logic** — up to 2 retries with different approaches before fallback
- **Confidence tracking** — grows with successes, decays with failures
- **Metacognitive context injection** — Aria knows how she's performing
- **Performance metrics** — latency tracking, success rate, streak counting
- Enhanced `get_status()` with full metacognitive metrics

#### Agent Context Management (`aria_agents/base.py`)
- **Sliding window** — context auto-trims at 50 messages (was unbounded)
- Preserves system messages at context start
- New `get_context_summary()` for context status reporting
- Tracks total messages processed per agent

#### Pipeline Engine (`aria_skills/pipeline_executor.py`)
- **Parallel DAG execution** — independent branches run concurrently
- Wave-based scheduling: steps with satisfied deps run in parallel
- Falls back to sequential for single ready steps (no async overhead)
- Proper error handling for parallel failures

#### Memory Manager (`aria_mind/memory.py`)
- Short-term capacity increased from 100 → 200 entries
- `remember_short()` now tracks category frequency for pattern analysis
- Enhanced `get_status()` with consolidation data and top categories

#### AriaMind Core (`aria_mind/__init__.py`)
- Version bumped to 1.1.0
- New `introspect()` — full self-awareness report
- `think()` now records outcomes in metacognitive engine
- `initialize()` restores memory checkpoints and metacognitive state
- `shutdown()` persists all state (metacognition + memory checkpoint)
- Task classification for metacognitive tracking
- Enhanced `__repr__` with task count and milestone count

### Files Modified (9 existing + 1 new)
- `aria_mind/__init__.py` — Enhanced AriaMind class
- `aria_mind/cognition.py` — LLM reflection, intelligent planning, retry logic
- `aria_mind/memory.py` — Consolidation engine, pattern recognition
- `aria_mind/heartbeat.py` — Self-healing, autonomous action scheduling
- `aria_mind/metacognition.py` — **NEW** — Self-improvement engine
- `aria_agents/coordinator.py` — Performance-aware routing
- `aria_agents/scoring.py` — PerformanceTracker with persistence
- `aria_agents/base.py` — Sliding window context management
- `aria_skills/pipeline_executor.py` — Parallel DAG execution

---

## [1.1.0] — 2026-02-10 (Aria Blue v1.1 Sprint)

**Branch:** `vscode_dev` — 37 tickets across 7 waves  
**Architecture rule enforced:** `DB ↔ SQLAlchemy ↔ API ↔ Skill ↔ ARIA`

### Wave 1 — Foundation (TICKET-01, 02, 06, 07, 08)

#### Added
- Architecture enforcement layer: all data access now follows DB ↔ SQLAlchemy ↔ API ↔ Skill ↔ ARIA
- SQLAlchemy 2.0 ORM consolidation with dedicated `src/api/db/` module (models.py, session.py, MODELS.md)
- Alembic migration framework (`src/api/alembic/`)
- Dependency injection module (`src/api/deps.py`)

#### Fixed
- 7 critical bugs resolved (TICKET-06): runtime errors, data integrity, and startup issues
- `session_manager` skill crash on missing sessions (TICKET-07)
- Memory deque bug causing data loss on overflow (TICKET-08)

### Wave 2 — Skill Layer (TICKET-03, 10, 11, 12, 14)

#### Added
- `@logged_method` decorator for automatic activity logging across all skills (TICKET-11)
- 5-tier skill layering enforced: Kernel → API → Core Skills → Domain Skills → Agents (TICKET-03)

#### Changed
- Skill naming unified to `aria-{name}` convention across all 32 skills (TICKET-14)
- Eliminated all in-memory stubs — every skill now persists via api_client → API → SQLAlchemy (TICKET-12)
- Cleaned up all stale model references (`ollama/*`, hardcoded model names) (TICKET-10)

### Wave 3 — Operations (TICKET-09, 13, 16, 17, 20)

#### Added
- Structured logging & observability stack with `logging_config.py` (TICKET-17)
- `run_skill` service catalog with auto-discovery of all registered skills (TICKET-13)

#### Fixed
- All 11 pre-existing test failures resolved (TICKET-09)
- Cron jobs fixed, verified, and documented in `cron_jobs.yaml` (TICKET-16)

#### Changed
- Model naming decoupled from provider specifics — models referenced by alias only (TICKET-20)

### Wave 4 — Features (TICKET-05, 15, 21, 22, 23)

#### Added
- `agent_manager` skill (232 lines) for agent lifecycle management (TICKET-21)
- `telegram` skill (173 lines) for Telegram messaging via API (TICKET-22)
- Agent swarm refactor: permanent agents with coordinator delegation pattern (TICKET-05)

#### Changed
- Moltbook decoupled to Layer 2 social skill — no longer tightly coupled to database layer (TICKET-15)
- System prompt overhauled for clarity, accuracy, and tool references (TICKET-23)

### Wave 5 — Polish & Research (TICKET-04, 18, 19, 24, 25, 26, 27, 28)

#### Added
- `kernel/` layer: read-only constitutional core with YAML configs (TICKET-04)
  - `constitution.yaml`, `identity.yaml`, `values.yaml`, `safety_constraints.yaml`
- `sandbox` skill (138 lines) with Docker sandbox for safe code execution (TICKET-18)
- `stacks/sandbox/` Docker container (Dockerfile, server.py, entrypoint) (TICKET-18)
- MLX local model optimization with `tests/load/benchmark_models.py` (TICKET-19)
- Log analysis tooling: `scripts/analyze_logs.py` (TICKET-28)
- Gateway phase-out analysis document (TICKET-24)

#### Fixed
- WebSocket disconnect issue resolved (TICKET-25)

#### Changed
- Integrated insights from Google RLM paper (TICKET-26) and Anthropic skills guide (TICKET-27)

### Wave 6 — Cognitive Architecture (TICKET-34, 35, 36)

#### Added
- `working_memory` skill (228 lines): persistent session-surviving working memory (TICKET-35)
- `working_memory` API router (`src/api/routers/working_memory.py`) (TICKET-35)
- `pipeline_skill` (138 lines): cognitive pipeline execution engine (TICKET-34)
- `pipeline.py` + `pipeline_executor.py`: pipeline orchestration framework (TICKET-34)
- Pipeline YAML definitions in `aria_skills/pipelines/` (TICKET-34):
  - `daily_research.yaml`, `health_and_report.yaml`, `social_engagement.yaml`
- Self-diagnostic & auto-recovery system in `health/` skill (TICKET-36):
  - `diagnostics.py` — self-diagnostic engine
  - `patterns.py` — failure pattern recognition
  - `playbooks.py` — recovery playbooks
  - `recovery.py` — auto-recovery logic

### Wave 7 — Release & Quality (TICKET-29, 30, 31, 32, 33, 37)

#### Added
- `CHANGELOG.md` — this file (TICKET-29)
- Database migration script `02-migrations.sql` for v1.1 schema changes
- 400+ tests, 0 failures — full test suite review (TICKET-31)
- Environment configuration centralization analysis (TICKET-37)

#### Changed
- All documentation consolidated and updated to reflect v1.1 state (TICKET-29):
  - `STRUCTURE.md` — regenerated from actual directory tree
  - `README.md` — updated architecture, skills, models, test counts
  - `TOOLS.md` — skill list synchronized with aria_skills/ registry
  - `SKILLS.md` — all 32 skills listed with working/stub status
  - `AUDIT_REPORT.md` — sprint remediation status added
- Model configuration consolidated: `aria_models/models.yaml` is the single source of truth for 14+ models (TICKET-30)
- Production integration verified with data migration (TICKET-32)
- Website endpoint live testing validated across all 22 pages (TICKET-33)

---

## [1.0.0] — 2026-02-05 (Initial Release)

### Added
- Full autonomous AI agent platform with native Python engine
- 26 skill modules with BaseSkill framework (retry, metrics, Prometheus)
- FastAPI v3.0 API with 16 REST routers + Strawberry GraphQL
- Flask dashboard with 22 pages and Chart.js visualizations
- Docker Compose stack with 12 services
- PostgreSQL 16 with dual database isolation (aria_warehouse + litellm)
- LiteLLM model routing with 12 models (1 local, 9 free, 2 paid)
- MLX local inference on Apple Silicon (Metal GPU, ~25-35 tok/s)
- Multi-agent orchestration with CEO delegation pattern
- Goal-driven 5-minute autonomous work cycles
- 7 focus personas with automatic switching and delegation hints
- Roundtable multi-domain discussions via asyncio.gather
- Persistent memory and knowledge graph
- Prometheus + Grafana monitoring stack
- Traefik v3.1 reverse proxy with automatic HTTPS
- Tor proxy for anonymous research capability
- Browserless Chrome for headless web scraping
- Security middleware: rate limiting, injection scanning, security headers
- Source Available License
