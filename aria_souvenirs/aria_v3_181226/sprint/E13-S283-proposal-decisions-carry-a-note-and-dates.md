# S-283: A decision on a proposal carries a note, who decided and when; a lean list for the agent
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 3 | **Phase:** 2 (deploy batch 2, additive schema)
**Status:** Implemented on `s12/b2-c` (commit `62f3025`), 2026-12-18. Not deployed: the restart and the checks after it are the lead's.

## What this changes for Aria
- `api_client__get_proposals` and `api_client__get_proposal` answer four more fields on every proposal: `decision_note` (the operator's reason) and, once an approved proposal was carried out, `outcome_by`, `outcome_at`, `outcome_note`. `reviewed_by` and `reviewed_at`, which she already receives, are who decided and when. No field is removed or renamed.
- `api_client__get_proposals` gains one optional argument, `lean` (default false). With `lean=true` a row holds only `id`, `title`, `status`, `created_at`, `reviewed_by`, `reviewed_at`, `decision_note`, `outcome_by`, `outcome_at`, `outcome_note`: no description, code or rationale. Without it the answer is today's plus the four fields.
- From this deploy a rejection always has a reason: the route refuses a rejection without a note. The six proposals rejected earlier have none until the operator adds it on the page.
- Unchanged: `api_client__propose_improvement` (name, arguments, answer), `status`, `page` and `limit` of `get_proposals`, the tool names, and what she may do: she still cannot review, approve, reject, mark as implemented or delete a proposal, and cannot write a decision field. No tool is added (the publisher holds the tools it held), nothing is withdrawn, no file under `aria_mind/` changes: `TOOLS.md:66` ("Check answers with api_client__get_proposals") stays true.

Baseline for every line number and BEFORE text: branch `s12/b2-c` at `da8e25b`. Sources: the council's item A-3 (Aria's seat) and the work-tracking review, section 7; the figures were measured read-only by those reviews on 2026-12-18, not by this ticket. Every source line was re-read in the clone. In the tables of the Fix a cell holds the lines without their indentation (keep the file's), `<br>` separates lines, and an INSERT row adds its lines directly after the quoted line.

## Problem
1. **A decision stores no reason.** `PATCH /proposals/{id}` writes a status, a reviewer name and a time (`src/api/routers/proposals.py:113-115`); the table has no other column for it (`src/api/db/models.py:789-805`). Of 51 proposals 26 wait and 6 are rejected, none with a reason. Her rule is "Check answers with api_client__get_proposals. Do not propose the same thing twice" (`aria_mind/TOOLS.md:66`): she reads "rejected", nothing else, and proposes the idea again.
2. **Who decided is whatever the caller types.** The body field `reviewed_by` has a typed default (`src/api/schemas/requests.py:201`) and is stored as sent (`proposals.py:114`); the page types one name (`src/web/templates/proposals.html:131`), an unregistered client method another (`aria_skills/api_client/__init__.py:1906, 1923`). Yet the route knows who calls: only a request that passes `is_operator_request()` gets this far (`proposals.py:30-35, 101`; `src/api/auth.py:88-98`).
3. **Marking a proposal implemented overwrites the decision's date, and the outcome is not stored.** Lines 113-115 run for `approved`, `rejected` and `implemented` alike. Nothing says who carried a proposal out, when, or what was done, and the page has no control for it (`proposals.html:97-102`: two buttons, on waiting cards only).
4. **Reading the queue costs a page of code.** `GET /proposals` returns every column of every row (`proposals.py:77`; `Base.to_dict()`, `models.py:38-61`): a page of 25 averages 23,159 characters. `limit` (S-281) makes a page shorter, not a row.
5. **The page cannot say why and hides a refusal.** No note field; `reviewProposal` ignores the answer (`proposals.html:127-137`); the reviewer name is written into the page unescaped (`:105`), as are status, risk level and category (`:84-86`), two of which the agent writes (`src/api/schemas/requests.py:190-191`).
6. **The tool descriptions name no field**: "…the operator's decision on each (status: …)", "…including its status" (`aria_skills/api_client/skill.json:902, 919`).

## Root Cause
- The review route is the one of 2026-02-11 (`86beb61`): status, a name from the body, `NOW()`. The operator gate of 2026-12-14 (`0b5f516`) put `_require_operator()` in front of it and left what a review stores as it was, so the name still comes from the body although the gate has just established who is calling.
- "Implemented" was a third value of the same status write, not an event with its own fields; the model never had a column for a reason or an outcome.
- List and detail share one serialiser (`to_dict()`), and the list has no parameter that selects fields.

## Fix
### 1. Four nullable columns (no default, no index, no constraint) and the name of the role
`ensure_schema()` creates the table from the ORM and then runs the `_column_migrations` steps, so an empty database gets the columns from it alone (a test proves both paths); the init script stays equal to the ORM. The rows go before the `skill_invocations` comment, so rows another ticket appends at the end of the list merge without a conflict.
| File:line | AFTER THIS LINE | INSERT |
|---|---|---|
| `src/api/db/models.py:804` | `reviewed_at: Mapped[datetime \| None] = mapped_column(DateTime(timezone=True))` | `# S-283: reviewed_by and reviewed_at are who decided and when; below, the reason of the decision`<br>`# and what became of an approved proposal. Rows are kept: nothing expires a proposal or its`<br>`# decision, and GET /proposals?lean=true is the cheap way to read them.`<br>`decision_note: Mapped[str \| None] = mapped_column(Text)`<br>`outcome_by: Mapped[str \| None] = mapped_column(Text)`<br>`outcome_at: Mapped[datetime \| None] = mapped_column(DateTime(timezone=True))`<br>`outcome_note: Mapped[str \| None] = mapped_column(Text)` |
| `src/api/db/session.py:215` | `("aria_engine.agent_state", "rate_limit", "JSONB", "'{}'::jsonb"),` | `# improvement_proposals — the reason of a decision and the outcome of an approved proposal`<br>`("aria_data.improvement_proposals", "decision_note", "TEXT", None),`<br>`("aria_data.improvement_proposals", "outcome_by", "TEXT", None),`<br>`("aria_data.improvement_proposals", "outcome_at", "TIMESTAMP WITH TIME ZONE", None),`<br>`("aria_data.improvement_proposals", "outcome_note", "TEXT", None),` |
| `stacks/brain/init-scripts/01-aria-data.sql:484` | `reviewed_at TIMESTAMP WITH TIME ZONE,` | `decision_note TEXT,`<br>`outcome_by TEXT,`<br>`outcome_at TIMESTAMP WITH TIME ZONE,`<br>`outcome_note TEXT,` |
| `src/api/auth.py:85` | `return api_key` | (two empty lines)<br>`# The name under which a request that passes is_operator_request() is recorded (who decided).`<br>`OPERATOR = "operator"` |
- `src/api/db/MODELS.md:50`: the column list of `ImprovementProposal` gains `, reviewed_by, reviewed_at, decision_note, outcome_by, outcome_at, outcome_note` after `status`.
- **How `reviewed_by` and `reviewed_at` are treated.** They stay, and they are the "who decided" and "when" of a decision: the 21 decisions made so far hold them, and a second pair of columns would say the same thing twice. Two things change in how they are written: (a) the route writes the role it has just verified (`auth.OPERATOR`), never a body field; the field `reviewed_by` leaves the request schema, and a client that still sends it is not refused (unknown fields are ignored), its value is dropped; (b) `implemented` no longer touches them. Values written before this deploy stay as recorded, typed by the caller as they were: no backfill, nothing rewritten.
### 2. `src/api/schemas/requests.py` and `src/api/routers/proposals.py`: the decision, the outcome, the lean list
| File:line | BEFORE | AFTER |
|---|---|---|
| `src/api/schemas/requests.py:199-201` | `"""Request body for PUT /proposals/{proposal_id}/review."""`<br>`status: str`<br>`reviewed_by: str = "najia"` | `"""Request body for PATCH /proposals/{proposal_id}: the operator's decision, or the outcome.`<br>`note: the reason of a decision; for "implemented", what was done.`<br>`done_by: for "implemented" only, who carried it out (the operator when omitted).`<br>`Who decided is not a field: the route records the role it verified.`<br>`"""`<br>`status: str`<br>`note: str \| None = None`<br>`done_by: str \| None = None` (one empty line after the first) |
| `proposals.py:17` | `from auth import is_operator_request` | `from auth import OPERATOR, is_operator_request` |
| `proposals.py:30` | `def _require_operator(request: Request) -> None:` | `def _require_operator(request: Request) -> str:`<br>`"""Refuse anyone but the operator. Returns the name a decision is recorded under."""` |
| `proposals.py:35` | `)` | `)`<br>`return OPERATOR` |
| `proposals.py:65` | `per_page: int = 25,` | `per_page: int = 25,`<br>`lean: bool = False,` |
| `proposals.py:68` | `"""List proposals with optional status filter."""` | `` """List proposals with optional status filter. `lean` returns the short rows, without bodies.""" `` |
| `proposals.py:77` | `items = [p.to_dict() for p in result.scalars().all()]` | `items = [p.to_dict() for p in result.scalars().all()]`<br>`if lean:`<br>`items = [{name: item.get(name) for name in _LEAN_FIELDS} for item in items]` |
| `proposals.py:100-101` | `"""Approve or reject a proposal. Operator only: Aria cannot review her own proposals."""`<br>`_require_operator(request)` | the docstring and `decided_by = _require_operator(request)`, in the block below |
| `proposals.py:113-115` | `proposal.status = new_status`<br>`proposal.reviewed_by = body.reviewed_by`<br>`proposal.reviewed_at = func.now()` | the last five lines of the block below |
**INSERT** the constant after line 27 (`_FORBIDDEN_PATHS`) and the two functions after `_require_operator`; one empty line before the comment, two around each function, as in the file:
```python
# The lean list (S-283): enough to read the queue and the answers, without description, code or
# rationale. A column added later is not in it unless it is named here.
_LEAN_FIELDS = (
    "id", "title", "status", "created_at", "reviewed_by", "reviewed_at", "decision_note",
    "outcome_by", "outcome_at", "outcome_note",
)
def _record_decision(proposal, note: str | None, decided_by: str) -> None:
    """approved or rejected: the note, who decided and when. An outcome belonged to the earlier decision."""
    proposal.decision_note = note
    proposal.reviewed_by = decided_by
    proposal.reviewed_at = func.now()
    proposal.outcome_by = proposal.outcome_at = proposal.outcome_note = None
def _record_outcome(proposal, note: str | None, done_by: str) -> None:
    """implemented: who carried an approved proposal out, when, and what was done. The decision stays."""
    if proposal.status not in ("approved", "implemented"):
        raise HTTPException(
            status_code=409,
            detail=(
                f"Only an approved proposal can be marked implemented; this one is '{proposal.status}'. "
                "Approve it first. Nothing was stored."
            ),
        )
    proposal.outcome_by = done_by
    proposal.outcome_at = func.now()
    proposal.outcome_note = note
```
**AFTER** in `review_proposal` (lines 100-104 become the first block, lines 113-115 the second; lines 105-112, the lookup and the 404, stay between them):
```python
    """Approve or reject a proposal. Operator only: Aria cannot review her own proposals.

    approved, rejected: the decision with its note, who decided and when. A rejection needs a note.
    implemented: the outcome of an approved proposal (who carried it out, when, what was done).
    """
    decided_by = _require_operator(request)
    new_status = body.status
    if new_status not in ("approved", "rejected", "implemented"):
        raise HTTPException(status_code=400, detail="status must be 'approved', 'rejected', or 'implemented'")
    note = (body.note or "").strip() or None
    # Enforced here and not in the schema: the rows rejected before the note existed have none.
    if new_status == "rejected" and not note:
        raise HTTPException(
            status_code=422,
            detail=(
                "A rejection needs a note: say why in 'note', so that the agent can read the reason. "
                "Nothing was stored."
            ),
        )
    ...
    if new_status == "implemented":
        _record_outcome(proposal, note, (body.done_by or "").strip() or decided_by)
    else:
        _record_decision(proposal, note, decided_by)
    proposal.status = new_status
```
- **A decision** (`approved`, `rejected`) stores the status, `decision_note`, `reviewed_by = operator`, `reviewed_at = NOW()` and clears the three outcome fields: an outcome belongs to the decision it followed. A rejection without a note (missing, empty, blank) is answered 422 with a sentence, before anything is read or written. The rule lives in the route: six stored rows break it, and no constraint may be added.
- **The outcome** (`implemented`) stores `outcome_by` (the body's `done_by`, else the operator), `outcome_at = NOW()`, `outcome_note`, and leaves the decision as it is. `done_by` is what the operator states: the executor can be the operator, a developer session or an agent, and the route cannot know which; only the operator can write it. A proposal that is neither approved nor already implemented is answered 409 (today any status could be marked; no caller does it, the page had no control for it).
- `POST /proposals` and its schema are not touched: they hold none of these fields, so a new proposal cannot carry a decision. `GET /proposals/{id}` is not touched: `to_dict()` returns the new columns.
- **The lean list** is a fixed list of ten fields, so a column added later does not enter it by accident. Same paging, same envelope. It reads the same rows and leaves fields out of the answer: the cost it removes is her context, not the query (51 rows).
### 3. `aria_skills/api_client`: the argument and what the tools say
| File:line | BEFORE | AFTER |
|---|---|---|
| `__init__.py:1880` | `self, status: str = None, page: int = 1, limit: int \| None = None, **ignored: Any,` | `self, status: str = None, page: int = 1, limit: int \| None = None, lean: bool = False,`<br>`**ignored: Any,` |
| `__init__.py:1882` | `` """List improvement proposals. `limit` is the page size; omitted, the route's default applies.""" `` | `` """List improvement proposals. `limit` is the page size; omitted, the route's default applies. ``<br>`` `lean` asks for the short rows: title, status, dates, the decision and the outcome, no bodies. ``<br>`"""` (one empty line after the first) |
| `__init__.py:1888` | `params["status"] = status` | `params["status"] = status`<br>`if str(lean).strip().lower() in ("true", "1", "yes"):  # a model may send the word`<br>`params["lean"] = "true"` |
| `skill.json:902` | `"description": "List your proposals and the operator's decision on each (status: proposed, approved, rejected, implemented). Check this before proposing the same thing again.",` | `"description": "List your proposals and the operator's decision on each (status: proposed, approved, rejected, implemented). A decided proposal carries decision_note (the reason), reviewed_by and reviewed_at; one that was carried out also outcome_by, outcome_at and outcome_note. Check this before proposing the same thing again: lean=true makes that cheap.",` |
| `skill.json:910` | `"limit": {"type": "integer", "description": "Proposals per page (default: 25)"}, "page": {` | `"lean": {"type": "boolean", "description": "true: each proposal as id, title, status, created_at, the decision (reviewed_by, reviewed_at, decision_note) and the outcome (outcome_by, outcome_at, outcome_note), without description, code and rationale (default: false)"}, "limit": {"type": "integer", "description": "Proposals per page (default: 25)"}, "page": {` |
| `skill.json:919` | `"description": "Read one proposal by id, including its status.",` | `"description": "Read one proposal by id in full: its text and code, its status, the operator's decision (decision_note, reviewed_by, reviewed_at) and, once it was carried out, the outcome (outcome_by, outcome_at, outcome_note).",` |
The client sends `lean=true` only for a yes (`true`, `1`, `yes`, as a value or a word): any other call is the request sent today. Review and delete stay unregistered; the two unregistered client methods (`:1902-1930`) are not touched and are refused by the route as before.
### 4. `src/web/templates/proposals.html`: the note, the decision and the outcome, every value escaped
| Line | BEFORE | AFTER |
|---|---|---|
| 29 (INSERT after) | `.btn-reject:hover { background: rgba(239, 68, 68, 0.35); }` | `.proposal-decision, .proposal-outcome { font-size: 0.85rem; color: var(--text-muted, #888); margin-top: 0.75rem; padding-top: 0.5rem; border-top: 1px solid var(--border, #3a3a5e); }`<br>`.proposal-note { color: var(--text, #e0e0e0); margin-top: 0.25rem; white-space: pre-wrap; overflow-wrap: anywhere; }`<br>`.proposal-note-missing { color: #f87171; }`<br>`.review-form { margin-top: 1rem; }`<br>`.review-form summary { cursor: pointer; font-size: 0.8rem; color: var(--text-muted, #888); }`<br>`.review-note, .review-done-by { display: block; width: 100%; box-sizing: border-box; margin-top: 0.5rem; padding: 0.5rem; border-radius: 8px; border: 1px solid var(--border, #3a3a5e); background: transparent; color: var(--text, #e0e0e0); font: inherit; font-size: 0.85rem; }`<br>`.review-message { color: #f87171; font-size: 0.85rem; margin: 0.5rem 0 0; }` |
| 79 | `<div class="proposal-card" data-id="${p.id}">` | `<div class="proposal-card" data-id="${escapeHtml(p.id)}">` |
| 84 | `<span class="badge badge-${p.status}">${p.status}</span>` | `<span class="badge badge-${escapeHtml(p.status)}">${escapeHtml(p.status)}</span>` |
| 85 | `<span class="badge badge-${p.risk_level}">${p.risk_level} risk</span>` | `<span class="badge badge-${escapeHtml(p.risk_level)}">${escapeHtml(p.risk_level)} risk</span>` |
| 86 | `` ${p.category ? `<span class="badge" style="background: rgba(108,92,231,0.15); color: #a78bfa;">${p.category}</span>` : ''} `` | `` ${p.category ? `<span class="badge" style="background: rgba(108,92,231,0.15); color: #a78bfa;">${escapeHtml(p.category)}</span>` : ''} `` |
| 97-102 | `` ${p.status === 'proposed' ? ` ``<br>`<div class="proposal-actions">`<br>`<button class="btn-approve" onclick="reviewProposal('${p.id}', 'approved')">✅ Approve</button>`<br>`<button class="btn-reject" onclick="reviewProposal('${p.id}', 'rejected')">❌ Reject</button>`<br>`</div>`<br>`` ` : ''} `` | `${decisionHtml(p)}`<br>`${outcomeHtml(p)}`<br>`${outcomeForm(p)}`<br>`${decisionForm(p)}` |
| 105 | `` ${p.reviewed_by ? ` · Reviewed by ${p.reviewed_by}` : ''} `` | (line removed: the decision block shows it, escaped) |
| 127-132 | `async function reviewProposal(id, status) {`<br>`` await fetch(`/api/proposals/${id}`, { ``<br>`method: 'PATCH',`<br>`headers: {'Content-Type': 'application/json'},`<br>`body: JSON.stringify({status, reviewed_by: 'najia'})`<br>`});` | the first block below, up to `return;` and its closing brace |
**INSERT** before line 72 (`function renderProposals`); one empty line after each function and after the constant:
```javascript
function when(value) {
    return value ? escapeHtml(new Date(value).toLocaleString()) : '';
}
// The decision as it is stored: who decided, when, and the note the agent reads.
function decisionHtml(p) {
    if (!(p.reviewed_at || p.reviewed_by || p.decision_note)) return '';
    const who = [p.reviewed_by ? `by ${escapeHtml(p.reviewed_by)}` : '', when(p.reviewed_at)].filter(Boolean).join(' · ');
    const note = p.decision_note
        ? `<div class="proposal-note">${escapeHtml(p.decision_note)}</div>`
        : (p.status === 'rejected' ? '<div class="proposal-note proposal-note-missing">No reason was recorded.</div>' : '');
    return `<div class="proposal-decision"><strong>Decision</strong> ${who}${note}</div>`;
}
function outcomeHtml(p) {
    if (!p.outcome_at) return '';
    const who = [p.outcome_by ? `by ${escapeHtml(p.outcome_by)}` : '', when(p.outcome_at)].filter(Boolean).join(' · ');
    const note = p.outcome_note ? `<div class="proposal-note">${escapeHtml(p.outcome_note)}</div>` : '';
    return `<div class="proposal-outcome"><strong>Carried out</strong> ${who}${note}</div>`;
}
// The controls carry no id: a click reads it from its card. A form to change what is stored shows it.
const REVIEW_MESSAGE = '<p class="review-message" role="alert" hidden></p>';
function decisionForm(p) {
    const form = `
        <textarea class="review-note" rows="2" placeholder="Note the agent will read: the reason (required to reject)">${escapeHtml(p.decision_note)}</textarea>
        <div class="proposal-actions">
            <button class="btn-approve" data-review="approved">✅ Approve</button>
            <button class="btn-reject" data-review="rejected">❌ Reject</button>
        </div>${REVIEW_MESSAGE}`;
    if (p.status === 'proposed') return `<div class="review-form">${form}</div>`;
    const summary = p.status === 'implemented' ? 'Change the decision (this removes the recorded outcome)' : 'Change the decision or its note';
    return `<details class="review-form"><summary>${summary}</summary>${form}</details>`;
}
function outcomeForm(p) {
    if (p.status !== 'approved' && p.status !== 'implemented') return '';
    const form = `
        <input class="review-done-by" type="text" placeholder="Carried out by (the operator, if left empty)" value="${escapeHtml(p.outcome_by)}">
        <textarea class="review-note" rows="2" placeholder="What was done, and where (ticket, commit)">${escapeHtml(p.outcome_note)}</textarea>
        <div class="proposal-actions">
            <button class="btn-approve" data-review="implemented">🏁 Mark as carried out</button>
        </div>${REVIEW_MESSAGE}`;
    if (p.status === 'approved') return `<div class="review-form">${form}</div>`;
    return `<details class="review-form"><summary>Correct the outcome</summary>${form}</details>`;
}
```
**AFTER** lines 127-132 (the four lines that reload the list follow unchanged), and **INSERT** before line 139 (`(async () => {`):
```javascript
async function reviewProposal(id, review, message) {
    message.hidden = true;
    const resp = await fetch(`/api/proposals/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(review)
    });
    if (!resp.ok) {
        // The API says why it stored nothing (a rejection without a note, not the operator): shown as text.
        const answer = await resp.json().catch(() => ({}));
        message.textContent = typeof answer.detail === 'string' ? answer.detail : `Nothing was stored (HTTP ${resp.status}).`;
        message.hidden = false;
        return;
    }
    ...
document.getElementById('proposals-list').addEventListener('click', event => {
    const button = event.target.closest('button[data-review]');
    if (!button) return;
    const form = button.closest('.review-form');
    const review = {status: button.dataset.review, note: form.querySelector('.review-note').value};
    const doneBy = form.querySelector('.review-done-by');
    if (doneBy) review.done_by = doneBy.value;
    reviewProposal(button.closest('.proposal-card').dataset.id, review, form.querySelector('.review-message'));
});
```
- A waiting card has the note field with Approve and Reject. A decided card shows the decision (who, when, the note; "No reason was recorded." on a rejection without one) and the outcome, and holds the same form folded and filled with what is stored, to change a decision or add the missing reason. An approved card has "carried out by", a note and one button; an implemented one the same form, folded.
- **Security conditions.** The page keeps its three `innerHTML` assignments and gains none; every value of a proposal is written through `escapeHtml` (the helper of `static/js/utils.js`, which also escapes quotes: the stored "carried out by" is an attribute value), dates through `when()`; the three values that were unescaped at lines 84-86 are escaped too, because a card is where the operator's key acts and two of them are written by the agent. The controls carry no id (the click reads it from the card), so the two inline handlers that held one are gone. The API's refusal is shown with `textContent`. No key and no address is typed; the page calls the two paths it called (`GET /api/proposals`, `PATCH /api/proposals/{id}`), so `src/web/app.py` is not touched and no new path receives the operator key.
### 5. Tests
| File | Test | What it proves |
|---|---|---|
| `tests/unit/test_proposal_decisions.py` (new; the real model and routes, a fake session) | `test_a_decision_stores_its_note_who_decided_and_when` (3 cases) | rejected and approved store the stripped note, `reviewed_by == "operator"`, `reviewed_at` is the database's `now()`; approving without a note stores none; the answer keeps its three keys |
| same | `test_a_rejection_without_a_note_is_refused_with_a_sentence_and_nothing_is_stored` (4) | missing, null, empty and blank: 422, the detail is a sentence, the row is unchanged, no commit |
| same | `test_who_decided_is_the_verified_role_whatever_the_body_names` | `reviewed_by`, `decided_by`, `reviewed_at`, `outcome_by`, `outcome_at` in the body change nothing |
| same | `test_the_outcome_of_an_approved_proposal_is_stored_and_the_decision_stays` (3) | `done_by` given, omitted and blank (then the operator); an implemented one can be corrected; the decision fields are untouched |
| same | `test_only_an_approved_proposal_can_be_marked_implemented` (2), `test_a_new_decision_replaces_the_earlier_one_and_its_outcome` | proposed and rejected: 409, nothing stored; a new decision clears the outcome |
| same | `test_without_the_operator_key_no_decision_field_is_written` (9) | no key, a wrong key, the admin key in the API-key header × approved, rejected, implemented: 403 and the row is unchanged |
| same | `test_a_new_proposal_cannot_carry_a_decision` | `POST /proposals` with all seven fields in the body stores none of them |
| same | `test_list_and_detail_gain_four_fields_and_lose_none` | the keys are the thirteen of today plus four; list item and detail are equal |
| same | `test_the_lean_list_has_the_decision_and_the_outcome_and_no_body`, `test_the_manifest_names_the_fields_of_the_lean_list` | exactly the ten fields, no body text in the answer, off by default, same envelope; the manifest names the fields the route returns |
| same | `test_the_four_columns_are_nullable_and_created_on_an_empty_database_by_the_bootstrap` | the `CREATE TABLE` of the bootstrap holds the four columns, the four `ADD COLUMN IF NOT EXISTS` steps are exactly these, no default, no index; the init script declares the same |
| `tests/unit/test_proposals_page.py` (new; starts with `pytest.importorskip("flask")`) | `test_a_value_of_a_proposal_reaches_the_page_only_through_the_escape_helper`, `test_the_page_names_no_key_and_no_address_and_calls_the_two_paths_it_called`, `test_a_decision_from_the_page_is_the_operators_and_a_read_is_not` | no `${p.field}` written raw, three `innerHTML`, no equivalent; no key or address in the template, the admin key not in the page; through the unchanged proxy the PATCH carries the operator key and the body, the GET no operator key, a browser's key headers are dropped |
| same, in a headless browser (skipped without Playwright) | `test_the_decision_who_when_and_the_outcome_are_shown_and_markup_in_them_stays_text` | decision, who, note, "No reason was recorded.", outcome; markup in note, names, category and risk level creates no element and no attribute and runs nothing |
| same | `test_a_refused_rejection_shows_the_reason_of_the_api_and_the_card_stays`, `test_approving_with_a_note_sends_the_note_and_names_nobody`, `test_an_approved_proposal_can_be_marked_as_carried_out_and_a_decided_one_changed` | the 422 sentence is shown as text and the list is not reloaded; the bodies are `{status, note}` and `{status, note, done_by}`, never a reviewer |
| `tests/skills/test_api_client_artifacts.py`, `tests/unit/test_proposals_operator_gate.py` | `test_proposals_lean_list_is_asked_for_only_when_wanted`; `test_the_proposal_tool_takes_no_decision_field` (3) | `False`, `None`, `"false"`, `"no"`, `0` send today's request and `True`, `"true"`, `" True "`, `1` add `lean=true`; `api_client__propose_improvement` with a decision field is refused before a request is made |
`tests/unit/test_tool_contracts.py` needs no edit: its existing case for `get_proposals` fails unless `lean` is both declared and accepted.
### 6. The lines for the deploy notice (S-277 owns the file and its wording; the old and the new manifest sentences are the three `skill.json` rows of Fix 3)
> A decided proposal now tells you why: `api_client__get_proposals` and `api_client__get_proposal` return `decision_note` (the operator's reason; every rejection made from today has one), `reviewed_by` and `reviewed_at` (who decided and when) and, once an approved proposal was carried out, `outcome_by`, `outcome_at` and `outcome_note`. To read the queue cheaply, call `api_client__get_proposals` with `lean=true` (it combines with `status`, `page` and `limit`): each row then holds id, title, status, created_at and those decision and outcome fields, without description, code and rationale; `api_client__get_proposal` reads one in full.
### Clean-up rule, and what is not changed
- **Clean-up rule.** Proposals and their decisions are kept: nothing expires or purges them (51 rows after ten months), and a new decision replaces the earlier one on the same row (history is S-221's). The lean list is the cheap way to read them; `get_proposal` reads one in full.
- **Not changed, on purpose:** `src/web/app.py`; `propose_improvement`; `DELETE /proposals/{id}`; the page size of the page (50, no pager: the "Rejected" filter reaches all six); the module docstring of the router; `CHANGELOG.md` (the lead writes the batch's list); the notes are not cut (the operator's text; `limit` and `status` make a page smaller).

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | Columns in the ORM, rules in the route, one argument in `api_client`, the manifest. No SQL and no ORM in a skill; the page talks to the API through the proxy. |
| 2 | .env for secrets | ✅ | No secret, no setting, no env file. The page and its tests hold no key; the operator key is added by the unchanged proxy. |
| 3 | models.yaml single source of truth | ❌ | No model involved. |
| 4 | Docker-first | ✅ | Tests in the host venv and under the three container version sets, explicit paths. No compose file, no Dockerfile. Deploy is a named restart. |
| 5 | aria_memories only writable path | ❌ | Nothing is written there. |
| 6 | No soul modification | ❌ | No file under `aria_mind/` is touched. |

Decision 0: additive for her (four fields, one optional argument), nothing withdrawn, no new gate on her; the note rule and the 409 bind the operator's route. Schema: nullable columns through `_column_migrations`, nothing dropped, renamed or rewritten, no constraint; the code at the rollback tag still inserts and updates proposals. Text that reaches a prompt: the manifest sentences (server-written); a note is the operator's text and reaches her as a field of a tool answer. No person's name is added, and the typed reviewer name leaves the schema and the page.

## Dependencies
- **S-282** (lock limit, visible failed steps) is live before this ticket restarts: the deploy checks below read its report. **S-281** gave `get_proposals` its `limit`, `page` and `_note_ignored`; **S-287/S-187** own the proxy, which is not touched.
- **Same files as S-166** (`session.py`, `models.py`, the init script, `MODELS.md`) and as other tickets of the batch (`api_client/__init__.py`, `skill.json`): different lines; the `_column_migrations` rows are placed so that both merge.
- **S-277** carries the notice lines of Fix 6. **S-167**: its condition "the lean proposals list first" is met by this ticket.
- **S-224, S-274, S-221** build on these columns: answering the 26 waiting proposals, the executor named at approval, the history of a decision.

## Verification
```bash
# Run from the root of the clone; steps 5 to 8 are the lead's. 1. The tests of this ticket and of every edited file.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest tests/unit/test_proposal_decisions.py \
  tests/unit/test_proposals_page.py tests/unit/test_proposals_operator_gate.py tests/skills/test_api_client_artifacts.py \
  tests/unit/test_tool_contracts.py tests/unit/test_schema_bootstrap.py tests/unit/test_web_proxy_keys.py -o addopts=""
# EXPECTED last line contains: 121 passed
# 2. The page tests under the web container's versions (no Playwright there: the four browser tests are skipped).
env -i PATH=/usr/bin:/bin HOME="$HOME" PYTHONDONTWRITEBYTECODE=1 ~/.aria_clones/_py313_web/bin/python -m pytest \
  tests/unit/test_proposals_page.py tests/unit/test_web_proxy_keys.py -o addopts="" -q -p no:cacheprovider
# EXPECTED: 27 passed, 4 skipped
# 3. Whole host suite, architecture check, production versions (commands of the implementers' brief).
# EXPECTED: 1491 passed, 2 skipped | 0 errors | engine and api: 1438 passed, 7 skipped, failing ids: 0
# 4. The page keeps its three innerHTML assignments, types no reviewer, and the proxy is untouched.
grep -c "innerHTML" src/web/templates/proposals.html; grep -c "reviewed_by: '" src/web/templates/proposals.html; git diff da8e25b --stat -- src/web/app.py | wc -l
# EXPECTED: 3, 0, 0 (one per line)
# 5. BEFORE THE RESTART (Q is the read-only wrapper of S-282, Verification 2): no dump is running.
Q "SELECT count(*) FROM pg_stat_activity WHERE application_name LIKE 'pg_dump%'"
# EXPECTED: 0   (a dump holds a lock on every table; with the 5 s lock limit the four column steps would fail)
# 6. AFTER THE RESTART of aria-api: the four columns exist, nullable, without default.
Q "SELECT count(*) FROM information_schema.columns WHERE table_schema = 'aria_data' AND table_name = 'improvement_proposals' AND column_name IN ('decision_note', 'outcome_by', 'outcome_at', 'outcome_note') AND is_nullable = 'YES' AND column_default IS NULL"
# EXPECTED: 4
# 7. No failed step, no missing column: GET /health/db (the operator reads it) shows "status": "ok", "missing_columns": [] and "schema_bootstrap" with "ran": true, "failed": []. Without an HTTP request:
docker logs aria-api --since 10m 2>&1 | grep -c "Schema bootstrap: [0-9]* steps ran, 0 failed"
docker exec aria-api python -c "import asyncio; from db.session import check_database_health; h = asyncio.run(check_database_health()); print(h['missing'], h['missing_columns'])"
# EXPECTED: 1, then [] []
# 8. The lean list on live data, without an HTTP request (two SELECTs):
docker exec aria-api python -c "
import asyncio; from db.session import AsyncSessionLocal; from routers.proposals import list_proposals
async def main():
    async with AsyncSessionLocal() as db:
        page = await list_proposals(status='rejected', page=1, per_page=3, lean=True, db=db)
    print(sorted(page['items'][0]), page['total'])
asyncio.run(main())"
# EXPECTED: ['created_at', 'decision_note', 'id', 'outcome_at', 'outcome_by', 'outcome_note', 'reviewed_at', 'reviewed_by', 'status', 'title'] 6   (six rejected on 2026-12-18; their note is null until the operator adds it)
```
**Deploy note.** `aria-api` (schema, routes, the manifest of the chat engine), then `aria-engine` (client and manifest of the scheduled runs). No `pg_dump` may be running at the restart of `aria-api` (step 5): the four `ADD COLUMN` steps need the table for themselves and give up after 5 s. A step that fails is listed by `/health/db` (`col_aria_data.improvement_proposals_decision_note`, `LockNotAvailable 55P03`) with its column under `missing_columns`, and until a later start has added the column every proposals route answers 500 and stores nothing (the ORM names the column in every statement, the INSERT included): restart `aria-api` again once the lock is gone. `aria-web` needs no restart: its templates are bind-mounted and reloaded, so the page changes with the fast-forward. From the fast-forward until `aria-api` has restarted, the new page talks to the old route, which would store a decision and drop the note without an error: decide nothing on the page in that window, and reload it afterwards. Opened through a route that bypasses the dashboard's proxy, the page now shows the API's 403 instead of nothing.

## Rollback
Reverse the commit of this ticket (`git revert <commit>` in the lead's clone; or reverse its blocks by hand where a file carries another ticket's edits: `models.py`, `session.py`, `api_client/__init__.py`, `skill.json`, the init script, `MODELS.md`), then restart `aria-api` and `aria-engine` under the deploy rule; the page rolls back with the tree. **The four columns stay and are not dropped**: they are nullable and without default, the code at the tag never reads them and inserts and updates proposals as before. Notes and outcomes written meanwhile stay in the columns, unread, and are shown again when the ticket returns; the old route writes `reviewed_by` from the body again.

## Prompt for Agent
You implement S-283 in the clone you were given (a copy of the Aria repository without a remote). Change code and tests only. Restart nothing, run no docker or compose command, make no HTTP request to the API or the dashboard, run no model call, connect to no database.
- **Read first:** `src/api/routers/proposals.py` (whole file); `src/api/db/models.py` lines 789-810; `src/api/db/session.py` lines 162-226 (`ensure_schema`, `_column_migrations`); `src/api/auth.py` lines 88-98; `src/api/schemas/requests.py` lines 184-201; `aria_skills/api_client/__init__.py` lines 117-127 (`_note_ignored`) and 1855-1930; `aria_skills/api_client/skill.json` lines 855-931; `src/web/templates/proposals.html` (whole file); `src/web/app.py` lines 96-140 (the proxy: read it, do not change it); `src/web/static/js/utils.js` lines 8-13 (`escapeHtml`); `tests/unit/test_goal_list_order.py` (how a route is tested with the real model), `tests/unit/test_soul_and_swarm_pages.py` (how a page is tested).
- **Steps.** (1) Fix 1: the four columns in the ORM, in `_column_migrations` (before the `skill_invocations` comment), in the init script, in `MODELS.md`; `OPERATOR` in `auth.py`. (2) Fix 2: the request schema; in the router the import, `_LEAN_FIELDS`, `_require_operator` returning the role, `_record_decision`, `_record_outcome`, `lean` on the list, the two blocks of `review_proposal`. (3) Fix 3: `lean` in `get_proposals` and the three manifest lines, each replacing exactly one line. (4) Fix 4: the page. Keep the three `innerHTML` assignments; write every value through `escapeHtml`; put no id into a control. (5) Fix 5: the two new test files and the two added tests. Run Verification 1 to 4 and compare with the expected output; commit as "S-283: a decision on a proposal carries a note, who decided and when".
- **Do not** touch `src/web/app.py`, `POST /proposals`, `DELETE /proposals/{id}`, any file under `aria_mind/`, a compose file or `CHANGELOG.md`. Do not add a constraint, an index, a default or a backfill; do not rename or drop `reviewed_by` or `reviewed_at`; do not register a review tool; do not take who decided from the body. If a BEFORE text is not where the ticket says, apply the same change at the new place and report it.
- **Constraints that apply:** (1) columns in the ORM, rules in the route, one argument in `api_client`; no SQL in a skill. (2) No key in a template, a test or a log; never read `.env`, `stacks/brain/.env` or `stacks/brain/secrets/`. (4) Tests with explicit paths, never `pytest tests/`; Flask tests start with `pytest.importorskip("flask")` and live under `tests/unit/`. (6) No file under `aria_mind/`. No person's name in code or tests.
- **Deploy rule (the lead's action):** with batch 2, after S-282 is live, outside 17:30 to 19:00 UTC, with no job and no `pg_dump` running (Verification 5): `docker restart aria-api`, then `aria-engine`; then Verification 6 to 8, and the notice lines of Fix 6.
