# PKG 13-C — Evidence, checks and the proposal loop
Points 8 · Budget 96 tool calls · Restart `aria-api` · Review: none · Model: top

**Goal.** A ticket can say what "done" means and what was checked, without overruling her.

1. **S-222 Evidence and verification as a service (5).** Criteria rows with the two marks of 13-B.
   Checks come from a closed list with validated parameters (B-133, Z-29); each result is a new row and
   never updates her mark; she can ask for any listed check and propose a new kind. A check reports to
   her before a close is final. "Close as is" by the operator applies only to a claim that a change is
   live (B-31); she closes her own tickets on her mark or as "specified, not live". A disagreement
   between the two marks is counted for whoever was right. Similar-ticket hints. The informing
   register (B-33): only an operator's decision creates an entry; "exact" is equality of a normalised
   hash computed by the server; a changed idea passes and is flagged, and a test proves it. Absorbs
   S-173: a ticket that promises a live change and holds only documents keeps "not verified" as
   information; no veto.
2. **S-224 Proposals are tickets (3).** Kind `proposal`; the decision note, dates and outcome of S-283
   map onto ticket events; no automatic apply of code; the outcome is written back with who and when
   (B-45). The triage of the waiting proposals and parked goals is the owner's (B-36): deliver the one
   list (route) that makes it a ten-minute job, not the decisions.

**Clean-up rule.** Check results are kept with their ticket.
**Read first.** `REVIEW-8-work-tracking-synthesis.md` "The module"; `REVIEW-8c-agent-native-task-systems.md`
and `REVIEW-8a-work-tracking-current-state.md` (grep "MUST 6" to "MUST 9"); the code of 13-B;
`src/api/routers/proposals.py`.
**Not here.** Her tools (13-D); pages (15-G).
**Lead checks after deploy.** A check run writes a row and leaves her mark as it was. The register
refuses nothing she writes.
