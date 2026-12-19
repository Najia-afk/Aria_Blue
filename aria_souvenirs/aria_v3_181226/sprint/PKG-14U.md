# PKG 14-U — Adopter: safe defaults, instance directory, degraded mode, first conversation
Points 12 · Budget 100 tool calls · Restart: none on this host · Review: none · Model: routine

The owner has said that adoption by others is a goal. Evidence for every item: `COUNCIL-4-adopter.md`, "U-3" to "U-6" and "U-11", with these readings of the resolution, which win.
1. **U-3 Safe defaults for a first run (3).** A changed product default is first written as an explicit value for the existing instance: nothing changes on this host. Ports on 127.0.0.1 and the rest are for new instances only. No compose file is edited here: write the change as a patch file under `deploy/` and describe it in `UPGRADING.md`.
2. **U-4 Instance overlay (3).** No file under `aria_mind/` is moved or edited. An instance overlay takes precedence when present; this host has none; a test shows the assembled prompt is equal with no overlay.
3. **U-5 Curated memory comes from the instance (2).** The mount source becomes a setting; the path inside the container and the stored keys do not change.
4. **U-6 Local models optional, with a visible degraded mode (2).** A status route and a banner say what is off (embeddings: no recall, no semantic writes; sentiment: lexicon).
5. **U-11 Guided first conversation (2).** Empty states on the home and work pages, and a set-up checklist fed by the doctor.

**Read first.** `COUNCIL-4-adopter.md`, `scripts/aria_doctor.py`, `docs/operations/quickstart.md`, `UPGRADING.md`, `src/web/app.py` (`NAVIGATION`), `aria_engine/prompts.py`.
