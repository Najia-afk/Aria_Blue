# PKG 14-B — Her workspace: one catalog, search with range reads, write receipts
Points 9 · Budget 95 tool calls · Restart `aria-api`, `aria-engine` · Review: none · Model: routine

1. **S-232 Workspace catalog (2).** Categories, roots, size limits and periods of her workspace are
   written once and read by the artifact routes, the skills and the pages. Review 9, R9-12.
2. **S-233 Search over her own files and her source; range reads (5).** One tool that finds text in
   her artifacts and in the source roots she may read, returning path, line and a few lines around;
   reads take a range. Review 9, R9-3. S-281 already gave `api_client__read_artifact` an offset and
   a limit: keep its answer shape.
3. **S-234 Write receipts (2).** A write answers with size, hash and first lines, so that she does
   not read the file back to check it. Review 9, R9-4.

**Rules.** The source read policy stays (the `operator` folder and secrets are denied). A new tool
goes into no skill set that the isolated publisher carries.
**Read first.** `REVIEW-9-workspace-and-endpoints.md` (R9-3, R9-4, R9-12), `src/api/routers/artifacts.py`,
`src/api/routers/source.py`, `aria_skills/api_client/` (code and `skill.json`),
`tests/unit/test_isolated_agent_and_drafts.py`.
**Lead checks after deploy.** A search finds a known line in an artifact and in a source file; the
publisher's tool names are equal before and after.
