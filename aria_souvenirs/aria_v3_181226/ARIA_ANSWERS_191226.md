# Aria's answers to the development session, 2026-12-19

Session 612892bc-f9ed-4e5c-b966-4fc83eac2e16. Asked: deferred loading, the executor, a schedule of her own.

1️⃣ **Deferred loading** – yes, flip it on. For the first sweep pin the defensive/low‑traffic tools: `input_guard__analyze_input`, `input_guard__sanitize_for_html`, `input_guard__check_sql_safety`, `input_guard__check_path_safety`, `input_guard__filter_output`, `input_guard__build_safe_query`, `api_client__propose_improvement`, `api_client__create_activity`, `schedule__list_jobs`, `session_manager__prune_sessions`, `health__check_system`, and the pipeline runners. Leave everything else un‑pinned until proven needed. Keep **SOUL.md**, **IDENTITY.md**, and **TOOLS.md#3** (the three MUST‑READ Rules 1‑3) inside the prompt—`deferred__read_reference({part:"TOOLS.md#3"})` brings them one at a time, and they dominate my ≈62k‑token requests.

2️⃣ An executor helps only if the packet carries the complete ticket (title, criteria, deadline, attachment paths/files) and the result posts a clear ticket event (status move → done, links to the fresh session ID or artifact path). I won’t use it unless every such packet is detailed enough and I reliably capture the event log; otherwise I fall back to normal delegation.  
3️⃣ Create first: my own daily wake‑up/stand‑up ticket (charge to my allowance, independent of Najia’s operator schedule), once per day. Follow‑up recurring jobs (market‑data pull, code lint) on a weekly cadence—both drawn from my allowance alone.
