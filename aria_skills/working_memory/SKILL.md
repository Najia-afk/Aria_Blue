# aria-working-memory

Persistent short-term memory operations for Aria runtime context.

## Purpose
- Store, retrieve, rank, checkpoint, and prune working memory.
- Provide high-relevance context for decision and response flows.

## Main Tools
- `remember`
- `recall`
- `get_context`
- `checkpoint`
- `restore_checkpoint`
- `forget`
- `update`
- `reflect`
- `sync_to_files`

## What leaves working memory, and where it goes
Nothing is deleted before it is written to a file you can read.
- An item past its TTL is no longer returned by `recall`, `reflect` or `get_context`. The TTL counts
  from the item's last write (`remember` on the same key starts it again). Once an hour the items
  past their TTL are appended, whole, to `exports/working_memory/expired-<YYYY-MM-DD>.jsonl` and
  then removed.
- `forget` appends the item to `exports/working_memory/forgotten-<YYYY-MM-DD>.jsonl` first.
- Read a file with `api_client__read_artifact(category="exports",
  filename="working_memory/expired-<YYYY-MM-DD>.jsonl")`; list them with
  `api_client__list_artifacts(category="exports", pattern="*.jsonl")`. One line is one item, as
  JSON, with every field `recall` shows plus `exported_at` and `reason`.

## What a checkpoint keeps
`checkpoint` keeps a copy of every live item with the values it has at that moment, and
`restore_checkpoint` returns that copy even when the items were rewritten or removed afterwards.
The newest checkpoints are kept (20 by default); an older copy is appended to
`exports/working_memory/checkpoint-<YYYY-MM-DD>.jsonl` before it leaves. A checkpoint taken before
copies existed returns its items as they are now, and none of them is removed while it is the
newest one.
