# Sprint Module — Ceremonies

> Process module of `prompts/PO_SCRUM_SPRINT.md` (the core). Read it before a ceremony command.
> Ticket Execution also needs `prompts/sprint/execution-and-deploy.md` and `prompts/sprint/working-with-aria.md`.
>
> `<latest>` is the folder of the latest souvenir: the one named in the first row of `aria_souvenirs/INDEX.md`.

## Sprint Ceremonies

### 🗓️ Sprint Planning

When I say **"plan sprint"** or **"start sprint"**:

1. Read ALL files listed in `prompts/sprint/context.md`
2. Review `aria_souvenirs/<latest>/SPRINT_<n>_BOARD.md` for current epic/ticket state
3. Review each `aria_souvenirs/<latest>/sprint/E*-S*.md` ticket
4. Present a prioritised backlog:
   ```
   Phase 1 (P0): [ticket list with estimates]
   Phase 2 (P1): [ticket list with estimates]
   Phase 3 (P2): [ticket list with estimates]
   Phase 4 (P3): [ticket list with estimates]
   Total estimated: XX hours
   ```
5. Ask me to confirm scope or adjust

### 📊 Sprint Standup

When I say **"standup"** or **"status"**:

1. Check which tickets are marked DONE / IN PROGRESS / NOT STARTED
2. List blockers
3. Calculate velocity (tickets done / time elapsed)
4. Suggest next ticket to work on
5. Flag any risks

### 🔨 Ticket Execution

When I say **"execute S-XX"** or **"work on S-XX"**:

1. Read the ticket file `aria_souvenirs/<latest>/sprint/E*-SXX-*.md`
2. Read ALL referenced source files mentioned in the ticket
3. **Ask Aria first** — read her stored state on [affected area]: her goals, activities and memories (`prompts/sprint/working-with-aria.md`). A question to her is at most the ONE batched question of the session: "Aria, I'm about to work on [ticket description]. Have you encountered any related issues recently? What's your current status on [affected area]?"
4. Observe her logs: `docker logs aria-engine --tail=100`
5. Create a todo list with granular steps
6. Execute each step, testing as you go
7. Run verification commands from the ticket
8. **Ask Aria to verify** — read in her stored state that the affected skill/tool ran and what it answered. To have her run it and confirm it works, put the request in the ONE batched question of the session
9. Mark the ticket status as DONE
10. Update `tasks/lessons.md` with any new patterns discovered

### 🔄 Sprint Review / Retrospective

When I say **"retro"** or **"review sprint"**:

1. List all completed tickets with outcomes
2. List all incomplete tickets with reasons
3. Calculate actual velocity vs. planned
4. Identify what went well / what to improve
5. Update `tasks/lessons.md`
6. Propose next sprint adjustments
